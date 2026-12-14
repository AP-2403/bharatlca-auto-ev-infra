"""N3, the review queue (PDF Fig. 2 "Approve"): values an AI extracted from company reports wait here for a
person to approve, reject or send back; approved values of one company-year become a process template. The
assisted review suggests scores and a decision by written rules and explains them, and a question assistant answers
about one value (curation/assist.py); a person still decides. Admins only (A-AUTH-08): values still waiting for
review are not public."""
from __future__ import annotations

import json
import re
from typing import Literal

from fastapi import APIRouter, HTTPException

from api import auth, messages
from api.routers.contribute import _contrib, recorded_label
from db.connect import connect

router = APIRouter()

RUN_ID = re.compile(r"[\w.-]{1,120}")
ReviewStatus = Literal["pending", "approved", "rejected", "re_extract", "all"]


def _review(fn, *a):
    from curation import queue
    try:
        with connect() as c:
            return fn(c, *a)
    except LookupError as e:
        raise HTTPException(404, messages.plain(e.args[0] if e.args else "")) from e
    except queue.ReviewError as e:
        raise HTTPException(422, messages.plain(e.args[0] if e.args else "")) from e


@router.get("/review/queue")
def review_queue(_admin: auth.Admin, status: ReviewStatus = "pending"):
    """AI-extracted values with their checks; status pending / approved / rejected / re_extract / all. Admins only:
    values still waiting for review are not public (settings design §2), and the same holds for the runs, their
    replays and the ready list below."""
    from curation import queue
    return _review(queue.queue, None if status == "all" else status)


@router.post("/review/{item_id}/decision")
def review_decision(item_id: int, body: dict, _admin: auth.Admin):
    """Human sign-off: approve (pedigree required; not on a failed check; a flag needs a note), reject, re_extract.
    The reviewer is the signed-in admin (A-C-03)."""
    from curation import queue
    who = recorded_label(_admin)
    if not body.get("decision"):
        raise HTTPException(422, {"detail": messages.REVIEW_DECISION, "code": "invalid_input",
                                  "fields": [{"path": "decision", "message": "This value is required."}]})
    return _review(queue.decide, item_id, who, body["decision"], body.get("pedigree"), body.get("note"))


def _assist(fn, *a):
    """The assisted review (curation/assist.py): 404 unknown value, 422 refused, 503 the question assistant is off
    or did not answer."""
    from curation import assist, queue
    try:
        with connect() as c:
            return fn(c, *a)
    except LookupError as e:
        raise HTTPException(404, messages.plain(e.args[0] if e.args else "")) from e
    except (assist.AssistError, queue.ReviewError) as e:
        raise HTTPException(422, messages.plain(e.args[0] if e.args else "")) from e
    except assist.AssistUnavailable as e:
        raise HTTPException(503, {"detail": str(e), "code": "assistant_unavailable"}) from e


def _ids(body: dict) -> list[int]:
    ids = body.get("ids") or []
    if not isinstance(ids, list) or len(ids) > 2000 or not all(isinstance(i, int) and not isinstance(i, bool)
                                                              for i in ids):
        raise HTTPException(422, {"detail": "Choose the values by their numbers.", "code": "invalid_input",
                                  "fields": [{"path": "ids", "message": "A list of whole numbers."}]})
    return ids


@router.post("/review/assist")
def review_assist(body: dict, _admin: auth.Admin):
    """Suggested scores, decision, note and a written explanation for the chosen values, by written rules and with
    no model call (A-N3-11, A-N3-12); every waiting value when `ids` is empty. `assistant` says whether the
    question assistant is set up on this copy."""
    from curation import assist
    return {"assistant": assist.available(), "items": _assist(assist.suggest_all, _ids(body))}


@router.post("/review/assist/approve")
def review_assist_approve(body: dict, _admin: auth.Admin):
    """The signed-in admin approves the chosen values that the rules suggest approving, with the suggested scores
    and note; the others are held back with the reason (A-N3-13)."""
    from curation import assist
    return _assist(assist.approve, _ids(body), recorded_label(_admin))


@router.post("/review/assist/decide")
def review_assist_decide(body: dict, _admin: auth.Admin):
    """The signed-in admin takes one decision (approve, reject or re_extract) for the chosen values; it is applied
    only to those for which the rules suggest that same decision, and the others are held back (A-N3-13)."""
    from curation import assist
    return _assist(assist.decide_suggested, _ids(body), recorded_label(_admin), str(body.get("decision") or ""))


@router.get("/review/{item_id}/questions")
def review_questions(item_id: int, _admin: auth.Admin):
    """The questions asked about one value and the answers given (A-N3-14)."""
    from curation import assist, queue
    _review(queue.get, item_id)
    return _assist(assist.questions, item_id)


@router.post("/review/{item_id}/ask")
def review_ask(item_id: int, body: dict, _admin: auth.Admin):
    """One question about one value, answered by the language model from that value's record. It may propose other
    scores, another decision or note; nothing is applied until the reviewer decides (A-N3-14)."""
    from curation import assist
    q = body.get("question")
    if not isinstance(q, str) or not q.strip():
        raise HTTPException(422, {"detail": "Write a question.", "code": "invalid_input",
                                  "fields": [{"path": "question", "message": "This value is required."}]})
    return _assist(assist.ask, item_id, q, recorded_label(_admin))


@router.get("/review/runs")
def review_runs(_admin: auth.Admin):
    """Recorded extraction runs (curation/runs): what was sent, every check, the values abstained on."""
    from curation import pipeline
    return pipeline.runs()


@router.get("/review/runs/{run_id}/replay")
def review_replay(run_id: str, _admin: auth.Admin):
    """Replay a recorded run: the same recorded outputs, checks re-run now (no PDF, no API key, no model call)."""
    from curation import pipeline
    if not RUN_ID.fullmatch(run_id) or ".." in run_id:      # a plain file name, never a path
        raise HTTPException(404, messages.NO_RUN)
    path = pipeline.RUNS / f"{run_id}.json"
    if not path.exists():
        raise HTTPException(404, messages.NO_RUN)
    rec = pipeline.replay(json.loads(path.read_text()))
    return {"run_id": run_id, "log": pipeline.log_lines(rec), "summary": rec["summary"]}


@router.get("/review/ready")
def review_ready(_admin: auth.Admin):
    """Company-years whose approved values are enough for a process template (A-N3-08, A-N3-15, A-N3-16)."""
    from curation import queue
    return _review(queue.ready)


@router.post("/review/contribute", status_code=201)
def review_to_contribute(body: dict, _admin: auth.Admin):
    """Approved values of one company-year -> process template -> the five Contribute steps."""
    from curation import queue
    from ingestion import contribute as ct
    who = recorded_label(_admin)
    if not body.get("entity") or not body.get("period"):
        raise HTTPException(422, {"detail": messages.ENTITY_PERIOD, "code": "invalid_input",
                                  "fields": [{"path": k, "message": "This value is required."}
                                             for k in ("entity", "period") if not body.get(k)]})
    payload = _review(queue.to_template, body["entity"], body["period"], body.get("source_id") or None)
    sent = _review(queue.open_submission, str(body["entity"]), str(body["period"]))
    if sent is not None:                 # one open submission per company-year: a second press must not add another
        raise HTTPException(409, {"detail": messages.already_sent(sent), "code": "duplicate"})
    return _contrib(ct.submit, "process", payload, who)
