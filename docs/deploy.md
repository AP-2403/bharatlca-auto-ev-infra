# Putting BharatLCA-Auto on the web

This page takes the app from your laptop to a public address: the web app and the API on **Vercel**, the
database on **Neon** (hosted PostgreSQL). Everything that can be prepared without your accounts is already in the
repository and was checked locally (see [What was checked](#what-was-checked-locally)). The steps that need your
own accounts are in [Step by step](#step-by-step); they take about half an hour.

**The team's deployment is live at <https://bharatlca-auto-ev-infra.vercel.app>** (since 14 Dec 2026): Vercel
project `bharatlca-auto-ev-infra` with the services `web` and `api`, and a Neon project `bharatlca` on PostgreSQL 16
in Singapore. Every push to `main` redeploys it. Google sign-in is on, and a Google sign-in whose email is on
`BHARATLCA_ADMIN_EMAILS` becomes an admin (checked on the live site with a listed account). The steps below are how
it was set up, and how to make another deployment of your own.

## The shape, and why

```
visitor ──https──> your-site.vercel.app ─┬─ /api/...  ──> service "api": the API's Docker image (deploy/api/Dockerfile)
                                         │                       │
                                         │                       └──> Neon PostgreSQL, Singapore (pooled endpoint)
                                         └─ everything else ──> service "web": the built web app (static files)
```

One Vercel project with two **services** ([vercel.json](../vercel.json)): `web`, the React app built with
`VITE_API_BASE=/api`, and `api`, the same Python API the project tests every day, run from a Docker image on
Vercel's Container Runtime. Both answer on the same address, so the sign-in cookie is first-party (no CORS, no
third-party cookie), and links such as `/db`, `/db/query`, `/login`, `/docs` and `/tools` open the app directly.
Every page works, including the calculator, the comparisons, the map, the battery page and the data-gap ranking.

Why not the alternatives (measured on 11 Dec 2026, Intel x86_64, Python 3.12):

| Option | What it would take | Verdict |
| --- | --- | --- |
| (a) The API as a plain Vercel Python function | The runtime dependencies install to **779 MB** (`site-packages` of the API image; 770 MB with `pip install --target`), plus the Intel MKL libraries that `pypardiso` brings on x86_64. Vercel's Python function limit is **500 MB** uncompressed; "large functions" up to 5 GB exist but are in beta. And `import api.main` alone already loads numpy, scipy, pandas, pyarrow, duckdb and pint (2.1 s), so a slimmer bundle would first need the API's imports reorganised. | Does not fit without beta features and code changes. |
| (b) A slim function plus precomputed engine results | The explorer, sign-in and provenance pages could run slim; the calculator, comparisons and Sobol data-gap ranking would only show the scenarios computed in advance. | Loses pages: rejected. |
| (c) Vercel for the web app only, the API image on another container host (Render, Fly.io, Railway, Google Cloud Run), `/api/*` rewritten to it | Works with the same image. A ready file is [deploy/vercel.web-only.json](../deploy/vercel.web-only.json): copy it to `web/vercel.json`, replace `API_HOST`, and in the Vercel project set **Settings → Build and Deployment → Root Directory** to `web` (keep **Include files outside the root directory** on: the docs pages bundle `../README.md` and `../docs/*.md`). Vercel reads `vercel.json` from the Root Directory only, so without that change the root `vercel.json` with its services stays in charge. | Good fallback. A second account and bill; those hosts' free tiers were not checked for this page. |
| **(d) Chosen: Vercel services, web + API container** | The existing image, unchanged code, one project, one address. | Every page works. The Container Runtime and services are in **beta** on all plans (see below). |

Limits that matter, from Vercel's and Neon's public documentation (read 11 Dec 2026):

- Vercel Container Runtime: "available in Beta on all plans"; same limits and pricing as Vercel Functions; the
  server must listen on `$PORT` (default 80); idle copies are stopped after 5 minutes (30 s on previews) with a
  30 s `SIGTERM` grace; files written by a copy do not persist.
  [container runtime](https://vercel.com/docs/functions/runtimes/container),
  [migrate a Docker app](https://vercel.com/docs/functions/runtimes/container/migrate)
- Vercel services: "available in Beta on all plans"; a service receives the original path (`/api/vehicles` reaches
  the API as `/api/vehicles`, which is why the API is mounted at `/api`).
  [services](https://vercel.com/docs/services), [routing](https://vercel.com/docs/services/routing),
  [config reference](https://vercel.com/docs/services/config-reference)
- Vercel Functions (and so the API container): Hobby 2 GB memory / 1 vCPU, 300 s maximum per request,
  request bodies up to 4.5 MB, responses up to 4.5 MB unless streamed.
  [function limits](https://vercel.com/docs/functions/limitations)
- Vercel Hobby (free) includes per month: 4 CPU-hours of Active CPU, 360 GB-hours of provisioned memory,
  1,000,000 function invocations, 100 GB fast data transfer; 100 deployments a day.
  [Hobby plan](https://vercel.com/docs/plans/hobby)
- Container images: up to 15 GB in total, 2 GB per compressed layer, 2,000,000 files.
  [registry limits](https://vercel.com/docs/container-registry/limits-and-pricing)
  The API image measures 662 MB compressed (2.68 GB unpacked).
- Vercel overwrites `X-Forwarded-For` with the visitor's address and sets `X-Forwarded-Proto`.
  [request headers](https://vercel.com/docs/headers/request-headers)
- Neon Free: 100 projects, 1 GB storage per project, 100 compute-hours per project per month, scale to zero after
  5 minutes idle (cannot be switched off), 5 GB egress per project.
  [Neon plans](https://neon.com/docs/introduction/plans)
- Neon regions in Asia: AWS Singapore (`aws-ap-southeast-1`) and Sydney; no Mumbai region is listed. Choose
  Singapore; Vercel's `sin1` is in the same city, set in `vercel.json`.
  [Neon regions](https://neon.com/docs/introduction/regions)
- Neon's pooled endpoint (host with `-pooler`) runs PgBouncer in transaction mode: protocol-level prepared statements
  work, session `SET` and SQL `PREPARE` do not; schema changes and loading use the direct endpoint.
  [connection pooling](https://neon.com/docs/connect/connection-pooling)

What a visitor will notice: the first request after the API has been idle starts a copy (the image started in
2.7 s locally). A fresh copy serves the calculator from the committed snapshots (`BHARATLCA_SNAPSHOT_MODE=serve`,
A-DEP-09), so it no longer reads the raw PDF reports on its first calculation: measured locally in December 2026 on
a freshly started API, the first assessment took 1.2 s and the next 0.06 s, a first comparison 0.5 s, and the
data-gap ranking 0.02 s (it is precomputed). Before this change the first calculation took about 50 s and 1.5 GB of
memory. At most two calculations run at once (A-DEP-10); others wait up to 20 s and are then asked to try again.
Neon itself wakes from scale-to-zero in a moment as well.

## Step by step

You need: the repository pushed to GitHub (or GitLab/Bitbucket), and this repository's Docker setup running
(`docker compose up -d`) to run the two commands below. Keep passwords out of your shell history: the commands
read them with `read -s`.

### 1. Create the Neon database

1. Sign in at [console.neon.tech](https://console.neon.tech) and click **New project**.
2. Name: `bharatlca`. Postgres version: **16** (the version the project is tested on).
   Region: **AWS Asia Pacific (Singapore)**. Click **Create**.
3. On the project dashboard click **Connect**. Keep the branch `main`, the database `neondb` and the role
   `neondb_owner`. Switch **Connection pooling off** and copy the connection string. This is the *direct*
   owner string (host without `-pooler`); you need it in steps 2 and 3 only.

### 2. Load the data

Make up a long random password for the read-only login (the SQL console and the explorer use it), for example
with `python3 -c "import secrets; print(secrets.token_urlsafe(24))"`, and keep it in your password manager. Neon
refuses passwords with less than about 60 bits of randomness; that command gives 192. Neon also takes passwords in
plain text only: the loader first offers a hashed form and, when Neon refuses it, sends the password itself over the
encrypted connection for Neon to hash. It is never printed.

```bash
read -s DATABASE_URL            # paste the direct owner string from step 1.3, press Enter
read -s BHARATLCA_READER_PASSWORD   # paste the read-only password, press Enter
export DATABASE_URL BHARATLCA_READER_PASSWORD
docker compose exec -T -e DATABASE_URL -e BHARATLCA_READER_PASSWORD api python -m scripts.neon_load
```

[scripts/neon_load.py](../scripts/neon_load.py) reuses the local setup: `db/schema.sql`, every migration
(`001_explorer`: the read-only login `bharatlca_reader` with your password, its grants and limits; `002_auth`: the
accounts schema; `003_settings`: site settings, API tokens, saved queries and the activity log; `004_upgrade`: help
text, indexes and data rules; `005_reader_functions`: closes the server functions through which one explorer
visitor could see or stop another's queries), then the same seed as the offline image (`python -m db.seed.seed --reset --cs-a`: the CS-A
processes and vehicle bills of materials, reference data, sources and the recorded sign-offs). It then signs in as
the reader to check it sees the data and not the accounts or the vault (and warns if the managed database refused
to close any of those functions; `GET /admin/database` lists them too), and prints the two connection strings to
set on Vercel with the passwords left out. It refuses the pooled host, a short password, and a database that already
holds vehicles or confidential supplier entries. `--reset` loads it again from scratch: it deletes schema `public`
(the data, contributions, reviews and the audit log) and schema `vault` (the confidential supplier entries); only
the accounts in schema `auth` are kept.

### 3. Create the first admin

Sign-up on the website only makes read-only accounts. With the same direct `DATABASE_URL` and
`BHARATLCA_READER_PASSWORD` still exported (the command checks the database setup first, and that includes the
read-only login's password):

```bash
docker compose exec -T -e DATABASE_URL -e BHARATLCA_READER_PASSWORD api python -m api.auth create-admin --email you@example.org --name "Your name"
```

Type the admin password and press Enter (it is read from the keyboard, not the command line). Then
`unset DATABASE_URL BHARATLCA_READER_PASSWORD`.

`create-admin` and `set-role` first bring the database up to date (the same step as `python -m db.migrate`), so
run them later too with the direct owner string, never the pooled one the API uses. There is no separate setting
for the direct address: `DATABASE_URL` is what they use, and on a pooled host they print a note on standard error.

### 4. Create the Vercel project

1. Sign in at [vercel.com](https://vercel.com), **Add New… → Project**, and import the repository.
2. **Root Directory**: leave it at the repository root. Vercel reads [vercel.json](../vercel.json), which defines the
   two services and their build settings (web: `npm ci`, `VITE_API_BASE=/api npm run build`, output `dist`;
   api: `deploy/api/Dockerfile`). Do not override the build or output settings in the dashboard.
3. Before the first deploy, open **Environment Variables** and add these for **Production** (and **Preview** if you
   want preview deployments to work):

   | Name | Value |
   | --- | --- |
   | `DATABASE_URL` | the owner string from step 2's output: the **pooled** host (with `-pooler`), owner password |
   | `DATABASE_READER_URL` | the reader string from step 2's output: pooled host, user `bharatlca_reader`, the read-only password |
   | `PORT` | `8080` (the port the API image listens on) |
   | `BHARATLCA_PROXY_HOPS` | `1` (trust Vercel's `X-Forwarded-For`, so limits count visitors, not Vercel) |
   | `BHARATLCA_ALLOWED_ORIGINS` | `https://<your-project>.vercel.app` (and your own domain later, comma separated) |
   | `BHARATLCA_VAULT_SALT` | a long random string (the supplier vault hashes contributor names with it) |
   | `GOOGLE_CLIENT_ID` | optional, see step 5 |
   | `BHARATLCA_ADMIN_EMAILS` | optional: the team's Google email addresses, comma separated. A Google sign-in with one of them is an admin (A-AUTH-05); needs `GOOGLE_CLIENT_ID` |
   | `GEMINI_API_KEY` | optional: the key of the AI model. With it the Review queue's question box answers (A-N3-14); without it the written explanations and the assisted review still work |

   Optional: `BHARATLCA_RATE_QUERY`, `BHARATLCA_RATE_DB`, `BHARATLCA_RATE_ENGINE` (format `N/S`, e.g. `30/60`),
   `BHARATLCA_RATE_LIMIT=off`, `GIT_SHA` (recorded on releases; otherwise "unknown").
4. Click **Deploy**. The first build installs the Python dependencies into the image and takes several minutes.
5. If the deploy page reports that `regions` is not allowed, remove the `"regions"` line from `vercel.json` and pick
   **Singapore (sin1)** under **Settings → Functions → Function Region** instead.

### 5. Google sign-in (optional)

In [Google Cloud Console](https://console.cloud.google.com/apis/credentials) open your OAuth client of type
**Web application**, add `https://<your-project>.vercel.app` (and your own domain) under **Authorised JavaScript
origins**, save, and set its client id as `GOOGLE_CLIENT_ID` on Vercel. Redeploy. Without it the Google button says
it is not set up, and email sign-in still works.

To make your team admins by their Google accounts, also set `BHARATLCA_ADMIN_EMAILS` on Vercel to their email
addresses, comma separated, and redeploy. Each of them is an admin from their next Google sign-in. Anyone else who
signs in, with Google or with the sign-up form (name, email, password), can only read until an admin changes their
role under **Settings > Accounts**. The sign-up form never makes an admin, because it does not prove who owns an
email; Google does.

### 6. Check the live site

Open `https://<your-project>.vercel.app` and go through this list:

- [ ] The home page shows its numbers; `/db`, `/login`, `/docs` and `/tools` open directly (also after a reload).
- [ ] `https://<your-project>.vercel.app/api/health` answers `{"status":"ok"}`; `/api/docs` shows the API.
- [ ] **Continue as a guest**, then the database explorer lists the tables and opens rows.
- [ ] The SQL console runs `SELECT count(*) FROM process` and refuses `DELETE FROM process`.
- [ ] Sign in as the admin from step 3; the account menu at the top shows you as admin. In the browser's developer tools the
      `bharatlca_session` cookie is `HttpOnly`, `Secure`, `SameSite=Lax`.
- [ ] The calculator and a comparison give results (the first one after a pause takes a few seconds).
- [ ] Tools → Data quality shows the top data gaps at once (they are precomputed).
- [ ] Sign out; writing pages ask you to sign in.

## Settings reference

| Variable | Where | Meaning |
| --- | --- | --- |
| `DATABASE_URL` | API | Owner login. Through the pooled endpoint on the host; the direct one for loading and `create-admin`. |
| `DATABASE_READER_URL` | API | Read-only login for the explorer and SQL console. Required on a hosted database. |
| `BHARATLCA_DB_POOLER` | API | `on`/`off`; unset = detect from the host name (`-pooler`, `.pooler.`). Through a pooler psycopg's automatic prepared statements are switched off (A-DEP-04). |
| `BHARATLCA_PROXY_HOPS` | API | How many proxies in front add to `X-Forwarded-For`. `1` on Vercel; `0` (default) trusts no forwarding header (A-DEP-03). |
| `BHARATLCA_COOKIE_SECURE` | API | `on`/`off` overrides; by default the cookie is Secure when the visitor came over https, also behind a proxy that ends TLS (A-AUTH-06). |
| `BHARATLCA_ALLOWED_ORIGINS` | API | Web addresses allowed to call the API with the cookie from another origin (comma separated). Same-address requests do not need it. |
| `BHARATLCA_RATE_LIMIT` | API | `off` switches the per-visitor limits off; default on (off under the test suite). |
| `BHARATLCA_RATE_QUERY` / `_DB` / `_ENGINE` | API | `N/S`: SQL console 30/60, other explorer requests 300/60, calculations 120/60 by default (A-DEP-01). These are only the starting values: a limit an admin saves under Settings > Limits overrides its variable. |
| `BHARATLCA_RATE_AUTH` | API | `N/S`: new accounts, guest and Google sign-ins per address, default 20/60 (A-DEP-01). |
| `BHARATLCA_CALC_SLOTS` / `_CALC_PER_CLIENT` / `_CALC_WAIT` | API | Calculations at once per copy (default 2), of which one address may hold (default 1), and how long one waits in line (default 20 s) (A-DEP-10). |
| `BHARATLCA_DB_AT_ONCE` / `_DB_WAIT` | API | Explorer requests of one address at once (default 3) and how long a further one waits (default 10 s) (A-DEP-12). |
| `BHARATLCA_API_PREFIX` | API | Where the API answers in the hosted image, default `/api` (A-DEP-06). |
| `BHARATLCA_CONTRIB_DIR`, `BHARATLCA_SIGNOFFS_FILE` | API image | Set in `deploy/api/Dockerfile` to `/tmp/contrib` and `/tmp/signoffs.csv`: the only files the API writes (A-DEP-07). Leave them. |
| `BHARATLCA_VAULT_SALT` | API | Salt for contributor names in the supplier vault. |
| `GOOGLE_CLIENT_ID` | API | Turns Google sign-in on. |
| `BHARATLCA_ADMIN_EMAILS` | API | The team list: comma-separated emails whose Google sign-in is an admin (A-AUTH-05). Everyone else starts read-only and an admin gives more access under Settings > Accounts. |
| `GIT_SHA` | API | Recorded on releases. |
| `PORT` | API | Listening port of the image (8080). |
| `VITE_API_BASE` | web build | Set to `/api` by `vercel.json`. |

## Limits of this setup

- **Request limits are per running copy.** The limiter keeps its counts in memory. Vercel runs several copies
  under load and stops idle ones, so a determined visitor can get more than the limit across copies; it stops one
  visitor tying up one copy, nothing more (A-DEP-02). For a hard limit, add a Vercel WAF rate-limit rule.
- **Released contributions and calculations.** Publishing a release writes the released templates to a folder in the
  running copy (`/tmp/contrib`), which the calculation engine reads. The release and its data stay in the database
  and the explorer, but only the copy that published it includes them in calculations, until it stops (A-DEP-07).
  Making them permanent on the hosted site needs the engine to read released templates from the database.
- **Sign-offs.** Approving a source on the Provenance page records the approver in the database (and in the audit
  log), which is what the site shows. The copy of the sign-off in a file, which a local rebuild re-applies, goes to
  `/tmp/signoffs.csv` in the running copy and is lost when it stops; so after `neon_load --reset` the hosted
  sign-offs are not brought back (only those in the repository's `data/signoffs.csv` are) (A-DEP-07).
- **Uploads**: Vercel accepts request bodies up to 4.5 MB, below the app's own 5 MB limit for template files, so a
  4.5–5 MB template is refused by Vercel with a 413.
- **Beta features**: services and the Container Runtime are beta on Vercel. If either misbehaves, use option (c)
  above with the same image, and remember its Root Directory change (`web`): otherwise the root `vercel.json` with
  the services is still used.
- **Neon Free** sleeps after 5 minutes without queries and allows 100 compute-hours a month per project; the first
  query after a sleep is slower.

## What was checked locally

On 11 Dec 2026, without any request to Vercel or Neon:

- `docker build -f deploy/api/Dockerfile -t bharatlca-auto:hosted .` built; the image is 662 MB compressed.
- The loader filled a throwaway local database (`bharatlca_deploycheck`): 49 processes, 130 exchanges, 4 vehicles,
  219 BOM lines, 353 signed-off values; the reader saw 4 vehicles, not the auth or vault schemas, read-only by
  default. A second run without `--reset` refused to wipe it. The database was dropped afterwards.
- The image ran against that database **through PgBouncer 1.26 in transaction mode** (a host named like Neon's
  `ep-…-pooler`), behind a small stand-in for Vercel's routing that served the web build (made with
  `VITE_API_BASE=/api`), fell back to `index.html`, and passed `/api/*` with `X-Forwarded-For` and
  `X-Forwarded-Proto: https`. Checked: the deep links above return the app; `/api/health`, `/api/vehicles`,
  `/api/db/tables`; guest and admin sign-in set a `Secure` cookie (and no `Secure` flag over plain http without the
  proxy); the SQL console answered through the pooler, refused a write, stopped `pg_sleep(8)` at 5 s, and gave the
  6th query in a minute a 429 with `Retry-After` while another visitor's address was still served; comparisons,
  the map, the battery page and the data-gap ranking answered.
- Tests: `tests/test_ratelimit.py`, `tests/test_deploy.py`, `tests/test_auth.py`, `tests/test_dbexplorer.py`,
  `tests/test_offline.py`.
