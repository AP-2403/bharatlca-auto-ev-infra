"""Adding data: the five steps of a contribution (PDF §5) and the releases that publish them (ingestion/
contribute.py does the work). Who is recorded is the signed-in account (A-C-03); who sees what is A-C-09."""
from __future__ import annotations

import json
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from api import auth, messages
from api.http import ts
from db.connect import connect

router = APIRouter()

# the stored states of a submission (db/schema.sql); a filter on anything else is refused (422)
SubmissionStatus = Literal["submitted", "checks_failed", "checks_passed", "approved", "rejected", "released"]
LIST_DEFAULT, LIST_MAX = 500, 1000                 # GET /contribute: newest first, at most this many per answer


def recorded_label(admin: dict) -> str:
    """The signed-in admin or editor as recorded on a submission, decision, release or sign-off: a public label,
    display name and account number, never the sign-in email (A-C-03). These records are readable by any session,
    guest included."""
    from ingestion.contribute import account_label
    if not isinstance(admin.get("id"), int) or isinstance(admin.get("id"), bool):
        raise HTTPException(403, messages.NOT_RECORDABLE)
    return account_label(admin.get("name"), admin["id"])


def _admin_or_none(request: Request) -> dict | None:
    """The signed-in admin or editor, or None for anyone else: read routes that also have a public view (A-C-09).
    An editor sees the public view plus its own submissions (A-AUTH-08)."""
    who = getattr(request.state, "auth_user", None) or auth.current(request)
    return who if who and who.get("role") in ("admin", "editor") else None


MaybeAdmin = Annotated[dict | None, Depends(_admin_or_none)]


def _visibility(viewer: dict | None) -> tuple[bool, int | None]:
    """(public view only, own account number) of a viewer: an admin sees everything, an editor the public view
    and its own submissions, anyone else the public view (A-C-09, A-AUTH-08)."""
    if viewer is None:
        return True, None
    if viewer.get("role") == "admin":
        return False, None
    own = viewer.get("id")
    return True, own if isinstance(own, int) and not isinstance(own, bool) else None


def _stamp(x: Any) -> Any:
    """Moments of a submission or release in the API's one form (A-API-05): created_at, and each step's at."""
    if isinstance(x, list):
        return [_stamp(i) for i in x]
    if isinstance(x, dict):
        out = dict(x)
        if "created_at" in out:
            out["created_at"] = ts(out["created_at"])
        if isinstance(out.get("steps"), list):
            out["steps"] = [s | {"at": ts(s.get("at"))} if isinstance(s, dict) else s for s in out["steps"]]
        return out
    return x


def _contrib(fn, *a, **k):
    from ingestion import contribute as ct
    try:
        with connect() as c:
            return _stamp(fn(c, *a, **k))
    except LookupError as e:
        raise HTTPException(404, messages.plain(e.args[0] if e.args else "")) from e
    except (ct.ContributeError, ValueError, KeyError) as e:
        raise HTTPException(422, messages.plain(e.args[0] if e.args else "")) from e


async def _template_body(request: Request) -> tuple[str, dict]:
    """{kind, payload} from a JSON body of at most MAX_PAYLOAD_BYTES (A-C-04), read before it is parsed."""
    from ingestion import contribute as ct
    limit = ct.MAX_PAYLOAD_BYTES
    size = request.headers.get("content-length", "")
    too_large = {"detail": messages.template_too_large(limit // 1_000_000), "code": "too_large"}
    if size.isdigit() and int(size) > limit:
        raise HTTPException(413, too_large)
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > limit:
            raise HTTPException(413, too_large)
    try:
        body = json.loads(buf)
    except ValueError as e:
        if "json" not in request.headers.get("content-type", ""):        # a form without its file, say
            raise HTTPException(422, messages.ATTACH_TEMPLATE) from e
        raise HTTPException(400, {"detail": messages.NOT_JSON, "code": "bad_json"}) from e
    if not isinstance(body, dict):
        raise HTTPException(422, messages.SEND_KIND_AND_PAYLOAD)
    kind, payload = body.get("kind"), body.get("payload")
    if kind not in ct.KINDS:
        raise HTTPException(422, {"detail": messages.TEMPLATE_KIND, "code": "invalid_input",
                                  "fields": [{"path": "kind", "message": "Choose process, bom or grid."}]})
    if not isinstance(payload, dict):
        raise HTTPException(422, {"detail": messages.TEMPLATE_OBJECT, "code": "invalid_input",
                                  "fields": [{"path": "payload", "message": "Send an object here."}]})
    return kind, payload


async def _template_file(request: Request, who: str) -> tuple[str, dict]:
    """{kind, file} from a multipart form: a filled .xlsx or .json template of at most MAX_UPLOAD_BYTES (A-C-04)."""
    from starlette.datastructures import UploadFile as FormFile

    from ingestion import contribute as ct
    limit = ct.MAX_UPLOAD_BYTES
    too_large = {"detail": messages.file_too_large(limit // 1_000_000), "code": "too_large"}
    size = request.headers.get("content-length", "")
    if not size.isdigit():          # the server reads no more than the declared length, so the limit below holds
        raise HTTPException(411, messages.SEND_SIZE)
    if int(size) > limit + 64_000:                                    # the file plus the form's own few lines
        raise HTTPException(413, too_large)
    form = await request.form(max_files=1, max_fields=4)
    kind, file = form.get("kind"), form.get("file")
    if kind not in ct.KINDS:
        raise HTTPException(422, {"detail": messages.TEMPLATE_KIND, "code": "invalid_input",
                                  "fields": [{"path": "kind", "message": "Choose process, bom or grid."}]})
    if not isinstance(file, FormFile):
        raise HTTPException(422, messages.ATTACH_TEMPLATE)
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, too_large)
    try:                                       # parsing a 5 MB workbook must not hold up every other request
        return kind, await run_in_threadpool(ct.read_template, kind, file.filename or "", data, who)
    except (ct.ContributeError, ValueError, KeyError) as e:
        raise HTTPException(422, messages.template_unreadable(e.args[0] if e.args else "")) from e


@router.get("/templates/{kind}")
def template_file(kind: str):
    """Step 1: the blank Excel template (contracts/templates/*.xlsx, generated from the frozen JSON Schemas)."""
    from pathlib import Path
    if kind not in ("process", "bom", "grid"):
        raise HTTPException(404, messages.NO_TEMPLATE)
    p = Path(__file__).resolve().parents[2] / "contracts" / "templates" / f"{kind}_template.xlsx"
    return FileResponse(p, filename=p.name,
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@router.post("/contribute", status_code=201)
async def contribute(request: Request, _admin: auth.Editor):
    """Steps 1-3 from a filled template file (multipart {kind, file}). The submitter is the signed-in editor or
    admin (A-C-03). The form is read here, after the role check, never before it, and within the size limit
    (A-C-04)."""
    from ingestion import contribute as ct
    who = recorded_label(_admin)
    if not request.headers.get("content-type", "").startswith("multipart/form-data"):
        raise HTTPException(422, messages.ATTACH_AS_FORM)
    kind, payload = await _template_file(request, who)
    return await run_in_threadpool(_contrib, ct.submit, kind, payload, who)


@router.get("/contribute/options")
def contribute_options():
    """What the Add data form offers: allowed licences, the templates' fixed choices (read from the JSON Schemas),
    gap-filling levels, plausibility ranges and size limits. Nothing here is a second copy of a rule."""
    from pathlib import Path

    from ingestion import contribute as ct
    from integration.gapfill import LEVELS
    from integration.validate import LAB_ENERGY_RANGES, MASS_BALANCE_TOL
    from scripts.check_sources import ALLOWED
    d = Path(__file__).resolve().parents[2] / "contracts" / "templates"
    proc = json.loads((d / "process.schema.json").read_text())["$defs"]
    bom = json.loads((d / "bom.schema.json").read_text())["properties"]
    grid = json.loads((d / "grid.schema.json").read_text())["properties"]
    v, line = bom["vehicle"]["properties"], bom["bom"]["items"]["properties"]
    sy, ch = grid["state_year"]["items"]["properties"], grid["charging_profile"]["items"]["properties"]
    return {
        "kinds": list(ct.KINDS), "licences": sorted(ALLOWED), "tiers": proc["source"]["properties"]["tier"]["enum"],
        "flow_kinds": proc["flow"]["properties"]["kind"]["enum"],
        "gapfill_levels": [{"level": k, "label": lab} for k, lab in sorted(LEVELS.items())],
        "bom": {"segments": v["segment"]["enum"], "powertrains": v["powertrain"]["enum"],
                "lab_energy_units": v["lab_energy_unit"]["enum"], "lab_cycles": v["lab_cycle"]["enum"],
                "components": line["component"]["enum"], "origins": line["origin"]["enum"],
                "mass_balance_tolerance": MASS_BALANCE_TOL,
                "lab_energy_ranges": [{"powertrain": p, "unit": u, "min": lo, "max": hi}
                                      for (p, u), (lo, hi) in LAB_ENERGY_RANGES.items()]},
        "grid": {"scenarios": sy["scenario"]["enum"], "charging_profiles": ch["profile"]["enum"],
                 "year_min": sy["year"]["minimum"], "year_max": sy["year"]["maximum"]},
        "max_payload_bytes": ct.MAX_PAYLOAD_BYTES, "max_upload_bytes": ct.MAX_UPLOAD_BYTES,
    }


@router.post("/contribute/check")
async def contribute_check(request: Request, _admin: auth.Editor):
    """Steps 2-3 without saving (A-C-05): the checks and proposed data-quality score of a template, sent as JSON
    {kind, payload} or as a filled file (multipart {kind, file}). The answer includes the payload as checked."""
    from ingestion import contribute as ct
    who = recorded_label(_admin)
    if request.headers.get("content-type", "").startswith("multipart/form-data"):
        kind, payload = await _template_file(request, who)
    else:
        kind, payload = await _template_body(request)
    return await run_in_threadpool(_contrib, ct.check, kind, payload, who)


@router.post("/contribute/json", status_code=201)
async def contribute_json(request: Request, _admin: auth.Editor):
    """Steps 1-3 from a template sent as JSON {kind, payload}, as the Add data form builds it (same as an upload)."""
    from ingestion import contribute as ct
    who = recorded_label(_admin)
    kind, payload = await _template_body(request)
    return await run_in_threadpool(_contrib, ct.submit, kind, payload, who)


def list_submissions(conn, status: str | None, public: bool, own: int | None, limit: int,
                     offset: int) -> tuple[list[dict], int]:
    """(one page of submissions, newest first, without their templates; how many match). Two queries whatever
    the page size: the submissions with a count of all that match, then the steps of exactly those (A-C-09: the
    public view is approved and released ones, plus the viewer's own when `own` is an account number)."""
    from ingestion.contribute import PUBLIC_STATUSES
    where, args = [], []
    if status:
        where.append("status = %s")
        args.append(status)
    if public and own is not None:                 # the submitter label ends in "(#<account>)" (A-C-03)
        where.append(r"(status = ANY(%s) OR btrim(submitter) ~ ('\(#' || %s::bigint || '\)$'))")
        args += [list(PUBLIC_STATUSES), int(own)]
    elif public:
        where.append("status = ANY(%s)")
        args.append(list(PUBLIC_STATUSES))
    with conn.cursor() as cur:
        cur.execute("""SELECT id, submitter, template_kind, status, reviewer, release_version, created_at,
                              check_results->'checks', check_results->'dq_score', check_results->'dq_proposed',
                              check_results->'note', count(*) OVER ()
                       FROM submission""" + (" WHERE " + " AND ".join(where) if where else "")
                    + " ORDER BY id DESC LIMIT %s OFFSET %s", [*args, limit, offset])
        rows = cur.fetchall()
        ids = [str(r[0]) for r in rows]
        steps: dict[str, list[dict]] = {i: [] for i in ids}
        if ids:                                    # the record-history index serves the overlap (migration 004)
            cur.execute("""SELECT object_id, action, actor, at, after FROM audit_log
                           WHERE object_type = 'submission' AND string_to_array(object_id, ',') && %s::text[]
                             AND object_id = ANY(%s) ORDER BY id""", (ids, ids))
            for oid, action, actor, at, after in cur.fetchall():
                steps[oid].append({"action": action, "actor": actor, "at": ts(at), "detail": after})
    total = rows[0][11] if rows else 0
    if not rows and offset:                        # a page past the end still says how many there are
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM submission" + (" WHERE " + " AND ".join(where) if where else ""), args)
            total = cur.fetchone()[0]
    return [{"id": r[0], "submitter": r[1], "kind": r[2], "status": r[3], "reviewer": r[4],
             "release_version": r[5], "created_at": ts(r[6]), "checks": r[7] or [], "dq_score": r[8],
             "dq_proposed": r[9], "note": r[10], "steps": steps[str(r[0])]} for r in rows], total


@router.get("/contribute")
def contributions(viewer: MaybeAdmin, response: Response, status: SubmissionStatus | None = None,
                  limit: Annotated[int, Query(ge=1, le=LIST_MAX)] = LIST_DEFAULT,
                  offset: Annotated[int, Query(ge=0, le=10_000_000)] = 0):
    """Submissions, newest first: all of them for an admin, approved and released ones for anyone else, plus an
    editor's own (A-C-09). At most `limit` per answer (500 unless asked; the X-Total-Count header says how many
    match); an unknown status is refused (422) rather than answered with an empty list."""
    public, own = _visibility(viewer)
    with connect() as c:
        items, total = list_submissions(c, status, public, own, limit, offset)
    response.headers["X-Total-Count"] = str(total)
    return items


@router.get("/contribute/{submission_id}")
def contribution(submission_id: int, viewer: MaybeAdmin):
    """One submission; one not yet approved (or rejected) is found by admins and its own submitter only (A-C-09)."""
    from ingestion import contribute as ct
    public, own = _visibility(viewer)
    return _contrib(ct.get, submission_id, False, public, own)


@router.get("/contribute/{submission_id}/payload")
def contribution_payload(submission_id: int, _admin: auth.Admin):
    """One submission with the template itself, for the admins who review it: a dataset is public once a reviewer
    has approved it (A-DB-02), and the review screen has to show it before that."""
    from ingestion import contribute as ct
    return _contrib(ct.get, submission_id, True)


@router.post("/contribute/{submission_id}/decision")
def contribution_decision(submission_id: int, body: Annotated[dict, Body()], _admin: auth.Admin):
    """Step 4. The reviewer is the signed-in admin and must be another account than the submitter (A-C-02, A-C-03)."""
    from ingestion import contribute as ct
    if body.get("decision") not in ("approve", "reject"):
        raise HTTPException(422, {"detail": messages.DECISION, "code": "invalid_input",
                                  "fields": [{"path": "decision", "message": "Choose approve or reject."}]})
    dq = body.get("dq_score")
    if dq is not None and (isinstance(dq, bool) or not isinstance(dq, int | float)):
        raise HTTPException(422, {"detail": messages.DQ_SCORE, "code": "invalid_input",
                                  "fields": [{"path": "dq_score", "message": "Enter a number from 1 to 5."}]})
    note = body.get("note")
    if note is not None and not isinstance(note, str):
        raise HTTPException(422, {"detail": messages.NOTE_TEXT, "code": "invalid_input",
                                  "fields": [{"path": "note", "message": "Enter text."}]})
    return _contrib(ct.decide, submission_id, recorded_label(_admin), body["decision"] == "approve", dq,
                    note or None)


@router.get("/releases")
def releases():
    from ingestion import contribute as ct
    return _contrib(ct.list_releases)


@router.post("/releases", status_code=201)
def make_release(body: Annotated[dict, Body()], _admin: auth.Admin):
    """Step 5. Recorded as published by the signed-in admin (A-C-03)."""
    from ingestion import contribute as ct
    version, notes = body.get("version") or None, body.get("notes") or None
    if not all(x is None or isinstance(x, str) for x in (version, notes)):
        raise HTTPException(422, messages.VERSION_NOTES_TEXT)
    return _contrib(ct.release, recorded_label(_admin), version, notes)
