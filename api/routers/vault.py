"""N8, the confidential supplier vault: one value in, only a receipt back; aggregates are shown only where enough
suppliers contributed and none dominates (ingestion/vault.py)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from api import auth, messages
from api.errors import ApiError
from api.routers.contribute import _contrib, recorded_label
from db.connect import connect

router = APIRouter()


def _vault(fn, *a):
    from ingestion import vault
    try:
        with connect() as c:
            return fn(c, *a)
    except LookupError as e:
        raise HTTPException(404, messages.plain(e.args[0] if e.args else "")) from e
    except vault.VaultError as e:
        raise HTTPException(422, messages.plain(e.args[0] if e.args else "")) from e


@router.post("/vault/entries", status_code=201)
def vault_submit(body: dict, _admin: auth.Editor):
    """Store one confidential supplier value; only a receipt comes back. No route returns individual entries."""
    from ingestion import vault
    keys = ("contributor", "product", "product_unit", "metric", "value", "year")
    if missing := [k for k in keys if k not in body]:
        raise HTTPException(422, {"detail": messages.vault_missing(missing), "code": "invalid_input",
                                  "fields": [{"path": k, "message": "This value is required."} for k in missing]})
    return _vault(vault.submit, *(body[k] for k in keys))


@router.get("/vault/aggregates")
def vault_aggregates(who: auth.Session):
    """Aggregates per product, metric and year; values only where >= 5 contributors and no dominant one, rounded.
    Editor or admin (A-N8-05): reading, so also during read-only maintenance."""
    from ingestion import vault
    if not auth.at_least(who.get("role"), "editor"):
        guest = who.get("role") == "guest" or who.get("id") is None
        raise ApiError(403, messages.VAULT_EDITORS_ONLY, "guest_not_allowed" if guest else "forbidden")
    return _vault(vault.aggregates)


@router.post("/vault/aggregates/contribute", status_code=201)
def vault_to_contribute(body: dict, _admin: auth.Admin):
    """Send one publishable aggregate into the five-step Contribute flow as a process template, submitted by the
    signed-in admin (A-C-03)."""
    from ingestion import contribute as ct
    from ingestion import vault
    who = recorded_label(_admin)
    if not body.get("key") or not isinstance(body["key"], str):
        raise HTTPException(422, {"detail": messages.VAULT_KEY, "code": "invalid_input",
                                  "fields": [{"path": "key", "message": "This value is required."}]})
    payload = _vault(vault.to_template, body["key"])
    return _contrib(ct.submit, "process", payload, who)
