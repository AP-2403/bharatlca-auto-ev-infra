# API conventions

How the BharatLCA-Auto API behaves on every route. The code is the source: `api/errors.py` (error shape),
`api/messages.py` (the words), `api/http.py` (timestamps), `api/middleware.py` (request pipeline),
`db/connect.py` (connection pools), `api/main.py` (app set-up) and `api/routers/` (the routes by area). The
contract (`contracts/api/openapi.yaml`) repeats these rules in its description and its `Error` schema;
`tests/test_contract.py` checks that the code serves exactly the contract's operations and parameters, and
`tests/test_api_errors.py` sends bad input to every route.

## Where the routes are

| Module | Routes |
|---|---|
| `api/routers/meta.py` | `/health`, `/health/ready`, `/meta/release`, `/sources`, `/files/{name}`, `/states`, `/showcase` |
| `api/routers/provenance.py` | `/provenance/...`: trace of a value, processes, source sign-off |
| `api/routers/engine.py` | `/vehicles`, `/assess`, `/compare`, `/grid/factors`, `/map`, `/insights`, `/battery`, `/export/pcf/{id}` |
| `api/routers/quality.py` | `/quality/summary`, `/quality/gaps`, `/quality/gaps.csv` |
| `api/routers/contribute.py` | `/templates/{kind}`, `/contribute...`, `/releases` |
| `api/routers/vault.py`, `review.py`, `exports.py` | `/vault/...`, `/review/...`, `/export/openlca` |
| `api/auth.py`, `dbexplorer.py`, `settings.py`, `account.py`, `admin.py` | `/auth`, `/db`, `/site`, `/me`, `/admin` |

`api/main.py` only makes the app, adds the middleware and includes the routers; the session check
(`auth.require_session`) sits on the app itself, so it covers every router.

## Errors

Every 4xx and 5xx answer is JSON:

```json
{"detail": "Some values are not valid.", "code": "invalid_input", "request_id": "3f9c0a1b2c3d4e5f",
 "fields": [{"path": "reference_year", "message": "Enter a whole number."}]}
```

- `detail` is always one string, written for people: sentence case, a full stop, no Python, SQL, file paths or
  internal codes. The web app shows it as it is.
- `code` is for programs (snake_case). Defaults by status: `bad_request` / `bad_json` 400, `not_signed_in` 401,
  `forbidden` 403, `not_found` 404, `method_not_allowed` 405, `conflict` 409, `too_large` 413, `invalid_input`
  422, `too_many_requests` 429, `internal` 500, `not_implemented` 501, `unavailable` 503. More specific codes:

  | Code | Status | Meaning |
  |---|---|---|
  | `wrong_password` | 401, 403 | the email and password do not match (sign-in, 401); the current password is wrong (403) |
  | `guest_not_allowed` | 403 | a guest asked for something that needs an account |
  | `token_not_allowed` | 403 | an API token asked for a personal or admin route |
  | `duplicate` | 409 | an account with this email already exists |
  | `last_admin` | 409 | the change would leave the site without an active admin |
  | `synthetic` | 409 | a source of synthetic values cannot be signed off |
  | `too_many_tries` | 429 | too many wrong passwords or sign-ins from this address (`retry_after`) |
  | `read_only_query`, `query_error`, `query_timeout` | 400 | the SQL console refused, could not run, or stopped a query |
  | `read_only` | 503 | read-only maintenance |
  | `db_unavailable`, `db_busy`, `db_timeout` | 503 | the database cannot be reached, is busy, or took too long |
  | `not_ready` | 503 | readiness check, or a precomputed result not built yet |
  | `not_configured` | 503 | an optional part is not set up on this server (Google sign-in, the explorer's login) |
- `request_id` equals the `X-Request-ID` response header and is on the server's log line, so a report can be
  matched to the log.
- `fields` lists invalid values (422), one `{path, message}` per field. FastAPI's own validation list is never
  sent.
- Route extras stay: `retry_after` on 429; `position`, `line`, `column`, `sqlstate`, `hint` from the SQL console.
- An error that no route handled becomes a 500 with `code: "internal"`; the traceback goes to the log only. It
  carries the CORS headers, so the browser can read it.

Status rules: 400 only for a body that cannot be parsed (or SQL the console cannot run); 422 for any invalid
value (also a filter, sort, column or search in `/db`, an unknown case study or status, a number the database
cannot hold); 401 not signed in; 403 not allowed (also any action refused on your own account, and a wrong current
password); 404 not found; 409 a real conflict with stored data; 413 too large; 429 too many requests; 503 the
database, a setting or a precomputed result is not available.

A route sends its own code with `HTTPException(status, {"detail": ..., "code": ...})`, or with
`errors.ApiError(status, detail, code, **extras)`, which keeps `detail` a plain string for any app that mounts
the dependency without these handlers (api/auth.py uses it).

## Messages

`detail` follows one style (`api/messages.py`): sentence case, a full stop, plain words, and what to do next,
in the form "<what happened>. <what to do>." Examples: "Email or password is not right.", "Only an admin can do
this. Ask an admin if you need it done.", "An account with this email already exists. Sign in instead.",
"Choose a case study from the list.". A guest is never called an account. The access levels are named as in the
app (`web/src/auth/access.ts`): Read-only access, Read & write access, Full access (admin); the command line
(`python -m api.auth`) prints the same words.

- No Python, SQL, file paths, environment variables, command lines or assumption codes in `detail`: those go to
  the log, under the request id.
- Words from other layers are brought into this style on the way out: `messages.plain()` for the data layers
  (ingestion/, curation/), `messages.engine()` for the calculation engine (engine/). Anything that reads like a
  program's own error becomes "Some values are not valid.".
- Invalid values are named one by one in `fields` (all of them at once, not one per try).
- The one exception is the SQL console (`POST /db/query`): there the person wrote the SQL, so `detail` repeats
  PostgreSQL's own sentence about it ("Column "nme" does not exist."), with `position`, `line`, `column`,
  `sqlstate` and `hint`.
- `tests/test_api_errors.py` checks every literal message in `api/` for this style.

## Times

Every moment (timestamptz) is sent in one form, from `api/http.py ts()`: UTC, RFC 3339, milliseconds and `Z`
(`"2026-12-09T18:01:30.198Z"`); a moment without a zone is read as UTC (A-API-05). Calendar dates stay
`YYYY-MM-DD` (the release date, for example). The web app shows moments in the person's own time-zone setting.
Two documented exceptions: the cells of the database explorer keep the database's own precision (they are data,
and a filter may compare them exactly), and its chart buckets are in India time with the offset written out
(A-DB-06).

## Names of people

Who made a change to the data (the audit log's `actor`) is a name for editors and admins only. Guests and
read-only accounts get the same words the web app shows, "A reviewer" or "A contributor", in `/db/activity`, a
record's history and the `audit_log` rows and search; automatic steps keep their own name (`etl:...`, `system`).
For them an `actor=` filter matches automatic steps only (A-DB-11). The free query console, charts and column
profiles read the column as stored. A source's `provenance.approver` is part of the released data and is shown to
everyone.

## Headers

On every answer: `X-Request-ID` (the caller's own id is kept when it is 8 to 64 letters, digits or dashes),
`X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`,
`Cross-Origin-Resource-Policy: same-site`, `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'`
(not on `/docs`, which loads its own scripts), and `Strict-Transport-Security: max-age=31536000;
includeSubDomains` when the request came over https (directly or through a proxy, A-AUTH-06).

Caching (A-API-03):

| Route | Cache-Control |
|---|---|
| `GET /showcase`, `/meta/release` (no session needed) | `public, max-age=300` + ETag |
| `GET /states`, `/sources` (session needed, so never in a shared cache) | `private, max-age=300` + ETag |
| `GET /site/banner` | `public, max-age=30` + ETag |
| `GET /db/info`, `/db/schema`, `/db/query/examples`, `/contribute/options` | `private, max-age=60` + ETag |
| everything else | `no-store` (unless the route sets its own) |

A request with `If-None-Match` equal to the ETag gets `304` with no body. Bodies of 1 KB or more are gzipped when
the client sends `Accept-Encoding: gzip`.

CORS: the origins in `BHARATLCA_ALLOWED_ORIGINS` (comma separated), and on this machine the web dev server and its
preview (`http://localhost:5173`, `http://localhost:4173` and their `127.0.0.1` forms) only when
`BHARATLCA_DEV_CORS=on`; another local port must be listed in `BHARATLCA_ALLOWED_ORIGINS`. docker-compose.yml
switches it on for local development; the hosted image leaves it off, because the web app and the API share one
address there. Methods GET, POST, PUT, PATCH, DELETE; request headers Content-Type, Authorization, X-Request-ID;
credentials allowed; X-Request-ID, Retry-After, Content-Disposition and X-Total-Count readable by the web app.

## Limits

- Request bodies: at most 64 KB, else 413 `too_large` (A-API-04). The template routes keep their own limits:
  2 MB as JSON (`POST /contribute/json`, `/contribute/check`), 5 MB as a file (`POST /contribute`).
- Requests per visitor: see `api/ratelimit.py` (A-DEP-01); a 429 carries `retry_after` and a `Retry-After`
  header.
- Engine runs: `n_runs` 1 to 10,000; compare and insights take 2 to 4 alternatives and each grid scenario once.
- Lists: `GET /contribute` answers at most `limit` submissions (default 500, at most 1,000) from `offset`, newest
  first, with the number that match in `X-Total-Count`; `GET /provenance/processes` takes `limit` 1 to 500.
  Out-of-range values get 422, never a silent clamp. Offsets go up to 10,000,000.

## Health

- `GET /health`: liveness. The process answers `{"status": "ok"}`; nothing else is touched.
- `GET /health/ready`: readiness, public. Runs `SELECT 1` as the read-write and the read-only login (about 2 s at
  most each) and checks that the migrations are applied. `200 {"status": "ready", "db": "ok", "reader": "ok",
  "migrations": "ok", "engine_warm": true|false, "version": "...", "pools": {...}}`, or `503` with the same
  fields, the failing part named, and the error envelope (`code: "not_ready"`). docker-compose.yml uses it as the
  container health check.

## Connections

The running API keeps two pools (`psycopg_pool`): one for the read-write login, one for the read-only explorer
login, keyed by connection string, opened when the app starts and closed when it stops (A-DEP-08). Behind a
transaction-mode pooler (Neon `-pooler` hosts) the pools never prepare statements (A-DEP-04). Scripts, the
command line and tests that switch `DATABASE_URL` connect directly, as before. `BHARATLCA_DB_POOL=off` switches
the pools off; `BHARATLCA_DB_POOL_MAX` sets the largest pool (default 10).

One session lookup per request: the signed-in person is read once and every role check after that reuses it.

## Heavy work

The N4 data-gap rankings are computed ahead of time by `python -m scripts.build_gaps` into
`data/processed/gaps_CS-A.json` and `gaps_CS-B.json`; `GET /quality/gaps` only reads them (A-G-08). The admin's
Maintenance action "Reload the calculator data" rebuilds them in a separate process.

## Logs

One JSON line per request on the `bharatlca.access` logger: `ts` (UTC), `level`, `logger`, `msg`, `request_id`,
`method`, `path` (the route template, never the query string), `status`, `ms`, `role`, `user_id`. Other
`bharatlca.*` loggers use the same JSON form. `BHARATLCA_LOG_FORMAT=plain` keeps Python's plain format.
uvicorn's own access log is off (`--no-access-log`).
