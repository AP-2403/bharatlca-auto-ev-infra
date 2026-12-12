-- Sign-in: accounts and sessions (api/auth.py). Idempotent, like every file in this folder.
-- They live in their own schema, auth, which the read-only login (bharatlca_reader) cannot see: the table browser,
-- search and query console read schema public only, so password hashes and session tokens never reach them.
CREATE SCHEMA IF NOT EXISTS auth;
REVOKE ALL ON SCHEMA auth FROM PUBLIC;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'bharatlca_reader') THEN
        REVOKE ALL ON SCHEMA auth FROM bharatlca_reader;
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS auth.app_user (
    id            bigserial PRIMARY KEY,
    email         text NOT NULL,
    name          text NOT NULL,
    password_hash text,                       -- null for an account that only signs in with Google
    google_sub    text UNIQUE,                -- Google's stable id for the account
    role          text NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
    created_at    timestamptz NOT NULL DEFAULT now(),
    last_login_at timestamptz
);
CREATE UNIQUE INDEX IF NOT EXISTS app_user_email_key ON auth.app_user (lower(email));

CREATE TABLE IF NOT EXISTS auth.app_session (
    token_hash  bytea PRIMARY KEY,            -- sha256 of the cookie value; the value itself is never stored
    user_id     bigint REFERENCES auth.app_user (id) ON DELETE CASCADE,   -- null for a guest
    role        text NOT NULL CHECK (role IN ('guest', 'user', 'admin')),
    created_at  timestamptz NOT NULL DEFAULT now(),
    expires_at  timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS app_session_expires_at_idx ON auth.app_session (expires_at);   -- 'app_session_expires' before 004

REVOKE ALL ON ALL TABLES IN SCHEMA auth FROM PUBLIC;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA auth FROM PUBLIC;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'bharatlca_reader') THEN
        REVOKE ALL ON ALL TABLES IN SCHEMA auth FROM bharatlca_reader;
        REVOKE ALL ON ALL SEQUENCES IN SCHEMA auth FROM bharatlca_reader;
    END IF;
END $$;
