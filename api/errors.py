"""One error shape for the whole API (docs/api_conventions.md).

Every 4xx and 5xx answer is JSON:

    {"detail": "<one calm sentence.>", "code": "<snake_case>", "request_id": "<hex>", ...}

plus `fields: [{path, message}]` for invalid values (422) and the extras some routes already send (retry_after on
429, position/line/column/sqlstate/hint from the SQL console). `detail` is always a string: the web app shows it.

install(app) registers the handlers on the API: HTTPException (any detail shape becomes the envelope), FastAPI's
request validation (the Pydantic list becomes `fields`), a database that cannot be reached (503) and a request body
over the limit (413, api/middleware.py BodyLimit), and a value the database cannot take (422: an id beyond its
range, say). Anything else that escapes a route is caught by api.middleware.Guard, which sits inside CORS
so the browser can read the 500 too.

Assumptions:
  A-API-01  Status codes: 400 only for a body that cannot be parsed (and SQL the console cannot run), 401 not
            signed in, 403 not allowed (also an action refused on your own account, and a wrong current
            password), 404 not found, 409 a real conflict with stored data (a duplicate, the last admin), 413 too
            large, 422 any invalid value (also one the database cannot hold, such as an id beyond its range), 429
            too many requests, 500 our fault, 501 not built, 503 the database or a setting is not available. The
            words of `detail` follow api/messages.py. The `code`
            is the status's default below unless a route names its own. A 500 never shows the error itself to
            the visitor: it is logged with the request id, which the answer carries so a report can be matched.
"""
from __future__ import annotations

import contextvars
import logging
import re
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("bharatlca.errors")

request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("bharatlca_request_id", default=None)

CODES = {400: "bad_request", 401: "not_signed_in", 403: "forbidden", 404: "not_found", 405: "method_not_allowed",
         409: "conflict", 411: "length_required", 413: "too_large", 415: "unsupported_media_type",
         422: "invalid_input", 429: "too_many_requests", 500: "internal", 501: "not_implemented",
         503: "unavailable"}
INTERNAL = "Something went wrong on our side. Please try again, and tell us the request id if it keeps happening."
DB_DOWN = "The database is not reachable right now. Try again in a moment."
TOO_LARGE = "The request is too large."
INVALID = "Some values are not valid."
BAD_JSON = "The request body is not valid JSON."
# Starlette's own words for an unknown address or method, said our way
_PLAIN = {"Not Found": "That address is not part of the API.",
          "Method Not Allowed": "That method is not allowed at this address.",
          "There was an error parsing the body": BAD_JSON}


class ApiError(HTTPException):
    """An HTTPException whose detail stays a plain string (so any app shows it as it is) and that names its own
    `code` and extras for the envelope: ApiError(403, "Only an admin can do this.", "forbidden")."""

    def __init__(self, status: int, detail: str, code: str | None = None, headers: dict | None = None,
                 **extra: Any):
        super().__init__(status, detail, headers)
        self.code, self.extra = code, extra


def request_id(request: Request | None = None) -> str | None:
    if request is not None:
        rid = getattr(request.state, "request_id", None) if hasattr(request, "state") else None
        if rid:
            return rid
    return request_id_var.get()


def code_for(status: int, detail: str | None = None) -> str:
    if status == 503 and detail:
        from api.settings import READ_ONLY_TEXT
        if detail == READ_ONLY_TEXT:
            return "read_only"
    return CODES.get(status, "client_error" if 400 <= status < 500 else "server_error")


def envelope(status: int, detail: str, code: str | None = None, request: Request | None = None,
             **extra: Any) -> dict:
    """The error body: detail, code, request_id, then any extras that are not None."""
    body = {"detail": detail, "code": code or code_for(status, detail), "request_id": request_id(request)}
    body.update({k: v for k, v in extra.items() if v is not None and k not in body})
    return body


def response(status: int, detail: str, code: str | None = None, request: Request | None = None,
             headers: dict | None = None, **extra: Any) -> JSONResponse:
    return JSONResponse(envelope(status, detail, code, request, **extra), status_code=status, headers=headers)


# ---------------------------------------------------------------- validation messages a person can act on
def _field_message(err: dict) -> str:
    t, ctx = err.get("type", ""), err.get("ctx") or {}
    if t == "missing":
        return "This value is required."
    if t in ("int_parsing", "int_type", "int_from_float"):
        return "Enter a whole number."
    if t in ("float_parsing", "float_type", "decimal_parsing"):
        return "Enter a number."
    if t in ("bool_parsing", "bool_type"):
        return "Enter true or false."
    if t in ("string_type", "str_type"):
        return "Enter text."
    if t in ("dict_type", "model_type", "model_attributes_type"):
        return "Send an object here."
    if t in ("list_type", "tuple_type", "set_type"):
        return "Send a list here."
    if t == "string_too_short":
        n = ctx.get("min_length", 1)
        return f"Enter at least {n} character{'' if n == 1 else 's'}."
    if t == "string_too_long":
        return f"Enter at most {ctx.get('max_length')} characters."
    if t in ("too_short", "too_long"):
        return "This list has the wrong number of items."
    if t in ("greater_than_equal", "greater_than"):
        return f"Enter {ctx.get('ge', ctx.get('gt'))} or more." if t == "greater_than_equal" else \
            f"Enter more than {ctx.get('gt')}."
    if t in ("less_than_equal", "less_than"):
        return f"Enter {ctx.get('le')} or less." if t == "less_than_equal" else f"Enter less than {ctx.get('lt')}."
    if t in ("literal_error", "enum"):
        expected = str(ctx.get("expected", "")).replace("'", "")
        return f"Choose one of: {expected}." if expected else "Choose one of the allowed values."
    if t == "string_pattern_mismatch":
        return "This value has the wrong form."
    if t in ("finite_number",):
        return "Enter a finite number."
    return "This value is not valid."


def _field_path(loc: tuple | list) -> str:
    parts = [str(p) for p in loc]
    if parts and parts[0] in ("body", "query", "path", "header", "cookie"):
        parts = parts[1:]
    return ".".join(parts) or "body"


def fields_of(errors: list[dict]) -> list[dict]:
    out, seen = [], set()
    for e in errors:
        path = _field_path(e.get("loc") or ())
        if path in seen:
            continue
        seen.add(path)
        out.append({"path": path, "message": _field_message(e)})
    return out


# ---------------------------------------------------------------- handlers
async def _http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    status, d = exc.status_code, exc.detail
    extra: dict[str, Any] = {}
    code = None
    if isinstance(exc, ApiError):
        code, extra = exc.code, dict(exc.extra)
    if isinstance(d, dict):                     # a route that sends its own extras: {"detail": ..., "code": ...}
        extra = {k: v for k, v in d.items() if k not in ("detail", "message", "code", "request_id")}
        code = d.get("code") if isinstance(d.get("code"), str) else None
        d = d.get("detail", d.get("message"))
    if not isinstance(d, str) or not d.strip():
        d = INTERNAL if status >= 500 else "That request could not be handled."
    d = _PLAIN.get(d, d)
    headers = dict(exc.headers) if exc.headers else None
    if status >= 500:
        log.warning("%s %s answered %d: %s", request.method, request.url.path, status, d)
    return response(status, d, code, request, headers=headers, **extra)


async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = list(exc.errors())
    if any(e.get("type") == "json_invalid" for e in errors):
        return response(400, BAD_JSON, "bad_json", request)
    return response(422, INVALID, "invalid_input", request, fields=fields_of(errors))


async def _db_down(request: Request, exc: Exception) -> JSONResponse:
    import psycopg
    if isinstance(exc, psycopg.errors.QueryCanceled):
        return response(503, "The database took too long to answer. Try again in a moment.", "db_timeout", request)
    log.warning("database not reachable on %s %s: %s", request.method, request.url.path,
                re.sub(r"\s+", " ", str(exc))[:300])
    return response(503, DB_DOWN, "db_unavailable", request)


async def _bad_value(request: Request, exc: Exception) -> JSONResponse:
    """A value the database cannot take (a number beyond its range, text where a number belongs): the request's
    fault, said plainly (422); PostgreSQL's own words go to the log."""
    log.info("database refused a value on %s %s: %s", request.method, request.url.path,
             re.sub(r"\s+", " ", str(exc))[:300])
    return response(422, INVALID, "invalid_input", request)


def install(app: FastAPI) -> None:
    """Register the envelope handlers on an app (api/main.py)."""
    import psycopg
    from sqlalchemy.exc import DataError as ORMDataError

    app.add_exception_handler(StarletteHTTPException, _http_exception)
    app.add_exception_handler(RequestValidationError, _validation)
    app.add_exception_handler(psycopg.OperationalError, _db_down)       # includes psycopg_pool.PoolTimeout
    app.add_exception_handler(psycopg.errors.DataError, _bad_value)    # 99999999999999999999 for an id, say
    # ORM queries wrap the driver's DataError, including out-of-range PostgreSQL bigint IDs.
    app.add_exception_handler(ORMDataError, _bad_value)
