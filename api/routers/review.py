"""N3, the review queue (PDF Fig. 2 "Approve"): values an AI extracted from company reports wait here for a
person to approve, reject or send back; approved values of one company-year become a process template. Admins only
(A-AUTH-08): values still waiting for review are not public."""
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
    """Company-years whose approved values are enough for a process template (A-N3-08)."""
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
    payload = _review(queue.to_template, body["entity"], body["period"])
    sent = _review(queue.open_submission, str(body["entity"]), str(body["period"]))
    if sent is not None:                 # one open submission per company-year: a second press must not add another
        raise HTTPException(409, {"detail": messages.already_sent(sent), "code": "duplicate"})
    return _contrib(ct.submit, "process", payload, who)
