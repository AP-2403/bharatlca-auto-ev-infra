"""Bad input on every route (docs/api_conventions.md): never a 500, always the error envelope, never a program's
own words. The routes are read from the API itself (app.openapi()), so a new route is covered without anyone adding
it here. Runs on $TEST_DATABASE_URL (the authdb fixture), signed in as an admin so that every check is reached."""
from __future__ import annotations

import re

import pytest

pytest.importorskip("fastapi")

# words that belong to Python, PostgreSQL or the file system, never to a message for people
PROGRAM_WORDS = re.compile(r"int\(\)|float\(\)|unhashable|could not convert|out of range|syntax for type|Traceback|"
                           r"NoneType|object has no attribute|invalid literal|psycopg|SQLSTATE|\.py\b|/app/|"
                           r"Input should be|value_error|type_error")
WEIRD_PATH = ("abc", "-1", "99999999999999999999", "x" * 300)
WEIRD_QUERY = ("abc", "-1", "99999999999999999999", "1e30", "", "[]", "x" * 300)
WEIRD_BODY = ([], {"a": 1}, 1e30, True, -1)                # none of them is text: every text field is wrong
BASE_PATH = {"table": "process", "vehicle_id": "compact-tigor-bev", "name": "methodology.md", "kind": "process",
             "action": "no-such-action", "run_id": "no-such-run"}
NOT_HERE = {("POST", "/auth/logout"), ("POST", "/auth/guest")}   # they end or replace the session the test uses
ALLOWED_5XX = {501, 503}                                    # not built yet; the database or a ranking is not there


def _check(r, what: str) -> None:
    assert r.status_code < 500 or r.status_code in ALLOWED_5XX, (what, r.status_code, r.text[:300])
    if r.status_code < 400:
        return
    assert r.headers["content-type"].startswith("application/json"), (what, r.headers["content-type"])
    body = r.json()
    assert isinstance(body.get("detail"), str) and body["detail"].strip(), (what, body)
    assert isinstance(body.get("code"), str) and re.fullmatch(r"[a-z_]+", body["code"]), (what, body)
    assert "request_id" in body, (what, body)
    assert not PROGRAM_WORDS.search(body["detail"]), (what, body["detail"])
    assert body["detail"][0].isupper() and body["detail"].rstrip()[-1] in ".!?", (what, body["detail"])
    for f in body.get("fields") or []:
        assert set(f) == {"path", "message"} and not PROGRAM_WORDS.search(f["message"]), (what, f)


def _url(path: str, values: dict) -> str:
    return re.sub(r"\{(\w+)(?::path)?\}", lambda m: str(values.get(m.group(1), "1")), path)


def _body_fields(spec: dict, op: dict) -> list[str]:
    content = (op.get("requestBody") or {}).get("content") or {}
    schema = (content.get("application/json") or {}).get("schema") or {}
    if "$ref" in schema:
        schema = spec["components"]["schemas"].get(schema["$ref"].rsplit("/", 1)[1], {})
    return list((schema.get("properties") or {}).keys()) or ["value"]


@pytest.mark.real_auth
def test_bad_input_on_every_route_gets_the_envelope_and_never_a_500(authdb):
    from api import main
    spec = main.app.openapi()
    me = authdb.account("admin")
    cl = authdb.sign_in(authdb.client(raise_server_exceptions=False), me)
    session = cl.cookies.get("bharatlca_session")
    base = BASE_PATH | {"user_id": me["id"]}
    seen = 0

    def send(method: str, url: str, **kw):
        cl.cookies.clear()
        cl.cookies.set("bharatlca_session", session)
        return cl.request(method, url, **kw)

    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            method = method.upper()
            if (method, path) in NOT_HERE:
                continue
            params = op.get("parameters") or []
            for p in (p for p in params if p["in"] == "path"):           # a wrong value in the address
                for v in WEIRD_PATH:
                    url = _url(path, base | {p["name"]: v})
                    _check(send(method, url, json={} if "requestBody" in op else None), f"{method} {url}")
                    seen += 1
            if method == "GET":                                            # a wrong value in the query
                for p in (p for p in params if p["in"] == "query"):
                    for v in WEIRD_QUERY:
                        _check(send(method, _url(path, base), params={p["name"]: v}),
                               f"{method} {path} ?{p['name']}={v[:20]}")
                        seen += 1
            if "requestBody" in op and "application/json" in op["requestBody"].get("content", {}):
                url = _url(path, base)
                for raw in (b"{not json", b"[1, 2]", b'"text"'):            # not an object, or not JSON at all
                    r = send(method, url, content=raw, headers={"content-type": "application/json"})
                    _check(r, f"{method} {path} body {raw!r}")
                    assert r.status_code in (400, 401, 403, 404, 413, 422), (method, path, raw, r.status_code)
                    seen += 1
                for v in WEIRD_BODY:                                       # every field of the wrong type
                    _check(send(method, url, json={k: v for k in _body_fields(spec, op)}),
                           f"{method} {path} fields={v!r}")
                    seen += 1
    assert seen > 600


@pytest.mark.real_auth
def test_guests_and_strangers_get_the_envelope_on_every_closed_route(authdb):
    """No session, then a guest session: 401 or 403 in the envelope, on every route that is not public."""
    from api import auth, main
    spec = main.app.openapi()
    stranger = authdb.client(raise_server_exceptions=False)
    guest = authdb.client(raise_server_exceptions=False)
    assert guest.post("/auth/guest").status_code == 200
    for path, ops in spec["paths"].items():
        for method in ops:
            m = method.upper()
            if auth.is_public(m, path):
                continue
            url = _url(path, BASE_PATH)
            r = stranger.request(m, url, json={} if m != "GET" else None)
            _check(r, f"{m} {url} without a session")
            assert r.status_code == 401 and r.json()["code"] == "not_signed_in", (m, path, r.status_code)
            r = guest.request(m, url, json={} if m != "GET" else None)
            _check(r, f"{m} {url} as a guest")


def test_unknown_filter_values_are_refused_not_answered_empty(client_admin):
    cl = client_admin
    r = cl.get("/vehicles", params={"case": "nope"})
    assert r.status_code == 422 and r.json()["fields"][0]["path"] == "case"
    assert cl.get("/vehicles", params={"case": "e-3W"}).status_code == 200
    r = cl.get("/contribute", params={"status": "weird"})
    assert r.status_code == 422 and r.json()["fields"] == [
        {"path": "status", "message": r.json()["fields"][0]["message"]}]
    assert cl.get("/review/queue", params={"status": "weird"}).status_code == 422
    assert cl.get("/provenance/processes", params={"limit": -5}).status_code == 422      # never a silent clamp


@pytest.fixture
def client_admin():
    from fastapi.testclient import TestClient

    from api import main
    return TestClient(main.app, raise_server_exceptions=False)


@pytest.mark.parametrize("body, path", [
    ({"vehicle_id": ["x"], "scenario": {"state": "IN-MH", "purchase_year": 2026}}, "vehicle_id"),
    ({"vehicle_id": "compact-tigor-bev", "scenario": {"state": "IN-MH", "purchase_year": "abc"}},
     "scenario.purchase_year"),
    ({"vehicle_id": "compact-tigor-bev", "scenario": {"purchase_year": 2026}}, "scenario.state"),
    ({"vehicle_id": "compact-tigor-bev", "scenario": {"state": "IN-MH", "purchase_year": 2026,
                                                       "recycled_content": "x"}}, "scenario.recycled_content"),
    ({"vehicle_id": "compact-tigor-bev", "scenario": {"state": "IN-MH", "purchase_year": 2026}, "n_runs": 0},
     "n_runs"),
])
def test_assess_names_the_field_that_is_wrong(client_admin, body, path):
    """All missing or wrong fields at once, by name, in plain words (not one at a time, not Python's words)."""
    r = client_admin.post("/assess", json=body)
    assert r.status_code == 422 and r.json()["code"] == "invalid_input"
    assert path in [f["path"] for f in r.json()["fields"]], r.json()
    _check(r, "/assess")


def test_engine_refusals_are_said_plainly(client_admin):
    sc = {"state": "IN-MH", "purchase_year": 2026}
    for body in ({"vehicle_id": "compact-tigor-bev", "scenario": sc | {"eol_mode": "landfill"}},
                 {"vehicle_id": "compact-tigor-bev", "scenario": {"state": "IN-XX", "purchase_year": 2026}},
                 {"vehicle_id": "nope", "scenario": sc}):
        r = client_admin.post("/assess", json=body | {"n_runs": 1})
        assert r.status_code in (404, 422), r.text
        _check(r, f"/assess {body}")
    r = client_admin.post("/battery", json={"chemistries": ["x"], "n_runs": 1})
    assert r.status_code == 422 and r.json()["detail"] == "Choose battery chemistries from the list."
    r = client_admin.get("/quality/gaps", params={"case_study": "CS-C"})
    assert r.status_code == 422 and "CS-C" not in r.json()["detail"]


# ---------------------------------------------------------------- the words themselves
def _literal_messages():
    """Every message written into an HTTPException / ApiError in api/ (a literal or the first part of an f-string),
    with where it is."""
    import ast
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "api"
    consts: dict[str, str] = {}
    out = []
    for f in sorted(root.rglob("*.py")):
        tree = ast.parse(f.read_text())
        for node in ast.walk(tree):                  # module constants: NO_USER = "That account was not found."
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(
                    node.value.value, str):
                for t in node.targets:
                    if isinstance(t, ast.Name) and t.id.isupper():
                        consts[t.id] = node.value.value
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) in
                    ("HTTPException", "ApiError") and len(node.args) >= 2):
                continue
            arg = node.args[1]
            if isinstance(arg, ast.Dict):
                arg = next((v for k, v in zip(arg.keys, arg.values) if getattr(k, "value", None) == "detail"), None)
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                out.append((f"{f.name}:{node.lineno}", arg.value))
            elif isinstance(arg, ast.JoinedStr) and isinstance(arg.values[0], ast.Constant):
                tail = arg.values[-1].value if isinstance(arg.values[-1], ast.Constant) else "."
                head = "".join(v.value if isinstance(v, ast.Constant) else "x" for v in arg.values)
                out.append((f"{f.name}:{node.lineno}", head[:-len(tail)] + tail if tail else head))
            elif isinstance(arg, ast.Name) and arg.id in consts:
                out.append((f"{f.name}:{node.lineno}", consts[arg.id]))
    return out


def test_every_message_in_the_api_is_a_sentence():
    """Sentence case and a full stop, no Python or SQL words, no assumption codes or file paths (api/messages.py)."""
    found = _literal_messages()
    assert len(found) > 60
    for where, text in found:
        t = text.strip()
        assert t and t[0].isupper() and t[-1] in ".!?", (where, text)
        assert not PROGRAM_WORDS.search(t), (where, text)
        assert not re.search(r"\bA-[A-Z0-9]+-\d+\b|`|\bpython -m\b", t), (where, text)


def test_other_layers_are_reworded():
    from api import messages
    assert messages.plain("submission 12 not found") == "That submission was not found."
    assert messages.plain("the reviewer must be a different person from the submitter (A-C-02)") == (
        "The reviewer must be a different person from the submitter. Ask another admin to decide.")
    assert messages.plain("release v1.2.0 exists") == "Release v1.2.0 already exists. Choose another version."
    assert messages.plain("source 'x' is not in data/sources.csv") == "Source 'x' is not in the source register."
    assert "(A-" not in messages.plain("approve Scope 1 and Scope 2 first (A-N3-08)")
    assert messages.plain("invalid literal for int() with base 10: 'x'") == messages.INVALID
    assert messages.engine("scenario.purchase_year is required") == "Fill in the purchase year."
    assert messages.engine("'vehicle_id'") == messages.INVALID                 # str(KeyError('vehicle_id'))
    assert messages.engine("no grid factors for state 'IN-XX', scenario 'planned'").startswith("There are no grid")
    assert messages.engine("The lifetime must be shorter.") == "The lifetime must be shorter."


def test_one_form_for_every_moment():
    from datetime import UTC, date, datetime, timedelta, timezone

    from api.http import ts
    ist = timezone(timedelta(hours=5, minutes=30))
    assert ts(datetime(2026, 12, 9, 23, 31, 30, 198_435, tzinfo=ist)) == "2026-12-09T18:01:30.198Z"
    assert ts(datetime(2026, 12, 9, 18, 1, 30, tzinfo=UTC)) == "2026-12-09T18:01:30.000Z"
    assert ts(datetime(2026, 12, 9, 18, 1, 30)) == "2026-12-09T18:01:30.000Z"          # no zone: UTC
    assert ts("2026-12-09T23:31:30.198435+05:30") == "2026-12-09T18:01:30.198Z"        # text from another layer
    assert ts(date(2026, 12, 9)) == ts("2026-12-09") == "2026-12-09"                   # a date stays a date
    assert ts(None) is None and ts("not a moment") == "not a moment"
