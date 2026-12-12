-- BharatLCA-Auto database schema (PostgreSQL 16)
-- Round 1 PDF §3 "Data model": ILCD/ecoSpold concepts (flows, processes, exchanges)
-- plus state, year and technology route as dimensions. Every exchange links to a
-- provenance record and a pedigree score from 1 (best) to 5 (worst).
--
-- The baseline, run only when a database is reset (db/connect.py reset_schema), before db/migrations/. Every
-- later change is a migration there, never an edit here that an existing database would not get. The `--` notes
-- below are for developers; the help people read in the database explorer is the COMMENT ON of each table and
-- column in db/migrations/004_upgrade.sql, along with the indexes and rules added since.

BEGIN;

-- ---------------------------------------------------------------- sources
CREATE TABLE source (
    id              TEXT PRIMARY KEY,              -- e.g. 'cea-co2-baseline-v20'
    title           TEXT NOT NULL,
    publisher       TEXT NOT NULL,
    url             TEXT,
    year            INTEGER,
    tier            SMALLINT NOT NULL CHECK (tier IN (1, 2, 3)),  -- 1 official Indian, 2 Indian disclosure/literature, 3 international proxy
    licence         TEXT NOT NULL,                 -- must be in allowed list (CI check, PDF §5 "Licensing")
    sha256          TEXT,                          -- of the downloaded file in data/raw
    retrieved_at    TIMESTAMPTZ,
    notes           TEXT
);

-- ---------------------------------------------------------------- flows
CREATE TABLE flow (
    id              TEXT PRIMARY KEY,              -- slug, e.g. 'steel-hot-rolled-coil'
    name            TEXT NOT NULL,
    kind            TEXT NOT NULL CHECK (kind IN ('technosphere', 'elementary')),
    unit            TEXT NOT NULL,                 -- SI reference unit after normalisation (kg, kWh, MJ, tkm, km, item, kg*a ...)
    category        TEXT,                          -- e.g. 'air/unspecified' for elementary flows
    ef31_uuid       TEXT,                          -- EF 3.1 elementary flow UUID (elementary flows only)
    CHECK (kind = 'technosphere' OR ef31_uuid IS NOT NULL OR category IS NOT NULL)
);

-- ---------------------------------------------------------------- provenance
CREATE TABLE provenance (
    id              BIGSERIAL PRIMARY KEY,
    source_id       TEXT NOT NULL REFERENCES source(id),
    doc_sha256      TEXT,
    page            TEXT,                          -- text so ranges like '112-113' are allowed
    table_ref       TEXT,
    quoted_span     TEXT,                          -- verbatim text the value came from
    extractor       TEXT NOT NULL CHECK (extractor IN ('template', 'etl', 'llm', 'rule_parser', 'manual')),
    extractor_version TEXT,                        -- code version or LLM model version
    approver        TEXT,                          -- human sign-off (required before release)
    approved_at     TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------- processes
CREATE TABLE process (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    reference_flow  TEXT NOT NULL REFERENCES flow(id),
    reference_amount DOUBLE PRECISION NOT NULL DEFAULT 1.0,
    state_code      TEXT NOT NULL DEFAULT 'IN',    -- ISO 3166-2:IN code, or 'IN' for national, 'GLO'/'RoW' for proxies
    year            INTEGER NOT NULL,              -- reference year
    tech_route      TEXT,                          -- e.g. 'BF-BOF', 'coal-DRI-IF', 'scrap-EAF'
    is_synthetic    BOOLEAN NOT NULL DEFAULT FALSE,  -- PDF §5: synthetic data is tagged and badged
    gapfill_level   SMALLINT NOT NULL DEFAULT 1 CHECK (gapfill_level BETWEEN 1 AND 5),
        -- 1 Indian value at matching state and year
        -- 2 Indian value adjusted in time or place
        -- 3 Indian disclosure via N3 curation
        -- 4 international proxy re-run with Indian energy
        -- 5 flagged ML estimate (never used for headline results)
    status          TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'approved', 'released', 'retired')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX process_state_year_route_idx ON process (state_code, year, tech_route);

-- ---------------------------------------------------------------- exchanges
CREATE TABLE exchange (
    id              BIGSERIAL PRIMARY KEY,
    process_id      TEXT NOT NULL REFERENCES process(id) ON DELETE CASCADE,
    flow_id         TEXT NOT NULL REFERENCES flow(id),
    direction       TEXT NOT NULL CHECK (direction IN ('input', 'output')),
    amount          DOUBLE PRECISION NOT NULL,     -- in flow.unit, per process.reference_amount
    provider_process_id TEXT REFERENCES process(id),  -- technosphere inputs: which process supplies it
    provenance_id   BIGINT NOT NULL REFERENCES provenance(id),
    -- pedigree matrix (Weidema & Wesnaes 1996), 1 best ... 5 worst
    dqi_reliability     SMALLINT NOT NULL CHECK (dqi_reliability BETWEEN 1 AND 5),
    dqi_completeness    SMALLINT NOT NULL CHECK (dqi_completeness BETWEEN 1 AND 5),
    dqi_temporal        SMALLINT NOT NULL CHECK (dqi_temporal BETWEEN 1 AND 5),
    dqi_geographic      SMALLINT NOT NULL CHECK (dqi_geographic BETWEEN 1 AND 5),
    dqi_technological   SMALLINT NOT NULL CHECK (dqi_technological BETWEEN 1 AND 5),
    basic_uncertainty   DOUBLE PRECISION NOT NULL DEFAULT 1.05,  -- U_b (GSD^2 style factor)
    gsd             DOUBLE PRECISION NOT NULL,     -- geometric SD of the lognormal, derived in integration/pedigree.py
    parameter       TEXT                           -- optional: name of the scenario parameter this amount is driven by
);
CREATE INDEX exchange_process_id_idx ON exchange (process_id);

-- Conflicting sources kept side by side (PDF §5); the selected one feeds `exchange.amount`,
-- the spread feeds uncertainty.
CREATE TABLE exchange_candidate (
    id              BIGSERIAL PRIMARY KEY,
    exchange_id     BIGINT NOT NULL REFERENCES exchange(id) ON DELETE CASCADE,
    provenance_id   BIGINT NOT NULL REFERENCES provenance(id),
    amount          DOUBLE PRECISION NOT NULL,
    dqi_mean        DOUBLE PRECISION NOT NULL,
    selected        BOOLEAN NOT NULL DEFAULT FALSE
);

-- ---------------------------------------------------------------- vehicles & BOMs
CREATE TABLE vehicle (
    id              TEXT PRIMARY KEY,              -- e.g. 'compact-bev'
    name            TEXT NOT NULL,
    segment         TEXT NOT NULL,                 -- 'compact-car', 'L5-e3W', ...
    powertrain      TEXT NOT NULL CHECK (powertrain IN ('petrol-E20', 'diesel', 'CNG', 'strong-hybrid', 'BEV')),
    kerb_mass_kg    DOUBLE PRECISION NOT NULL,
    lab_energy      DOUBLE PRECISION NOT NULL,     -- BEV: kWh/km at wall socket (AIS-039); ICE: MJ/km or L/km per unit below
    lab_energy_unit TEXT NOT NULL,
    lab_cycle       TEXT NOT NULL DEFAULT 'MIDC',
    battery_kwh     DOUBLE PRECISION,
    is_synthetic    BOOLEAN NOT NULL DEFAULT FALSE,
    provenance_id   BIGINT REFERENCES provenance(id)
);

CREATE TABLE bom (
    id              TEXT PRIMARY KEY,
    vehicle_id      TEXT NOT NULL REFERENCES vehicle(id) ON DELETE CASCADE,
    version         TEXT NOT NULL DEFAULT '1'
);

CREATE TABLE bom_item (
    id              BIGSERIAL PRIMARY KEY,
    bom_id          TEXT NOT NULL REFERENCES bom(id) ON DELETE CASCADE,
    component       TEXT NOT NULL CHECK (component IN (
                        'body', 'chassis', 'ice-powertrain', 'e-drive', 'battery-pack',
                        'tyres', 'electronics', 'wiring', 'interior', 'glazing', 'fluids', 'other')),
    material_flow_id TEXT NOT NULL REFERENCES flow(id),
    mass_kg         DOUBLE PRECISION NOT NULL CHECK (mass_kg >= 0),
    origin          TEXT NOT NULL DEFAULT 'domestic' CHECK (origin IN ('domestic', 'imported', 'unknown')),  -- N6
    battery_id      TEXT,                          -- compatible with draft Battery Pack Aadhaar
    provenance_id   BIGINT NOT NULL REFERENCES provenance(id)
);

-- ---------------------------------------------------------------- impact assessment
CREATE TABLE impact_category (
    id              TEXT PRIMARY KEY,              -- e.g. 'gwp100-fossil'
    method          TEXT NOT NULL,                 -- 'IPCC AR6 GWP100', 'EF 3.1'
    name            TEXT NOT NULL,
    unit            TEXT NOT NULL
);

CREATE TABLE cf (
    impact_category_id TEXT NOT NULL REFERENCES impact_category(id),
    flow_id         TEXT NOT NULL REFERENCES flow(id),
    value           DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (impact_category_id, flow_id)
);

-- ---------------------------------------------------------------- scenarios
CREATE TABLE grid_scenario (
    id              TEXT PRIMARY KEY CHECK (id IN ('slow', 'planned', 'accelerated')),
    description     TEXT NOT NULL,
    source_id       TEXT REFERENCES source(id)
);
-- Annual state grid factors and ToD profiles live in Parquet/DuckDB
-- (data/processed/grid_state_year.parquet, tod_profile.parquet), PDF §6.2.

-- ---------------------------------------------------------------- governance
CREATE TABLE release (
    version         TEXT PRIMARY KEY,              -- semver, e.g. 'v1.0.0'
    git_sha         TEXT NOT NULL,
    data_hash       TEXT NOT NULL,                 -- DVC hash of data/processed
    doi             TEXT,
    notes           TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE submission (                         -- the 5-step "add a dataset" flow (PDF §5)
    id              BIGSERIAL PRIMARY KEY,
    submitter       TEXT NOT NULL,
    template_kind   TEXT NOT NULL CHECK (template_kind IN ('process', 'bom', 'grid')),
    payload         JSONB NOT NULL,
    check_results   JSONB,
    status          TEXT NOT NULL DEFAULT 'submitted'
                    CHECK (status IN ('submitted', 'checks_failed', 'checks_passed', 'approved', 'rejected', 'released')),
    reviewer        TEXT,
    release_version TEXT REFERENCES release(version),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE review_item (                        -- N3 curation queue (PDF Fig. 2)
    id              BIGSERIAL PRIMARY KEY,
    source_id       TEXT NOT NULL REFERENCES source(id),
    doc_sha256      TEXT NOT NULL,
    page            TEXT,
    table_ref       TEXT,
    extracted       JSONB NOT NULL,                -- structured value(s) + cited span
    model_version   TEXT,
    check_results   JSONB NOT NULL,                -- units, range, verbatim span, triangulation
    status          TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'approved', 'rejected', 're_extract')),
    reviewer        TEXT,
    decided_at      TIMESTAMPTZ,
    pedigree        JSONB,                         -- DQI set by the reviewer on approval
    note            TEXT,
    run_id          TEXT,                          -- curation/runs/<run_id>.json
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE audit_log (
    id              BIGSERIAL PRIMARY KEY,
    actor           TEXT NOT NULL,
    action          TEXT NOT NULL,
    object_type     TEXT NOT NULL,
    object_id       TEXT NOT NULL,
    before          JSONB,
    after           JSONB,
    at              TIMESTAMPTZ NOT NULL DEFAULT now()
);

COMMIT;
