-- Roles, site settings, API tokens, saved queries and the sign-in event log (api/auth.py, api/settings.py).
-- Idempotent, like every file in this folder. Everything stays in schema auth, which the read-only login
-- (bharatlca_reader) cannot see: the table browser, search and SQL console never reach any of it.

-- Four roles (A-AUTH-08): an account is user, editor or admin; a session also knows guest (no account).
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'auth.app_user'::regclass
                   AND conname = 'app_user_role_check' AND pg_get_constraintdef(oid) LIKE '%editor%') THEN
        ALTER TABLE auth.app_user DROP CONSTRAINT IF EXISTS app_user_role_check;
        ALTER TABLE auth.app_user ADD CONSTRAINT app_user_role_check CHECK (role IN ('user', 'editor', 'admin'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'auth.app_session'::regclass
                   AND conname = 'app_session_role_check' AND pg_get_constraintdef(oid) LIKE '%editor%') THEN
        ALTER TABLE auth.app_session DROP CONSTRAINT IF EXISTS app_session_role_check;
        ALTER TABLE auth.app_session ADD CONSTRAINT app_session_role_check
            CHECK (role IN ('guest', 'user', 'editor', 'admin'));
    END IF;
END $$;

ALTER TABLE auth.app_user ADD COLUMN IF NOT EXISTS disabled boolean NOT NULL DEFAULT false;
ALTER TABLE auth.app_user ADD COLUMN IF NOT EXISTS prefs jsonb NOT NULL DEFAULT '{}';
ALTER TABLE auth.app_user ADD COLUMN IF NOT EXISTS password_changed_at timestamptz;

ALTER TABLE auth.app_session ADD COLUMN IF NOT EXISTS last_seen_at timestamptz;   -- updated at most once a minute
ALTER TABLE auth.app_session ADD COLUMN IF NOT EXISTS user_agent text;
ALTER TABLE auth.app_session ADD COLUMN IF NOT EXISTS ip text;                     -- client address, as text
CREATE INDEX IF NOT EXISTS app_session_user_id_idx ON auth.app_session (user_id);   -- 'app_session_user' before 004

-- Site settings (A-AUTH-09): one row per key that differs from its default; api/settings.py checks every value.
CREATE TABLE IF NOT EXISTS auth.setting (
    key        text PRIMARY KEY,
    value      jsonb NOT NULL,
    updated_by bigint REFERENCES auth.app_user (id) ON DELETE SET NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
);

-- API tokens (A-AUTH-10): only the sha256 of the token is kept; the token itself is shown once.
CREATE TABLE IF NOT EXISTS auth.api_token (
    id           bigserial PRIMARY KEY,
    user_id      bigint NOT NULL REFERENCES auth.app_user (id) ON DELETE CASCADE,
    name         text NOT NULL,
    token_hash   bytea UNIQUE NOT NULL,
    prefix       text NOT NULL,                 -- the first 8 characters, shown in lists
    created_at   timestamptz NOT NULL DEFAULT now(),
    expires_at   timestamptz NOT NULL,
    last_used_at timestamptz,
    revoked_at   timestamptz
);
CREATE INDEX IF NOT EXISTS api_token_user_id_idx ON auth.api_token (user_id);       -- 'api_token_user' before 004

-- Saved queries of the SQL console, per account.
CREATE TABLE IF NOT EXISTS auth.saved_query (
    id         bigserial PRIMARY KEY,
    user_id    bigint NOT NULL REFERENCES auth.app_user (id) ON DELETE CASCADE,
    name       text NOT NULL,
    sql        text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (user_id, name)
);

-- Sign-in and administration events (A-AUTH-11): admins only. Never a password, a token or a full failed email.
CREATE TABLE IF NOT EXISTS auth.event (
    id          bigserial PRIMARY KEY,
    at          timestamptz NOT NULL DEFAULT now(),
    actor_id    bigint,                         -- no foreign key: the record outlives a deleted account
    actor_label text,
    action      text NOT NULL,
    target      text,
    detail      jsonb,
    ip          text
);
CREATE INDEX IF NOT EXISTS event_at_id_idx ON auth.event (at DESC, id DESC);      -- newest first, the admin list
CREATE INDEX IF NOT EXISTS event_action_idx ON auth.event (action);

REVOKE ALL ON ALL TABLES IN SCHEMA auth FROM PUBLIC;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA auth FROM PUBLIC;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'bharatlca_reader') THEN
        REVOKE ALL ON SCHEMA auth FROM bharatlca_reader;
        REVOKE ALL ON ALL TABLES IN SCHEMA auth FROM bharatlca_reader;
        REVOKE ALL ON ALL SEQUENCES IN SCHEMA auth FROM bharatlca_reader;
    END IF;
END $$;
