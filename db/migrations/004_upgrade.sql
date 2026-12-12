-- Upgrade of the data store: plain-language help on every table and column, indexes for links and history, rules
-- the data already keeps, change times on submissions, review items hidden until approved, retention of the sign-in
-- log, and the vault table. Idempotent and safe behind a pooler: every step is guarded, every new rule is added
-- NOT VALID and then validated (a short lock), and all tables are small, so plain CREATE INDEX is fine here.
-- Run on the direct endpoint by db/migrate.py, which records it in public.schema_migrations and runs ANALYZE after.
--
-- Conventions (binding from here on): indexes <table>_<cols>_idx, unique ones <table>_<cols>_key, trigram ones
-- <table>_<col>_trgm, checks <table>_<col>_check. Creation time created_at, change time updated_at, decision time
-- decided_at. Two older columns are called `at` (audit_log.at, auth.event.at): the API reads them by that name, so
-- they stay (an accepted exception, noted in their comments).
-- The COMMENT ON texts are what people read in the database explorer; developer notes stay as `--` comments.

SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';
SET LOCAL search_path = public, extensions;

-- ---------------------------------------------------------------- 1. indexes for links (foreign keys)
CREATE INDEX IF NOT EXISTS provenance_source_id_idx          ON provenance (source_id);
CREATE INDEX IF NOT EXISTS process_reference_flow_idx        ON process (reference_flow);
CREATE INDEX IF NOT EXISTS exchange_flow_id_idx              ON exchange (flow_id);
CREATE INDEX IF NOT EXISTS exchange_provider_process_id_idx  ON exchange (provider_process_id)
    WHERE provider_process_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS exchange_provenance_id_idx        ON exchange (provenance_id);
CREATE INDEX IF NOT EXISTS exchange_candidate_exchange_id_idx   ON exchange_candidate (exchange_id);
CREATE INDEX IF NOT EXISTS exchange_candidate_provenance_id_idx ON exchange_candidate (provenance_id);
CREATE INDEX IF NOT EXISTS vehicle_provenance_id_idx         ON vehicle (provenance_id);
CREATE INDEX IF NOT EXISTS bom_vehicle_id_idx                ON bom (vehicle_id);
CREATE INDEX IF NOT EXISTS bom_item_bom_id_idx               ON bom_item (bom_id);
CREATE INDEX IF NOT EXISTS bom_item_material_flow_id_idx     ON bom_item (material_flow_id);
CREATE INDEX IF NOT EXISTS bom_item_provenance_id_idx        ON bom_item (provenance_id);
CREATE INDEX IF NOT EXISTS cf_flow_id_idx                    ON cf (flow_id);
CREATE INDEX IF NOT EXISTS grid_scenario_source_id_idx       ON grid_scenario (source_id);
CREATE INDEX IF NOT EXISTS submission_release_version_idx    ON submission (release_version);
CREATE INDEX IF NOT EXISTS review_item_source_id_idx         ON review_item (source_id);
CREATE INDEX IF NOT EXISTS setting_updated_by_idx            ON auth.setting (updated_by);

-- ---------------------------------------------------------------- 2. record history and logs
-- A record's history (api/dbexplorer.py _history, /db/activity): object_id may list several ids, comma separated,
-- and is searched as `string_to_array(object_id, ',') @> ARRAY[id]`, which this index serves.
CREATE INDEX IF NOT EXISTS audit_log_object_ids_idx ON audit_log USING gin (string_to_array(object_id, ','));
CREATE INDEX IF NOT EXISTS audit_log_at_idx         ON audit_log (at DESC, id DESC);
CREATE INDEX IF NOT EXISTS event_at_id_idx          ON auth.event (at DESC, id DESC);   -- the admin event list
DROP INDEX IF EXISTS auth.event_at;                                                   -- replaced by event_at_id_idx

-- ---------------------------------------------------------------- 3. search (A-DB-04): trigram indexes
-- 001 indexes process.name, flow.name and source.title. The search queries each indexed column on its own, so these
-- are used; the other searched columns are read in one pass.
CREATE INDEX IF NOT EXISTS process_id_trgm           ON process    USING gin (id gin_trgm_ops);
CREATE INDEX IF NOT EXISTS process_tech_route_trgm   ON process    USING gin (tech_route gin_trgm_ops);
CREATE INDEX IF NOT EXISTS flow_id_trgm              ON flow       USING gin (id gin_trgm_ops);
CREATE INDEX IF NOT EXISTS source_publisher_trgm     ON source     USING gin (publisher gin_trgm_ops);
CREATE INDEX IF NOT EXISTS provenance_quoted_span_trgm ON provenance USING gin (quoted_span gin_trgm_ops);

-- ---------------------------------------------------------------- 4. index names (instant, metadata only)
-- db/schema.sql, 002 and 003 now use the new names; a database made before keeps the old ones until this runs.
-- Where both exist (an old file was re-run), the old one is dropped.
DO $$
DECLARE
    r record;
BEGIN
    FOR r IN SELECT * FROM (VALUES
        ('public', 'process_dims', 'process_state_year_route_idx'),
        ('public', 'exchange_process', 'exchange_process_id_idx'),
        ('auth', 'app_session_expires', 'app_session_expires_at_idx'),
        ('auth', 'app_session_user', 'app_session_user_id_idx'),
        ('auth', 'api_token_user', 'api_token_user_id_idx'),
        ('auth', 'event_action', 'event_action_idx')
    ) AS t(nsp, old, new)
    LOOP
        IF to_regclass(format('%I.%I', r.nsp, r.old)) IS NULL THEN
            CONTINUE;
        ELSIF to_regclass(format('%I.%I', r.nsp, r.new)) IS NULL THEN
            EXECUTE format('ALTER INDEX %I.%I RENAME TO %I', r.nsp, r.old, r.new);
        ELSE
            EXECUTE format('DROP INDEX %I.%I', r.nsp, r.old);
        END IF;
    END LOOP;
END $$;

-- ---------------------------------------------------------------- 5. uniqueness (only where the data keeps it)
DO $$
BEGIN
    IF to_regclass('public.exchange_candidate_selected_key') IS NULL THEN
        IF EXISTS (SELECT 1 FROM exchange_candidate WHERE selected GROUP BY exchange_id HAVING count(*) > 1) THEN
            RAISE NOTICE 'exchange_candidate_selected_key not added: an exchange has two selected candidates';
        ELSE
            CREATE UNIQUE INDEX exchange_candidate_selected_key ON exchange_candidate (exchange_id) WHERE selected;
        END IF;
    END IF;
    IF to_regclass('public.bom_vehicle_id_version_key') IS NULL THEN
        IF EXISTS (SELECT 1 FROM bom GROUP BY vehicle_id, version HAVING count(*) > 1) THEN
            RAISE NOTICE 'bom_vehicle_id_version_key not added: a vehicle has two bills of materials of one version';
        ELSE
            CREATE UNIQUE INDEX bom_vehicle_id_version_key ON bom (vehicle_id, version);
        END IF;
    END IF;
END $$;

-- ---------------------------------------------------------------- 6. change and decision times of submissions
ALTER TABLE submission ADD COLUMN IF NOT EXISTS decided_at timestamptz;
ALTER TABLE submission ADD COLUMN IF NOT EXISTS updated_at timestamptz NOT NULL DEFAULT now();

-- decided_at of submissions decided before this column existed: the time of the reviewer's decision in the log
UPDATE submission s SET decided_at = a.at
FROM (SELECT object_id, max(at) AS at FROM audit_log
      WHERE object_type = 'submission' AND action IN ('4_approved', '4_rejected') GROUP BY object_id) a
WHERE s.decided_at IS NULL AND s.status IN ('approved', 'rejected', 'released') AND a.object_id = s.id::text;

-- updated_at on every change; decided_at when a reviewer's decision lands (approved or rejected, or a row that
-- arrives already decided). ingestion/contribute.py needs no change for either.
CREATE OR REPLACE FUNCTION public.submission_stamp() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        NEW.updated_at := now();
    END IF;
    IF NEW.decided_at IS NULL AND NEW.status IN ('approved', 'rejected', 'released') THEN
        NEW.decided_at := now();
    END IF;
    RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION public.submission_stamp() FROM PUBLIC;
DROP TRIGGER IF EXISTS submission_stamp ON submission;
CREATE TRIGGER submission_stamp BEFORE INSERT OR UPDATE ON submission
    FOR EACH ROW EXECUTE FUNCTION public.submission_stamp();

-- saved queries: updated_at follows every change (api/account.py sets it too; this makes it certain)
CREATE OR REPLACE FUNCTION public.touch_updated_at() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION public.touch_updated_at() FROM PUBLIC;
DROP TRIGGER IF EXISTS touch_updated_at ON auth.saved_query;
CREATE TRIGGER touch_updated_at BEFORE UPDATE ON auth.saved_query
    FOR EACH ROW EXECUTE FUNCTION public.touch_updated_at();

-- ---------------------------------------------------------------- 7. rules the data already keeps (A-DB-08)
-- Each is added NOT VALID (no scan, no long lock) and then validated. Should a database hold a row that breaks a
-- rule, the rule stays NOT VALID (new rows are still checked) and a notice names it: published values are never
-- changed here. The lists must stay in step with the code that checks contributions:
--   source.licence  = scripts/check_sources.py ALLOWED
--   flow.unit       = integration/units.py REFERENCE_UNITS, plus the spellings the seed data uses
--   process.year    = contracts/templates/process.schema.json (1990 to 2060)
--   vehicle         = contracts/templates/bom.schema.json and integration/validate.py (battery for BEV and hybrid)
-- tests/test_migration_004.py compares them.
DO $$
DECLARE
    r record;
BEGIN
    FOR r IN SELECT * FROM (VALUES
        ('public.source', 'source_year_check', 'year IS NULL OR year BETWEEN 1800 AND 2100'),
        ('public.source', 'source_url_check', 'url IS NULL OR url ~ ''^https?://'''),
        ('public.source', 'source_sha256_check', 'sha256 IS NULL OR sha256 ~ ''^[0-9a-f]{64}$'''),
        ('public.source', 'source_licence_check',
         'licence IN (''public-gov-publication'', ''GODL-India'', ''public-disclosure'', ''citation-only'', '
         '''CC-BY-4.0'', ''CC-BY-SA-4.0'', ''CC0'', ''GREET-public'', ''EF-public'', ''to-verify'')'),
        ('public.flow', 'flow_unit_check',
         'unit IN (''kg'', ''MJ'', ''kWh'', ''m^3'', ''m3'', ''L'', ''km'', ''t*km'', ''tkm'', ''item'', ''m^2'', '
         '''kg*CO2e'', ''kg*a'')'),
        ('public.process', 'process_year_check', 'year BETWEEN 1990 AND 2060'),
        ('public.process', 'process_state_code_check', 'state_code ~ ''^(IN|IN-[A-Z]{2}|GLO|RoW)$'''),
        ('public.process', 'process_reference_amount_check', 'reference_amount > 0'),
        ('public.exchange', 'exchange_uncertainty_check', 'gsd >= 1 AND basic_uncertainty >= 1'),
        ('public.exchange_candidate', 'exchange_candidate_dqi_mean_check', 'dqi_mean BETWEEN 1 AND 5'),
        ('public.vehicle', 'vehicle_mass_check', 'kerb_mass_kg > 0 AND lab_energy > 0'),
        ('public.vehicle', 'vehicle_lab_energy_unit_check',
         'lab_energy_unit IN (''kWh/km'', ''L/km'', ''kg/km'', ''MJ/km'')'),
        ('public.vehicle', 'vehicle_lab_cycle_check', 'lab_cycle IN (''MIDC'', ''WLTP'')'),
        ('public.vehicle', 'vehicle_battery_check',
         'powertrain NOT IN (''BEV'', ''strong-hybrid'') OR coalesce(battery_kwh, 0) > 0'),
        ('public.provenance', 'provenance_approval_check', '(approver IS NULL) = (approved_at IS NULL)'),
        ('public.review_item', 'review_item_decided_check', 'status = ''pending'' OR decided_at IS NOT NULL'),
        ('public.submission', 'submission_decided_check',
         'status IN (''submitted'', ''checks_failed'', ''checks_passed'') OR decided_at IS NOT NULL'),
        ('auth.app_user', 'app_user_email_check', 'length(email) BETWEEN 3 AND 320 AND email LIKE ''%_@_%'''),
        ('auth.app_user', 'app_user_name_check', 'length(name) <= 200'),
        ('auth.api_token', 'api_token_name_check', 'length(name) BETWEEN 1 AND 200'),
        ('auth.saved_query', 'saved_query_name_check', 'length(name) BETWEEN 1 AND 200'),
        ('auth.saved_query', 'saved_query_sql_check', 'length(sql) <= 20000')
    ) AS t(tbl, name, expr)
    LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = r.tbl::regclass AND conname = r.name) THEN
            EXECUTE format('ALTER TABLE %s ADD CONSTRAINT %I CHECK (%s) NOT VALID', r.tbl, r.name, r.expr);
        END IF;
        IF EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = r.tbl::regclass AND conname = r.name
                   AND NOT convalidated) THEN
            BEGIN
                EXECUTE format('ALTER TABLE %s VALIDATE CONSTRAINT %I', r.tbl, r.name);
            EXCEPTION WHEN check_violation THEN
                RAISE NOTICE 'rule % on % kept NOT VALID: existing rows break it (new rows are checked)',
                    r.name, r.tbl;
            END;
        END IF;
    END LOOP;
END $$;

-- ---------------------------------------------------------------- 8. who may read review items (A-DB-02)
-- Values read from company reports are public once a reviewer approved them, like submissions; until then only
-- admins see them (the API's review queue is admins only). Same shape as 001: `all_rows` keeps every other login
-- working, the RESTRICTIVE policy narrows the reader.
ALTER TABLE review_item ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS all_rows ON review_item;
CREATE POLICY all_rows ON review_item USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS reader_reviewed ON review_item;
CREATE POLICY reader_reviewed ON review_item AS RESTRICTIVE FOR SELECT TO bharatlca_reader
    USING (status = 'approved');

-- The log rows of a hidden submission or review item are hidden with it. A numeric object_id is compared as a
-- number, so the primary key is used (the old rule cast every id to text). Ids longer than 18 digits match no row.
-- The other log rows (ETL template loads list process ids, comma separated) stay visible.
DROP POLICY IF EXISTS reader_reviewed ON audit_log;
CREATE POLICY reader_reviewed ON audit_log AS RESTRICTIVE FOR SELECT TO bharatlca_reader
    USING (CASE
        WHEN object_type = 'submission' AND object_id ~ '^[0-9]+$' THEN
            length(object_id) <= 18 AND EXISTS (SELECT 1 FROM submission s WHERE s.id = audit_log.object_id::bigint)
        WHEN object_type = 'review_item' AND object_id ~ '^[0-9]+$' THEN
            length(object_id) <= 18 AND EXISTS (SELECT 1 FROM review_item r WHERE r.id = audit_log.object_id::bigint)
        ELSE true
    END);

-- ---------------------------------------------------------------- 9. retention of the sign-in log (A-DB-10)
-- auth.event keeps 180 days. Old events are removed whenever a session starts (a sign-in or a guest visit): one
-- index range scan on event_at_id_idx, empty almost every time. Expired sessions are removed at the same moment
-- by api/auth.py and by the admin action "Remove expired sessions"; auth.prune_old_rows() does both, for an admin
-- maintenance action or a scheduled job.
CREATE OR REPLACE FUNCTION auth.prune_old_rows(event_days integer DEFAULT 180,
                                               OUT sessions_removed bigint, OUT events_removed bigint)
LANGUAGE plpgsql AS $$
BEGIN
    DELETE FROM auth.app_session WHERE expires_at <= now();
    GET DIAGNOSTICS sessions_removed = ROW_COUNT;
    DELETE FROM auth.event WHERE at < now() - make_interval(days => greatest(event_days, 1));
    GET DIAGNOSTICS events_removed = ROW_COUNT;
END $$;
REVOKE EXECUTE ON FUNCTION auth.prune_old_rows(integer) FROM PUBLIC;

CREATE OR REPLACE FUNCTION auth.prune_old_events() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    DELETE FROM auth.event WHERE at < now() - interval '180 days';
    RETURN NULL;
END $$;
REVOKE EXECUTE ON FUNCTION auth.prune_old_events() FROM PUBLIC;
DROP TRIGGER IF EXISTS prune_old_events ON auth.app_session;
CREATE TRIGGER prune_old_events AFTER INSERT ON auth.app_session
    FOR EACH STATEMENT EXECUTE FUNCTION auth.prune_old_events();

-- ---------------------------------------------------------------- 10. the supplier vault (N8), made here
-- ingestion/vault.py used to create it on first use; it now exists on every migrated database. Same definition.
CREATE SCHEMA IF NOT EXISTS vault;
CREATE TABLE IF NOT EXISTS vault.entry (
    id               BIGSERIAL PRIMARY KEY,
    contributor_hash TEXT NOT NULL,
    product          TEXT NOT NULL,          -- product flow id, e.g. 'steel', 'li-ion-cells-bev'
    product_unit     TEXT NOT NULL,          -- per kg / t / item / kWh of product
    metric           TEXT NOT NULL CHECK (metric IN ('gwp100_kg_co2e', 'electricity_kwh')),
    value            DOUBLE PRECISION NOT NULL CHECK (value > 0),
    year             SMALLINT NOT NULL CHECK (year BETWEEN 2010 AND 2060),
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
REVOKE ALL ON SCHEMA vault FROM PUBLIC, bharatlca_reader;
REVOKE ALL ON ALL TABLES IN SCHEMA vault FROM PUBLIC, bharatlca_reader;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA vault FROM PUBLIC, bharatlca_reader;

-- ---------------------------------------------------------------- 11. what each table and column means
-- Shown in the database explorer next to each table and column (api/dbexplorer.py reads them from here).
COMMENT ON TABLE source IS 'Documents and datasets the values are taken from, with publisher, trust tier and licence.';
COMMENT ON COLUMN source.id IS 'Short name of the source, used to link values to it.';
COMMENT ON COLUMN source.title IS 'Title of the document or dataset.';
COMMENT ON COLUMN source.publisher IS 'Who published it.';
COMMENT ON COLUMN source.url IS 'Where to find it online, if it has a web address.';
COMMENT ON COLUMN source.year IS 'Year of publication, where known.';
COMMENT ON COLUMN source.tier IS 'How close the source is to Indian data: 1 official Indian, 2 Indian company or literature, 3 international stand-in.';
COMMENT ON COLUMN source.licence IS 'Licence the source is published under; only licences that allow reuse are accepted.';
COMMENT ON COLUMN source.sha256 IS 'Fingerprint of the downloaded file, to prove which copy was used.';
COMMENT ON COLUMN source.retrieved_at IS 'When the file was downloaded; not recorded yet for most sources.';
COMMENT ON COLUMN source.notes IS 'Anything worth knowing about the source.';

COMMENT ON TABLE flow IS 'What moves between processes or out to nature: materials, energy and emissions.';
COMMENT ON COLUMN flow.id IS 'Short name of the flow.';
COMMENT ON COLUMN flow.name IS 'Name of the flow.';
COMMENT ON COLUMN flow.kind IS 'technosphere for products, materials and energy; elementary for emissions to nature.';
COMMENT ON COLUMN flow.unit IS 'Unit every amount of this flow is stored in, such as kg or kWh.';
COMMENT ON COLUMN flow.category IS 'Where an emission goes, such as air; empty for products.';
COMMENT ON COLUMN flow.ef31_uuid IS 'Matching identifier in the European EF 3.1 list of emissions, where known.';

COMMENT ON TABLE provenance IS 'Where each value came from: the source, the page, the quoted text, how it was read and who approved it.';
COMMENT ON COLUMN provenance.id IS 'Number of the provenance record.';
COMMENT ON COLUMN provenance.source_id IS 'The source the value was read from.';
COMMENT ON COLUMN provenance.doc_sha256 IS 'Fingerprint of the exact document file that was read.';
COMMENT ON COLUMN provenance.page IS 'Page or pages of the document, such as 112-113.';
COMMENT ON COLUMN provenance.table_ref IS 'Table or figure in the document the value is in.';
COMMENT ON COLUMN provenance.quoted_span IS 'The exact text the value was taken from.';
COMMENT ON COLUMN provenance.extractor IS 'How the value was read: template, etl, llm (AI, then checked by a person), rule_parser or manual.';
COMMENT ON COLUMN provenance.extractor_version IS 'Version of the program or AI model that read the value.';
COMMENT ON COLUMN provenance.approver IS 'Person who checked and approved the value; empty until approved.';
COMMENT ON COLUMN provenance.approved_at IS 'When the value was approved.';
COMMENT ON COLUMN provenance.created_at IS 'When the record was added.';

COMMENT ON TABLE process IS 'Unit processes: making a material, a part, a fuel or a vehicle, for one place, year and route.';
COMMENT ON COLUMN process.id IS 'Short name of the process.';
COMMENT ON COLUMN process.name IS 'Name of the process.';
COMMENT ON COLUMN process.reference_flow IS 'The product the process makes; all its inputs and outputs are per this product.';
COMMENT ON COLUMN process.reference_amount IS 'How much of the product the inputs and outputs refer to, in the product''s unit.';
COMMENT ON COLUMN process.state_code IS 'Where it applies: an Indian state code such as IN-MH, IN for all of India, GLO or RoW for stand-ins from elsewhere.';
COMMENT ON COLUMN process.year IS 'Year the data describes.';
COMMENT ON COLUMN process.tech_route IS 'How it is made, such as BF-BOF or scrap-EAF for steel, with a short note where needed.';
COMMENT ON COLUMN process.is_synthetic IS 'Yes if the values are made up for demonstrations; such processes are always badged.';
COMMENT ON COLUMN process.gapfill_level IS 'How the data was filled in: 1 Indian value for this place and year, 2 Indian value adjusted, 3 Indian company report, 4 international stand-in re-run with Indian energy, 5 estimate (never used for headline results).';
COMMENT ON COLUMN process.status IS 'Stage of review: draft, approved, released or retired.';
COMMENT ON COLUMN process.created_at IS 'When the process was added.';

COMMENT ON TABLE exchange IS 'Inputs and outputs of each process, each with its source and five data-quality scores.';
COMMENT ON COLUMN exchange.id IS 'Number of the input or output.';
COMMENT ON COLUMN exchange.process_id IS 'The process this is an input to or output of.';
COMMENT ON COLUMN exchange.flow_id IS 'What goes in or comes out.';
COMMENT ON COLUMN exchange.direction IS 'input or output.';
COMMENT ON COLUMN exchange.amount IS 'How much, in the unit of the flow, per reference amount of the process.';
COMMENT ON COLUMN exchange.provider_process_id IS 'The process that supplies this input, where one is named.';
COMMENT ON COLUMN exchange.provenance_id IS 'Where the amount came from.';
COMMENT ON COLUMN exchange.dqi_reliability IS 'How trustworthy the source is: 1 best, 5 worst.';
COMMENT ON COLUMN exchange.dqi_completeness IS 'How complete the underlying data is: 1 best, 5 worst.';
COMMENT ON COLUMN exchange.dqi_temporal IS 'How close in time the data is: 1 best, 5 worst.';
COMMENT ON COLUMN exchange.dqi_geographic IS 'How close in place the data is: 1 best, 5 worst.';
COMMENT ON COLUMN exchange.dqi_technological IS 'How close the technology is: 1 best, 5 worst.';
COMMENT ON COLUMN exchange.basic_uncertainty IS 'Spread the value has even with perfect data; 1 means none.';
COMMENT ON COLUMN exchange.gsd IS 'Spread of the value (geometric standard deviation) from the five scores; 1 means no spread.';
COMMENT ON COLUMN exchange.parameter IS 'Name of the scenario setting that changes this amount, if any.';

COMMENT ON TABLE exchange_candidate IS 'Values from different sources for the same input or output, kept side by side; one is chosen.';
COMMENT ON COLUMN exchange_candidate.id IS 'Number of the candidate value.';
COMMENT ON COLUMN exchange_candidate.exchange_id IS 'The input or output this value is a candidate for.';
COMMENT ON COLUMN exchange_candidate.provenance_id IS 'Where this candidate value came from.';
COMMENT ON COLUMN exchange_candidate.amount IS 'The candidate value, in the unit of the flow.';
COMMENT ON COLUMN exchange_candidate.dqi_mean IS 'Average of its five data-quality scores: 1 best, 5 worst.';
COMMENT ON COLUMN exchange_candidate.selected IS 'Yes for the value that is used; the spread of the others feeds the uncertainty.';

COMMENT ON TABLE vehicle IS 'Reference vehicles of the case studies.';
COMMENT ON COLUMN vehicle.id IS 'Short name of the vehicle.';
COMMENT ON COLUMN vehicle.name IS 'Name of the vehicle.';
COMMENT ON COLUMN vehicle.segment IS 'Vehicle class, such as compact-car.';
COMMENT ON COLUMN vehicle.powertrain IS 'What drives it: petrol-E20, diesel, CNG, strong-hybrid or BEV (battery electric).';
COMMENT ON COLUMN vehicle.kerb_mass_kg IS 'Weight of the empty vehicle, in kg.';
COMMENT ON COLUMN vehicle.lab_energy IS 'Energy or fuel used per km in the official test, in the unit next to it.';
COMMENT ON COLUMN vehicle.lab_energy_unit IS 'Unit of the test figure: kWh/km, L/km, kg/km or MJ/km.';
COMMENT ON COLUMN vehicle.lab_cycle IS 'The official test cycle: MIDC (India) or WLTP.';
COMMENT ON COLUMN vehicle.battery_kwh IS 'Battery size in kWh, for electric and hybrid vehicles.';
COMMENT ON COLUMN vehicle.is_synthetic IS 'Yes if the vehicle is made up for demonstrations; such vehicles are always badged.';
COMMENT ON COLUMN vehicle.provenance_id IS 'Where the vehicle figures came from.';

COMMENT ON TABLE bom IS 'Bill of materials of a vehicle: what it is made of (one version per row).';
COMMENT ON COLUMN bom.id IS 'Short name of the bill of materials.';
COMMENT ON COLUMN bom.vehicle_id IS 'The vehicle it describes.';
COMMENT ON COLUMN bom.version IS 'Version of the bill of materials.';

COMMENT ON TABLE bom_item IS 'Materials in a bill of materials, by component, in kg. A component can list one material more than once for different parts.';
COMMENT ON COLUMN bom_item.id IS 'Number of the line.';
COMMENT ON COLUMN bom_item.bom_id IS 'The bill of materials this line belongs to.';
COMMENT ON COLUMN bom_item.component IS 'Part of the vehicle, such as body, battery-pack or tyres.';
COMMENT ON COLUMN bom_item.material_flow_id IS 'The material.';
COMMENT ON COLUMN bom_item.mass_kg IS 'How much of the material, in kg.';
COMMENT ON COLUMN bom_item.origin IS 'Made in India (domestic), imported, or unknown.';
COMMENT ON COLUMN bom_item.battery_id IS 'Battery identifier, for battery packs.';
COMMENT ON COLUMN bom_item.provenance_id IS 'Where the line came from.';

COMMENT ON TABLE impact_category IS 'Impact categories results are given in, such as climate change over 100 years.';
COMMENT ON COLUMN impact_category.id IS 'Short name of the impact category.';
COMMENT ON COLUMN impact_category.method IS 'The assessment method it belongs to, such as IPCC AR6 GWP100.';
COMMENT ON COLUMN impact_category.name IS 'Name of the impact category.';
COMMENT ON COLUMN impact_category.unit IS 'Unit results are given in, such as kg CO2e.';

COMMENT ON TABLE cf IS 'Characterisation factors: how much impact one unit of a flow causes.';
COMMENT ON COLUMN cf.impact_category_id IS 'The impact category.';
COMMENT ON COLUMN cf.flow_id IS 'The emission or flow.';
COMMENT ON COLUMN cf.value IS 'Impact per unit of the flow, in the unit of the impact category.';

COMMENT ON TABLE grid_scenario IS 'Named futures for the electricity grid: slow, planned and accelerated.';
COMMENT ON COLUMN grid_scenario.id IS 'Name of the scenario: slow, planned or accelerated.';
COMMENT ON COLUMN grid_scenario.description IS 'What the scenario assumes.';
COMMENT ON COLUMN grid_scenario.source_id IS 'The source the scenario follows, where linked.';

COMMENT ON TABLE release IS 'Published versions of the database, with a fingerprint of the data and a DOI.';
COMMENT ON COLUMN release.version IS 'Version number, such as v1.0.0.';
COMMENT ON COLUMN release.git_sha IS 'Version of the code the release was made with.';
COMMENT ON COLUMN release.data_hash IS 'Fingerprint of the released data, to prove which data it is.';
COMMENT ON COLUMN release.doi IS 'Permanent DOI link to cite the release, once it has one.';
COMMENT ON COLUMN release.notes IS 'What changed in this release.';
COMMENT ON COLUMN release.created_at IS 'When the release was made.';

COMMENT ON TABLE submission IS 'Datasets people added through the five steps: template, checks, quality score, review, release. Shown once a reviewer approved them.';
COMMENT ON COLUMN submission.id IS 'Number of the submission.';
COMMENT ON COLUMN submission.submitter IS 'Who sent it.';
COMMENT ON COLUMN submission.template_kind IS 'What was sent: process, bom (bill of materials) or grid.';
COMMENT ON COLUMN submission.payload IS 'The filled-in template, as sent.';
COMMENT ON COLUMN submission.check_results IS 'Results of the automatic checks and the data-quality score.';
COMMENT ON COLUMN submission.status IS 'Where it is: submitted, checks_failed, checks_passed, approved, rejected or released.';
COMMENT ON COLUMN submission.reviewer IS 'Person who approved or rejected it.';
COMMENT ON COLUMN submission.release_version IS 'The release it was published in.';
COMMENT ON COLUMN submission.created_at IS 'When it was sent.';
COMMENT ON COLUMN submission.decided_at IS 'When a reviewer approved or rejected it.';
COMMENT ON COLUMN submission.updated_at IS 'When it last changed.';

COMMENT ON TABLE review_item IS 'Values read from company reports by the AI reader and approved by a reviewer.';
COMMENT ON COLUMN review_item.id IS 'Number of the item.';
COMMENT ON COLUMN review_item.source_id IS 'The report the value was read from.';
COMMENT ON COLUMN review_item.doc_sha256 IS 'Fingerprint of the exact report file that was read.';
COMMENT ON COLUMN review_item.page IS 'Page of the report.';
COMMENT ON COLUMN review_item.table_ref IS 'Table in the report the value is in.';
COMMENT ON COLUMN review_item.extracted IS 'The value that was read, with its unit, period and the quoted text.';
COMMENT ON COLUMN review_item.model_version IS 'The AI model that read it.';
COMMENT ON COLUMN review_item.check_results IS 'Results of the automatic checks: unit, range, quoted text, comparison with other sources.';
COMMENT ON COLUMN review_item.status IS 'Review decision: pending, approved, rejected or re_extract (to be read again).';
COMMENT ON COLUMN review_item.reviewer IS 'Person who decided.';
COMMENT ON COLUMN review_item.decided_at IS 'When the reviewer decided.';
COMMENT ON COLUMN review_item.pedigree IS 'The five data-quality scores the reviewer gave: 1 best, 5 worst.';
COMMENT ON COLUMN review_item.note IS 'The reviewer''s note.';
COMMENT ON COLUMN review_item.run_id IS 'The reading run the value came from.';
COMMENT ON COLUMN review_item.created_at IS 'When the value was read.';

COMMENT ON TABLE audit_log IS 'Change history: who did what to which record, and when.';
COMMENT ON COLUMN audit_log.id IS 'Number of the entry.';
COMMENT ON COLUMN audit_log.actor IS 'Who made the change.';
COMMENT ON COLUMN audit_log.action IS 'What was done.';
COMMENT ON COLUMN audit_log.object_type IS 'Kind of record changed.';
COMMENT ON COLUMN audit_log.object_id IS 'Which record or records (several are separated by commas).';
COMMENT ON COLUMN audit_log.before IS 'The values before the change.';
COMMENT ON COLUMN audit_log.after IS 'The values after the change.';
COMMENT ON COLUMN audit_log.at IS 'When it happened.';   -- named `at`, not created_at: read by that name by the API

-- schema auth and vault: for admins working in psql or a database console (the explorer never shows them)
COMMENT ON TABLE auth.app_user IS 'Accounts that can sign in.';
COMMENT ON COLUMN auth.app_user.email IS 'Sign-in email address (unique, any letter case).';
COMMENT ON COLUMN auth.app_user.name IS 'Name shown in the app.';
COMMENT ON COLUMN auth.app_user.password_hash IS 'Hashed password; empty for an account that signs in with Google only.';
COMMENT ON COLUMN auth.app_user.google_sub IS 'Google''s identifier of the account, for Google sign-in.';
COMMENT ON COLUMN auth.app_user.role IS 'What the account may do: user (read-only), editor (read and write) or admin.';
COMMENT ON COLUMN auth.app_user.disabled IS 'Yes if the account may not sign in.';
COMMENT ON COLUMN auth.app_user.prefs IS 'The person''s own settings, such as number format and time zone.';
COMMENT ON TABLE auth.app_session IS 'Signed-in sessions, guests included. Only a fingerprint of each cookie is kept.';
COMMENT ON COLUMN auth.app_session.ip IS 'Address the session was started from, as sent.';
COMMENT ON TABLE auth.setting IS 'Site settings that differ from their default.';
COMMENT ON TABLE auth.api_token IS 'API tokens; only a fingerprint of each token is kept.';
COMMENT ON TABLE auth.saved_query IS 'Saved queries of the query console, per account.';
COMMENT ON TABLE auth.event IS 'Sign-in and administration events, kept for 180 days.';
COMMENT ON COLUMN auth.event.at IS 'When it happened.';   -- named `at`, not created_at: read by that name by the API
COMMENT ON TABLE vault.entry IS 'Confidential supplier figures; only aggregates of at least five suppliers leave this table.';
