"""N3 ingest and extract (PDF Fig. 2 steps 1-2; §6.2 "Working within Gemini free-tier rate limits").

  select_units(pdf)   pdfplumber page selection: only BRSR Principle 6 pages carrying the Q1 / Q7 rows; one unit per
                      (page, table), so the model never reads a whole report
  GeminiExtractor     one call per table, fixed JSON schema (structured output), model version logged per value,
                      cached by document hash, throttled queue with exponential backoff and a daily cap
  RuleExtractor       rule-based parser for standard BRSR layouts: the free-tier fallback, and the second extractor
                      that every LLM value is compared with

Assumptions register:
  A-N3-04  Gemini model gemini-3.5-flash-lite (free tier; GEMINI_MODEL overrides; gemini-2.5-flash, planned in
           Round 1, is closed to new keys) at temperature 0, called over the public REST API. The key is read
           from GEMINI_API_KEY (the git-ignored .env); it is never stored with results. Throttle defaults stay under
           the free tier: 8 calls a minute, 200 a day (GEMINI_RPM, GEMINI_RPD); 429 and 5xx are retried 5 times with
           exponential backoff (2, 4, 8, 16, 32 s). When the daily cap is reached the run stops and resumes from the
           cache the next day; with no key it falls back to the rule parser and says so in the run record.
  A-N3-05  Cache key = document SHA-256 + page + table + SHA-256 of the text sent + model + prompt version: a document,
           page or prompt change re-extracts; nothing else does.
  A-N3-10  A page is inside Principle 6 if it lies within 8 pages of the section heading ("PRINCIPLE 6", "Principle
           6:") or is, or follows, a page that asks the SEBI BRSR format's own numbered question Q1 or Q7 at the start
           of a line ("1. Details of total energy consumption", "7. Provide details of greenhouse gas emissions").
           Reports whose section heading is a graphic (Uno Minda FY 2025-26: the heading text appears only in the
           index, p.248, 56 pages before the tables) are found by the question. Value-chain-partner tables reuse the
           rows but not the question, and assurance annexes list the questions as "P6 E1- Details of ..." with no
           figures (Tata Motors FY 2024-25 p.245): both stay out. A report with no BRSR inside (Endurance FY 2025-26
           annual report: "placed on the Company's website", p.63) yields no units, and the run record says so.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

from curation import spec

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "curation" / "cache"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
P6_MARKER = re.compile(r"PRINCIPLE 6|Principle 6\s*:")    # the BRSR heading (title may wrap), not mentions
P6_WINDOW = 8     # pages after the Principle 6 heading
P6_QUESTION = re.compile(r"^\s*1\s*[.)]\s*Details\s+of\s+total\s+energy\s+consumption"
                         r"|^\s*7\s*[.)]\s*Provide\s+details\s+of\s+greenhouse\s+gas\s+emissions",
                         re.IGNORECASE | re.MULTILINE)     # the BRSR format's numbered Q1 / Q7 (A-N3-10)


class QuotaExhausted(RuntimeError):
    pass


class ExtractionError(RuntimeError):
    pass


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def page_texts(path: Path) -> tuple[str, ...]:
    from ingestion.etl.brsr import _pages  # cached per path; frees each page (reports run to ~600 pages)
    return _pages(Path(path))


def select_units(pages: tuple[str, ...] | list[str]) -> list[dict]:
    """Pages inside the Principle 6 section that carry a target table's rows -> one unit per (page, table)."""
    starts = [i for i, t in enumerate(pages) if P6_MARKER.search(t)]
    asked = [i for i, t in enumerate(pages) if P6_QUESTION.search(t)]
    window = sorted({j for i in starts for j in range(i, min(i + P6_WINDOW, len(pages)))}
                    | {j for i in asked for j in (i, i + 1) if j < len(pages)})
    units = []
    for j in window:
        for ref, q in spec.QUESTIONS.items():
            if q["rows"].search(pages[j]):
                units.append({"page": j + 1, "table_ref": ref, "text": pages[j]})
    return units


# ---------------------------------------------------------------- rule-based parser (fallback, second extractor)
_NUM = r"([\d,]+(?:\.\d+)?)"
RULES = {   # quantity -> pattern with (current FY, previous FY) groups; MSIL, Tata and the SEBI BRSR layout
    "energy_total": re.compile(r"Total energy consum\w*(?: \(A\+B\+C(?:\+D\+E\+F)?\))?\*?(?: \(in GJ\)| GJ)? "
                               + _NUM + " " + _NUM),
    "energy_intensity_physical": re.compile(r"Energy intensity in terms of physical output(?: \(([^)]*)\))? "
                                            + _NUM + " " + _NUM),
    "scope1": re.compile(r"Total Scope 1 emissions[ #*]*tCO ?2?e? " + _NUM + " " + _NUM),
    "scope2": re.compile(r"Total Scope 2 emissions[ #*]*tCO ?2?e? " + _NUM + " " + _NUM),
    "ghg_intensity_physical": re.compile(r"emission intensity in terms of tCO ?2?e?/ ?" + _NUM + " " + _NUM),
}


class RuleExtractor:
    name = "rule:brsr-p6-v1"
    model_version = None

    def extract(self, unit: dict, doc: dict) -> dict:
        fy = doc["fy"]
        out = []
        for q in spec.QUESTIONS[unit["table_ref"]]["quantities"]:
            m = RULES[q].search(unit["text"])
            if not m:
                continue
            g = list(m.groups())
            out_desc = g.pop(0) if len(g) == 3 else None
            if out_desc and "/" in out_desc:
                out_desc = out_desc.split("/", 1)[1].strip()
            unit_s = {"energy_total": "GJ", "scope1": "tCO2e", "scope2": "tCO2e",
                      "energy_intensity_physical": "GJ/" + (out_desc or doc.get("output") or "unit"),
                      "ghg_intensity_physical": "tCO2e/" + (doc.get("output") or "unit")}[q]
            for per, raw in zip((fy, spec.previous(fy)), g):
                out.append({"quantity": q, "period": per, "value": float(raw.replace(",", "")), "unit": unit_s,
                            "output": out_desc or (doc.get("output") if spec.QUANTITIES[q].get("per_output") else None),
                            "quoted_span": m.group(0)})
        return {"values": out, "model_version": None, "cached": False}


# ---------------------------------------------------------------- Gemini
class Throttle:
    """Spaces calls below the per-minute limit and keeps a per-day count on disk (resume tomorrow when spent)."""

    def __init__(self, rpm: int | None = None, rpd: int | None = None, state: Path | None = None,
                 sleep=time.sleep, clock=time.monotonic):
        self.interval = 60.0 / (rpm or int(os.environ.get("GEMINI_RPM", "8")))
        self.rpd = rpd or int(os.environ.get("GEMINI_RPD", "200"))
        self.state = state or CACHE / "quota.json"
        self.sleep, self.clock, self.last = sleep, clock, None

    def _count(self) -> tuple[str, int]:
        today = dt.date.today().isoformat()
        try:
            s = json.loads(self.state.read_text())
        except (OSError, ValueError):
            s = {}
        return today, s.get(today, 0)

    def acquire(self) -> None:
        today, n = self._count()
        if n >= self.rpd:
            raise QuotaExhausted(f"daily cap of {self.rpd} calls reached; rerun tomorrow (cached results are kept)")
        if self.last is not None and (wait := self.interval - (self.clock() - self.last)) > 0:
            self.sleep(wait)
        self.last = self.clock()
        self.state.parent.mkdir(parents=True, exist_ok=True)
        self.state.write_text(json.dumps({today: n + 1}))


class GeminiExtractor:
    name = "gemini"

    def __init__(self, model: str | None = None, key: str | None = None, throttle: Throttle | None = None,
                 post=None, cache_dir: Path | None = None, sleep=time.sleep, retries: int = 5):
        self.model = model or os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash-lite"
        self.key = key if key is not None else os.environ.get("GEMINI_API_KEY", "")
        self.throttle = throttle or Throttle()
        self.post = post or self._post
        self.cache_dir = cache_dir or CACHE
        self.sleep, self.retries = sleep, retries
        self.model_version = self.model

    @property
    def available(self) -> bool:
        return bool(self.key)

    def _post(self, url: str, body: dict) -> tuple[int, dict]:
        req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "x-goog-api-key": self.key})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read())
            except ValueError:
                return e.code, {}

    def cache_key(self, unit: dict, doc: dict) -> str:
        return sha256_bytes(json.dumps([doc["sha256"], unit["page"], unit["table_ref"],
                                        sha256_bytes(unit["text"].encode()), self.model, spec.PROMPT_VERSION]).encode())

    def extract(self, unit: dict, doc: dict) -> dict:
        path = self.cache_dir / doc["sha256"][:16] / f"{self.cache_key(unit, doc)}.json"
        if path.exists():
            hit = json.loads(path.read_text())
            return hit | {"cached": True}
        if not self.available:
            raise ExtractionError("GEMINI_API_KEY is not set (put it in .env)")
        body = {"contents": [{"role": "user", "parts": [{"text": spec.prompt(unit["table_ref"], unit["text"])}]}],
                "generationConfig": {"temperature": 0, "responseMimeType": "application/json",
                                     "responseSchema": spec.response_schema()}}
        url = GEMINI_URL.format(model=self.model)
        for attempt in range(self.retries + 1):
            self.throttle.acquire()
            status, resp = self.post(url, body)
            if status == 200:
                break
            if status == 429 or status >= 500:
                if attempt == self.retries:
                    raise ExtractionError(f"Gemini {status} after {self.retries} retries: {resp}")
                self.sleep(2 ** (attempt + 1))
                continue
            raise ExtractionError(f"Gemini {status}: {resp.get('error', {}).get('message', resp)}")
        try:
            text = resp["candidates"][0]["content"]["parts"][0]["text"]
            values = json.loads(text)["values"]
        except (KeyError, IndexError, ValueError, TypeError) as e:
            raise ExtractionError(f"Gemini response not in the schema: {e}") from e
        out = {"values": values, "model_version": resp.get("modelVersion", self.model),
               "prompt_version": spec.PROMPT_VERSION, "at": dt.datetime.now(dt.UTC).isoformat()}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(out, indent=1))
        return out | {"cached": False}


class ReplayExtractor:
    """Returns the raw outputs recorded in a run (demo replay: same outputs, checks re-run live)."""

    def __init__(self, run: dict):
        self.name = run["extractor"]
        self.model_version = run.get("model_version")
        self._by = {(c["page"], c["table_ref"]): c for c in run["calls"]}

    def extract(self, unit: dict, doc: dict) -> dict:
        c = self._by.get((unit["page"], unit["table_ref"]))
        if c is None:
            raise ExtractionError(f"no recorded output for page {unit['page']} {unit['table_ref']}")
        return {"values": c["values"], "model_version": c.get("model_version"), "cached": True}
