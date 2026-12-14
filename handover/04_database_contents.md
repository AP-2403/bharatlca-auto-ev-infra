# 04 The database: schema and everything in it

Last updated: 14 Dec 2026 at commit d3ed612, by hand against the local database (tables are exact; update again after data changes).

PostgreSQL 16, database `bharatlca` (service `db` in `docker-compose.yml`). The schema is `db/schema.sql` plus the migrations in `db/migrations/` (001 to 005, recorded in `public.schema_migrations`); `db/seed/seed.py` fills it from the processed templates and re-applies the recorded sign-offs (`data/signoffs.csv`). Query it with `docker compose exec -T db psql -U bharatlca -d bharatlca`. The API (`api/main.py`) is the supported way to read it; endpoints are listed in 08_reference_tables.md.

## Contents
1. Row counts
2. Tables and columns
3. Foreign keys
4. Processes
5. Flows
6. Vehicles and bills of materials
7. Sources in the database
8. Provenance and sign-off
9. Data quality scores
10. Reference tables
11. What is not in PostgreSQL

## 1 Row counts

| Table | Rows | Holds |
|---|---|---|
| `audit_log` | 257 | append-only log of changes and approvals |
| `bom` | 4 | one bill of materials per vehicle |
| `bom_item` | 219 | bill-of-materials lines |
| `cf` | 6 | characterisation factors (IPCC AR6 GWP100) |
| `exchange` | 130 | one input or output of a process: amount, pedigree scores, uncertainty, link to provenance |
| `exchange_candidate` | 2 | conflicting sourced values kept side by side; the selected one feeds the exchange amount (BF-BOF steel, A-M-27) |
| `flow` | 49 | things exchanged: products, energy, emissions |
| `grid_scenario` | 3 | future grid scenarios |
| `impact_category` | 1 | impact categories in the database |
| `process` | 49 | unit processes (a material, a fuel, a manufacturing step, a grid mix) |
| `provenance` | 354 | where a value comes from: source, document hash, page, quoted text, extractor, approver |
| `release` | 0 | release records created through the API |
| `review_item` | 247 | AI-extracted values awaiting human review (filled by the curation pipeline with --load) |
| `schema_migrations` | 5 | migration files applied to this database, with their hash and time |
| `source` | 77 | sources loaded into the database (subset of data/sources.csv actually cited by a value) |
| `submission` | 0 | datasets uploaded through Contribute |
| `vehicle` | 4 | the case-study vehicles |

Empty tables are expected on a freshly seeded database: `submission` and `release` fill only when someone uses the Contribute or release functions. `review_item` holds 247 rows, all with status pending, and `exchange_candidate` holds 2 rows.

These counts are from the local development database on 14 Dec. The data tables are the same on the hosted database, which is loaded from the same files. `audit_log` and the `auth` tables record use, so they differ: the hosted `audit_log` holds only its own loads and decisions.

Two more schemas hold the sign-in and vault data (row counts only; see section 2): `auth.app_user` 10, `auth.app_session` 44, `auth.event` 123, `auth.api_token` 0, `auth.saved_query` 0, `auth.setting` 0, `vault.entry` 0.

## 2 Tables and columns

### `audit_log`

| Column | Type | Nullable | Default |
|---|---|---|---|
| id | bigint | NO | nextval('audit_log_id_seq'::regclass) |
| actor | text | NO |  |
| action | text | NO |  |
| object_type | text | NO |  |
| object_id | text | NO |  |
| before | jsonb | YES |  |
| after | jsonb | YES |  |
| at | timestamp with time zone | NO | now() |

### `bom`

| Column | Type | Nullable | Default |
|---|---|---|---|
| id | text | NO |  |
| vehicle_id | text | NO |  |
| version | text | NO | '1'::text |

### `bom_item`

| Column | Type | Nullable | Default |
|---|---|---|---|
| id | bigint | NO | nextval('bom_item_id_seq'::regclass) |
| bom_id | text | NO |  |
| component | text | NO |  |
| material_flow_id | text | NO |  |
| mass_kg | double precision | NO |  |
| origin | text | NO | 'domestic'::text |
| battery_id | text | YES |  |
| provenance_id | bigint | NO |  |

### `cf`

| Column | Type | Nullable | Default |
|---|---|---|---|
| impact_category_id | text | NO |  |
| flow_id | text | NO |  |
| value | double precision | NO |  |

### `exchange`

| Column | Type | Nullable | Default |
|---|---|---|---|
| id | bigint | NO | nextval('exchange_id_seq'::regclass) |
| process_id | text | NO |  |
| flow_id | text | NO |  |
| direction | text | NO |  |
| amount | double precision | NO |  |
| provider_process_id | text | YES |  |
| provenance_id | bigint | NO |  |
| dqi_reliability | smallint | NO |  |
| dqi_completeness | smallint | NO |  |
| dqi_temporal | smallint | NO |  |
| dqi_geographic | smallint | NO |  |
| dqi_technological | smallint | NO |  |
| basic_uncertainty | double precision | NO | 1.05 |
| gsd | double precision | NO |  |
| parameter | text | YES |  |

### `exchange_candidate`

| Column | Type | Nullable | Default |
|---|---|---|---|
| id | bigint | NO | nextval('exchange_candidate_id_seq'::regclass) |
| exchange_id | bigint | NO |  |
| provenance_id | bigint | NO |  |
| amount | double precision | NO |  |
| dqi_mean | double precision | NO |  |
| selected | boolean | NO | false |

### `flow`

| Column | Type | Nullable | Default |
|---|---|---|---|
| id | text | NO |  |
| name | text | NO |  |
| kind | text | NO |  |
| unit | text | NO |  |
| category | text | YES |  |
| ef31_uuid | text | YES |  |

### `grid_scenario`

| Column | Type | Nullable | Default |
|---|---|---|---|
| id | text | NO |  |
| description | text | NO |  |
| source_id | text | YES |  |

### `impact_category`

| Column | Type | Nullable | Default |
|---|---|---|---|
| id | text | NO |  |
| method | text | NO |  |
| name | text | NO |  |
| unit | text | NO |  |

### `process`

| Column | Type | Nullable | Default |
|---|---|---|---|
| id | text | NO |  |
| name | text | NO |  |
| reference_flow | text | NO |  |
| reference_amount | double precision | NO | 1.0 |
| state_code | text | NO | 'IN'::text |
| year | integer | NO |  |
| tech_route | text | YES |  |
| is_synthetic | boolean | NO | false |
| gapfill_level | smallint | NO | 1 |
| status | text | NO | 'draft'::text |
| created_at | timestamp with time zone | NO | now() |

### `provenance`

| Column | Type | Nullable | Default |
|---|---|---|---|
| id | bigint | NO | nextval('provenance_id_seq'::regclass) |
| source_id | text | NO |  |
| doc_sha256 | text | YES |  |
| page | text | YES |  |
| table_ref | text | YES |  |
| quoted_span | text | YES |  |
| extractor | text | NO |  |
| extractor_version | text | YES |  |
| approver | text | YES |  |
| approved_at | timestamp with time zone | YES |  |
| created_at | timestamp with time zone | NO | now() |

### `release`

| Column | Type | Nullable | Default |
|---|---|---|---|
| version | text | NO |  |
| git_sha | text | NO |  |
| data_hash | text | NO |  |
| doi | text | YES |  |
| notes | text | YES |  |
| created_at | timestamp with time zone | NO | now() |

### `review_item`

| Column | Type | Nullable | Default |
|---|---|---|---|
| id | bigint | NO | nextval('review_item_id_seq'::regclass) |
| source_id | text | NO |  |
| doc_sha256 | text | NO |  |
| page | text | YES |  |
| table_ref | text | YES |  |
| extracted | jsonb | NO |  |
| model_version | text | YES |  |
| check_results | jsonb | NO |  |
| status | text | NO | 'pending'::text |
| reviewer | text | YES |  |
| decided_at | timestamp with time zone | YES |  |
| pedigree | jsonb | YES |  |
| note | text | YES |  |
| run_id | text | YES |  |
| created_at | timestamp with time zone | NO | now() |

### `schema_migrations`

| Column | Type | Nullable | Default |
|---|---|---|---|
| filename | text | NO |  |
| sha256 | text | NO |  |
| applied_at | timestamp with time zone | NO | now() |

### `source`

| Column | Type | Nullable | Default |
|---|---|---|---|
| id | text | NO |  |
| title | text | NO |  |
| publisher | text | NO |  |
| url | text | YES |  |
| year | integer | YES |  |
| tier | smallint | NO |  |
| licence | text | NO |  |
| sha256 | text | YES |  |
| retrieved_at | timestamp with time zone | YES |  |
| notes | text | YES |  |

### `submission`

| Column | Type | Nullable | Default |
|---|---|---|---|
| id | bigint | NO | nextval('submission_id_seq'::regclass) |
| submitter | text | NO |  |
| template_kind | text | NO |  |
| payload | jsonb | NO |  |
| check_results | jsonb | YES |  |
| status | text | NO | 'submitted'::text |
| reviewer | text | YES |  |
| release_version | text | YES |  |
| created_at | timestamp with time zone | NO | now() |
| decided_at | timestamp with time zone | YES |  |
| updated_at | timestamp with time zone | NO | now() |

### `vehicle`

| Column | Type | Nullable | Default |
|---|---|---|---|
| id | text | NO |  |
| name | text | NO |  |
| segment | text | NO |  |
| powertrain | text | NO |  |
| kerb_mass_kg | double precision | NO |  |
| lab_energy | double precision | NO |  |
| lab_energy_unit | text | NO |  |
| lab_cycle | text | NO | 'MIDC'::text |
| battery_kwh | double precision | YES |  |
| is_synthetic | boolean | NO | false |
| provenance_id | bigint | YES |  |

Check constraints, indexes and triggers are in `../db/schema.sql` and `../db/migrations/`.

### Other schemas: `auth` and `vault`

Added by the migrations in `db/migrations/` (002 to 005). Only table names, columns and row counts are listed here; nothing from these tables is reproduced in this file. `auth.app_session.token_hash` and `auth.api_token.token_hash` hold only a fingerprint of the cookie or token.

`auth.api_token` (0 rows): API tokens; only a fingerprint of each token is kept.

| Column | Type | Nullable | Default |
|---|---|---|---|
| id | bigint | NO | nextval('auth.api_token_id_seq'::regclass) |
| user_id | bigint | NO |  |
| name | text | NO |  |
| token_hash | bytea | NO |  |
| prefix | text | NO |  |
| created_at | timestamp with time zone | NO | now() |
| expires_at | timestamp with time zone | NO |  |
| last_used_at | timestamp with time zone | YES |  |
| revoked_at | timestamp with time zone | YES |  |

`auth.app_session` (44 rows): signed-in sessions, guests included.

| Column | Type | Nullable | Default |
|---|---|---|---|
| token_hash | bytea | NO |  |
| user_id | bigint | YES |  |
| role | text | NO |  |
| created_at | timestamp with time zone | NO | now() |
| expires_at | timestamp with time zone | NO |  |
| last_seen_at | timestamp with time zone | YES |  |
| user_agent | text | YES |  |
| ip | text | YES |  |

`auth.app_user` (10 rows): accounts that can sign in.

| Column | Type | Nullable | Default |
|---|---|---|---|
| id | bigint | NO | nextval('auth.app_user_id_seq'::regclass) |
| email | text | NO |  |
| name | text | NO |  |
| password_hash | text | YES |  |
| google_sub | text | YES |  |
| role | text | NO | 'user'::text |
| created_at | timestamp with time zone | NO | now() |
| last_login_at | timestamp with time zone | YES |  |
| disabled | boolean | NO | false |
| prefs | jsonb | NO | '{}'::jsonb |
| password_changed_at | timestamp with time zone | YES |  |

`auth.event` (123 rows): sign-in and administration events, kept for 180 days.

| Column | Type | Nullable | Default |
|---|---|---|---|
| id | bigint | NO | nextval('auth.event_id_seq'::regclass) |
| at | timestamp with time zone | NO | now() |
| actor_id | bigint | YES |  |
| actor_label | text | YES |  |
| action | text | NO |  |
| target | text | YES |  |
| detail | jsonb | YES |  |
| ip | text | YES |  |

`auth.saved_query` (0 rows): saved queries of the query console, per account.

| Column | Type | Nullable | Default |
|---|---|---|---|
| id | bigint | NO | nextval('auth.saved_query_id_seq'::regclass) |
| user_id | bigint | NO |  |
| name | text | NO |  |
| sql | text | NO |  |
| created_at | timestamp with time zone | NO | now() |
| updated_at | timestamp with time zone | NO | now() |

`auth.setting` (0 rows): site settings that differ from their default.

| Column | Type | Nullable | Default |
|---|---|---|---|
| key | text | NO |  |
| value | jsonb | NO |  |
| updated_by | bigint | YES |  |
| updated_at | timestamp with time zone | NO | now() |

`auth.reader_open_functions` is a view with one column, `signature` (text).

`vault.entry` (0 rows): confidential supplier figures; only aggregates of at least five suppliers leave this table.

| Column | Type | Nullable | Default |
|---|---|---|---|
| id | bigint | NO | nextval('vault.entry_id_seq'::regclass) |
| contributor_hash | text | NO |  |
| product | text | NO |  |
| product_unit | text | NO |  |
| metric | text | NO |  |
| value | double precision | NO |  |
| year | smallint | NO |  |
| created_at | timestamp with time zone | NO | now() |

## 3 Foreign keys

| Table | Constraint |
|---|---|
| bom | FOREIGN KEY (vehicle_id) REFERENCES vehicle(id) ON DELETE CASCADE |
| bom_item | FOREIGN KEY (provenance_id) REFERENCES provenance(id) |
| bom_item | FOREIGN KEY (material_flow_id) REFERENCES flow(id) |
| bom_item | FOREIGN KEY (bom_id) REFERENCES bom(id) ON DELETE CASCADE |
| cf | FOREIGN KEY (flow_id) REFERENCES flow(id) |
| cf | FOREIGN KEY (impact_category_id) REFERENCES impact_category(id) |
| exchange | FOREIGN KEY (provenance_id) REFERENCES provenance(id) |
| exchange | FOREIGN KEY (provider_process_id) REFERENCES process(id) |
| exchange | FOREIGN KEY (flow_id) REFERENCES flow(id) |
| exchange | FOREIGN KEY (process_id) REFERENCES process(id) ON DELETE CASCADE |
| exchange_candidate | FOREIGN KEY (provenance_id) REFERENCES provenance(id) |
| exchange_candidate | FOREIGN KEY (exchange_id) REFERENCES exchange(id) ON DELETE CASCADE |
| grid_scenario | FOREIGN KEY (source_id) REFERENCES source(id) |
| process | FOREIGN KEY (reference_flow) REFERENCES flow(id) |
| provenance | FOREIGN KEY (source_id) REFERENCES source(id) |
| review_item | FOREIGN KEY (source_id) REFERENCES source(id) |
| submission | FOREIGN KEY (release_version) REFERENCES release(version) |
| vehicle | FOREIGN KEY (provenance_id) REFERENCES provenance(id) |
| auth.api_token | FOREIGN KEY (user_id) REFERENCES auth.app_user(id) ON DELETE CASCADE |
| auth.app_session | FOREIGN KEY (user_id) REFERENCES auth.app_user(id) ON DELETE CASCADE |
| auth.saved_query | FOREIGN KEY (user_id) REFERENCES auth.app_user(id) ON DELETE CASCADE |
| auth.setting | FOREIGN KEY (updated_by) REFERENCES auth.app_user(id) ON DELETE SET NULL |

## 4 Processes

| Id | Name | Reference flow | State | Year | Route | Synthetic | Gap-fill level | Status | Exchanges |
|---|---|---|---|---|---|---|---|---|---|
| adhesives-in-2023 | Adhesives and sealants (as GREET average plastic, A-M-19) | adhesives | IN | 2023 | link to average plastic | f | 4 | draft | 1 |
| alumina-bayer-in-2023 | Alumina, Bayer refining, India, FY 2023-24 (CCTS output-weighted) | alumina | IN | 2023 | Bayer | f | 1 | draft | 1 |
| aluminium-cast-in-2023 | Aluminium, cast, Indian ingot + GREET stage re-run | aluminium-cast | IN | 2023 | ingot + die casting | f | 4 | draft | 5 |
| aluminium-primary-in-2023 | Aluminium, primary, liquid, India, FY 2023-24 | aluminium-primary-ingot | IN | 2023 | Hall-Heroult, prebake, captive coal | f | 2 | draft | 4 |
| aluminium-secondary-in-2023 | Aluminium, secondary ingot from scrap, India, FY 2023-24 | aluminium-secondary-ingot | IN | 2023 | remelting (cut-off) | f | 1 | draft | 1 |
| aluminium-wrought-in-2023 | Aluminium, wrought automotive (sheet + extrusion), Indian ingot + GREET stage re-run | aluminium-wrought | IN | 2023 | ingot + forming incl. remelt (sheet/extrusion) | f | 4 | draft | 7 |
| battery-lead-acid-greet-us-2023 | 12 V lead-acid battery (materials), GREET 2025 as published (minor material (A-M-17)) | battery-lead-acid | IN | 2023 | GREET proxy, US energy, not re-run | f | 4 | draft | 3 |
| brake-fluid-greet-us-2023 | Brake Fluid, production, GREET 2025 as published (minor material (A-M-17)) | brake-fluid | IN | 2023 | GREET proxy, US energy, not re-run | f | 4 | draft | 3 |
| cast-iron-greet-us-2023 | Cast iron, GREET 2025 as published (minor material (A-M-17)) | cast-iron | IN | 2023 | GREET proxy, US energy, not re-run | f | 4 | draft | 3 |
| cathode-lfp-greet-us-2023 | LFP cathode active material (hydrothermal), GREET 2025 as published (imported (A-V-09, A-M-16)) | cathode-lfp | IN | 2023 | GREET proxy, US energy, not re-run | f | 4 | draft | 3 |
| cathode-nmc622-greet-us-2023 | NMC622 cathode active material, GREET 2025 as published (imported (A-V-09, A-M-16)) | cathode-nmc622 | IN | 2023 | GREET proxy, US energy, not re-run | f | 4 | draft | 3 |
| cathode-nmc811-greet-us-2023 | NMC811 cathode active material, GREET 2025 as published (imported (A-V-09, A-M-16)) | cathode-nmc811 | IN | 2023 | GREET proxy, US energy, not re-run | f | 4 | draft | 3 |
| cfrp-greet-us-2023 | Carbon-fibre reinforced plastic, GREET 2025 as published (minor material (A-M-17)) | cfrp | IN | 2023 | GREET proxy, US energy, not re-run | f | 4 | draft | 3 |
| coolant-greet-us-2023 | Powertrain Coolant, production, GREET 2025 as published (minor material (A-M-17)) | coolant | IN | 2023 | GREET proxy, US energy, not re-run | f | 4 | draft | 3 |
| copper-automotive-in-2023 | Copper / brass, automotive (as copper wire, A-M-15) | copper | IN | 2023 | link to copper wire | f | 4 | draft | 1 |
| copper-wire-greet-in-2023 | Copper wire, sulfide route, concentrate imported, smelted & drawn in India, GREET 2025 re-run with Indian electricity | copper-wire | IN | 2023 | GREET proxy, Indian electricity | f | 4 | draft | 3 |
| electricity-aluminium-industry-in-2023 | Electricity, aluminium industry supply mix (captive coal + grid), India, FY 2023-24 | electricity-medium-voltage | IN | 2023 | captive coal CPP + grid | f | 1 | draft | 1 |
| electrolyte-greet-us-2023 | Electrolyte (LiPF6 in EC/DMC), GREET 2025 as published (imported (A-V-09, A-M-16)) | electrolyte | IN | 2023 | GREET proxy, US energy, not re-run | f | 4 | draft | 3 |
| electronics-board-greet-us-2023 | Battery electronics (BMS), GREET 2025 as published (imported (A-V-09, A-M-16)) | electronics-board | IN | 2023 | GREET proxy, US energy, not re-run | f | 4 | draft | 3 |
| engine-oil-greet-us-2023 | Engine Oil, production, GREET 2025 as published (minor material (A-M-17)) | engine-oil | IN | 2023 | GREET proxy, US energy, not re-run | f | 4 | draft | 3 |
| gfrp-greet-us-2023 | Glass-fibre reinforced plastic, GREET 2025 as published (minor material (A-M-17)) | gfrp | IN | 2023 | GREET proxy, US energy, not re-run | f | 4 | draft | 3 |
| glass-automotive-greet-in-2023 | Glass, automotive (flat, tempered/laminated), GREET 2025 re-run with Indian electricity | glass-automotive | IN | 2023 | GREET proxy, Indian electricity | f | 4 | draft | 3 |
| gold-greet-us-2023 | Gold, GREET 2025 as published (minor material (A-M-17)) | gold | IN | 2023 | GREET proxy, US energy, not re-run | f | 4 | draft | 3 |
| graphite-greet-us-2023 | Graphite, battery anode grade, GREET 2025 as published (imported (A-V-09, A-M-16)) | graphite | IN | 2023 | GREET proxy, US energy, not re-run | f | 4 | draft | 3 |
| li-ion-cells-bev-greet-cn-2023 | Li-ion cell production and pack assembly, BEV, China grid (GREET 2025 Battery_Assembly) | li-ion-cells-bev | RoW | 2023 | GREET proxy, China electricity (A-M-20) | f | 4 | draft | 3 |
| li-ion-cells-hev-greet-cn-2023 | Li-ion cell production and pack assembly, HEV, China grid (GREET 2025 Battery_Assembly) | li-ion-cells-hev | RoW | 2023 | GREET proxy, China electricity (A-M-20) | f | 4 | draft | 3 |
| magnesium-greet-us-2023 | Magnesium (GREET average recycled share), GREET 2025 as published (imported (A-V-09, A-M-16)) | magnesium | IN | 2023 | GREET proxy, US energy, not re-run | f | 4 | draft | 4 |
| ndfeb-magnet-greet-us-2023 | NdFeB permanent magnet, GREET 2025 as published (minor material (A-M-17)) | ndfeb-magnet | IN | 2023 | GREET proxy, US energy, not re-run | f | 4 | draft | 3 |
| nickel-greet-us-2023 | Nickel (GREET average recycled share), GREET 2025 as published (minor material (A-M-17)) | nickel | IN | 2023 | GREET proxy, US energy, not re-run | f | 4 | draft | 3 |
| pgm-greet-us-2023 | Platinum-group metals (as platinum), GREET 2025 as published (minor material (A-M-17)) | pgm | IN | 2023 | GREET proxy, US energy, not re-run | f | 4 | draft | 3 |
| plastic-abs-greet-in-2023 | ABS part, moulded/extruded (GREET converting mix), GREET 2025 re-run with Indian electricity | plastic-abs | IN | 2023 | GREET proxy, Indian electricity | f | 4 | draft | 3 |
| plastic-average-greet-in-2023 | Plastics, automotive average (GREET 16-resin mix), GREET 2025 re-run with Indian electricity | plastic-average | IN | 2023 | GREET proxy, Indian electricity | f | 4 | draft | 3 |
| plastic-pp-greet-in-2023 | PP part, moulded/extruded (GREET converting mix), GREET 2025 re-run with Indian electricity | plastic-pp | IN | 2023 | GREET proxy, Indian electricity | f | 4 | draft | 3 |
| power-steering-fluid-greet-us-2023 | Power Steering Fluid, production, GREET 2025 as published (minor material (A-M-17)) | power-steering-fluid | IN | 2023 | GREET proxy, US energy, not re-run | f | 4 | draft | 3 |
| rubber-greet-in-2023 | Rubber (SBR), moulded, average, GREET 2025 re-run with Indian electricity | rubber | IN | 2023 | GREET proxy, Indian electricity | f | 4 | draft | 3 |
| steel-automotive-in-2023 | Steel, automotive stamped sheet (BF-BOF crude, India; GREET finishing re-run) | steel | IN | 2023 | BF-BOF + hot/cold rolling, galvanizing, stamping | f | 4 | draft | 4 |
| steel-crude-bf-bof-in-2023 | Crude steel, BF-BOF route, India average, FY 2023-24 | steel-crude | IN | 2023 | BF-BOF | f | 1 | draft | 1 |
| steel-crude-coal-dri-if-in-2023 | Crude steel, coal DRI-IF route, India average, FY 2023-24 | steel-crude | IN | 2023 | coal DRI-IF | f | 1 | draft | 1 |
| steel-crude-gas-dri-eaf-in-2023 | Crude steel, gas DRI-EAF route, India average, FY 2023-24 | steel-crude | IN | 2023 | gas DRI-EAF | f | 1 | draft | 1 |
| steel-crude-scrap-eaf-in-2023 | Crude steel, scrap EAF route, India average, FY 2023-24 | steel-crude | IN | 2023 | scrap EAF | f | 1 | draft | 1 |
| steel-crude-syngas-dri-eaf-in-2023 | Crude steel, syngas DRI-EAF route, India average, FY 2023-24 | steel-crude | IN | 2023 | syngas DRI-EAF | f | 1 | draft | 1 |
| steel-stainless-greet-us-2023 | Stainless steel, GREET 2025 as published (minor material (A-M-17)) | steel-stainless | IN | 2023 | GREET proxy, US energy, not re-run | f | 4 | draft | 3 |
| transmission-fluid-greet-us-2023 | Transmission Fluid, production, GREET 2025 as published (minor material (A-M-17)) | transmission-fluid | IN | 2023 | GREET proxy, US energy, not re-run | f | 4 | draft | 3 |
| vehicle-assembly-greet-in-2023 | Car assembly (paint, painting, HVAC & lighting, heating, material handling, welding, compressed air), GREET 2025 re-run with Indian electricity | vehicle-assembly | IN | 2023 | GREET unit-process fallback (A-M-21) | f | 4 | draft | 3 |
| vehicle-assembly-in-avg-2025 | Car manufacturing at the OEM plant gate, Indian OEM production-weighted average (msil, tml) | vehicle-assembly | IN | 2025 | Indian OEM average (gap-filling level 2) | f | 2 | draft | 1 |
| vehicle-assembly-msil-in-2025 | Car manufacturing at the OEM plant gate, Maruti Suzuki India Ltd, FY 2025-26 (BRSR Scope 1 + 2) | vehicle-assembly | IN | 2025 | OEM company average (A-M-23) | f | 1 | draft | 1 |
| vehicle-assembly-tml-in-2024 | Car manufacturing at the OEM plant gate, Tata Motors Ltd (passenger vehicles: TMPVL + TPEML), FY 2024-25 (BRSR Scope 1 + 2) | vehicle-assembly | IN | 2024 | OEM company average (A-M-23), PV by difference (A-M-26) | f | 1 | draft | 1 |
| washer-fluid-greet-us-2023 | Windshield Fluid, production, GREET 2025 as published (minor material (A-M-17)) | washer-fluid | IN | 2023 | GREET proxy, US energy, not re-run | f | 4 | draft | 3 |
| zinc-greet-us-2023 | Zinc, GREET 2025 as published (minor material (A-M-17)) | zinc | IN | 2023 | GREET proxy, US energy, not re-run | f | 4 | draft | 3 |

## 5 Flows

| Id | Name | Kind | Unit | Category | EF 3.1 UUID |
|---|---|---|---|---|---|
| c2f6-air | Hexafluoroethane (C2F6) | elementary | kg | air/unspecified |  |
| cf4-air | Tetrafluoromethane (CF4) | elementary | kg | air/unspecified |  |
| ch4-fossil-air | Methane, fossil | elementary | kg | air/unspecified |  |
| co2-fossil-air | Carbon dioxide, fossil | elementary | kg | air/unspecified |  |
| n2o-air | Dinitrogen monoxide | elementary | kg | air/unspecified |  |
| sf6-air | Sulphur hexafluoride (SF6) | elementary | kg | air/unspecified |  |
| adhesives | Adhesives and sealants (as GREET average plastic | technosphere | kg |  |  |
| alumina | Aluminium oxide (alumina) | technosphere | kg |  |  |
| aluminium-cast | Aluminium | technosphere | kg |  |  |
| aluminium-primary-ingot | Aluminium, primary, liquid | technosphere | kg |  |  |
| aluminium-secondary-ingot | Aluminium, secondary ingot | technosphere | kg |  |  |
| aluminium-wrought | Aluminium | technosphere | kg |  |  |
| battery-lead-acid | 12 V lead-acid battery (materials) | technosphere | kg |  |  |
| brake-fluid | Brake Fluid | technosphere | kg |  |  |
| cast-iron | Cast iron | technosphere | kg |  |  |
| cathode-lfp | LFP cathode active material (hydrothermal) | technosphere | kg |  |  |
| cathode-nmc622 | NMC622 cathode active material | technosphere | kg |  |  |
| cathode-nmc811 | NMC811 cathode active material | technosphere | kg |  |  |
| cfrp | Carbon-fibre reinforced plastic | technosphere | kg |  |  |
| coolant | Powertrain Coolant | technosphere | kg |  |  |
| copper | Copper / brass | technosphere | kg |  |  |
| copper-wire | Copper wire, sulfide route, concentrate imported, smelted & drawn in India | technosphere | kg |  |  |
| electricity-medium-voltage | Electricity, medium voltage | technosphere | kWh |  |  |
| electrolyte | Electrolyte (LiPF6 in EC/DMC) | technosphere | kg |  |  |
| electronics-board | Battery electronics (BMS) | technosphere | kg |  |  |
| engine-oil | Engine Oil | technosphere | kg |  |  |
| gfrp | Glass-fibre reinforced plastic | technosphere | kg |  |  |
| glass-automotive | Glass, automotive (flat, tempered/laminated) | technosphere | kg |  |  |
| gold | Gold | technosphere | kg |  |  |
| graphite | Graphite | technosphere | kg |  |  |
| li-ion-cells-bev | Li-ion cell manufacturing, BEV (per kWh) | technosphere | kWh |  |  |
| li-ion-cells-hev | Li-ion cell manufacturing, HEV (per kWh) | technosphere | kWh |  |  |
| magnesium | Magnesium (GREET average recycled share) | technosphere | kg |  |  |
| ndfeb-magnet | NdFeB permanent magnet | technosphere | kg |  |  |
| nickel | Nickel (GREET average recycled share) | technosphere | kg |  |  |
| other | Other materials (GREET 'Others'; cut off, A-M-18) | technosphere | kg |  |  |
| pgm | Platinum-group metals (as platinum) | technosphere | kg |  |  |
| plastic-abs | ABS part, moulded/extruded (GREET converting mix) | technosphere | kg |  |  |
| plastic-average | Plastics | technosphere | kg |  |  |
| plastic-pp | PP part, moulded/extruded (GREET converting mix) | technosphere | kg |  |  |
| power-steering-fluid | Power Steering Fluid | technosphere | kg |  |  |
| rubber | Rubber (SBR), moulded, average | technosphere | kg |  |  |
| steel | Steel | technosphere | kg |  |  |
| steel-crude | Steel, crude (liquid steel cast) | technosphere | kg |  |  |
| steel-stainless | Stainless steel | technosphere | kg |  |  |
| transmission-fluid | Transmission Fluid | technosphere | kg |  |  |
| vehicle-assembly | Vehicle assembly (one car) | technosphere | item |  |  |
| washer-fluid | Windshield Fluid | technosphere | kg |  |  |
| zinc | Zinc | technosphere | kg |  |  |

## 6 Vehicles and bills of materials

| Id | Name | Segment | Powertrain | Kerb mass kg | Lab energy | Unit | Cycle | Battery kWh | Synthetic |
|---|---|---|---|---|---|---|---|---|---|
| compact-city-ehev | Honda City e:HEV (2026) | compact-car | strong-hybrid | 1294 | 0.036684 | L/km | MIDC | 0.75 | f |
| compact-dzire-cng | Maruti Suzuki Dzire 1.2 S-CNG MT (2024) | compact-car | CNG | 1030 | 0.028066 | kg/km | MIDC |  | f |
| compact-dzire-petrol | Maruti Suzuki Dzire 1.2 petrol MT (2024) | compact-car | petrol-E20 | 940 | 0.039761 | L/km | MIDC |  | f |
| compact-tigor-bev | Tata Tigor EV 26 kWh (2023) | compact-car | BEV | 1180 | 0.089636 | kWh/km | MIDC | 26 | f |

`bom` rows:

| id | vehicle_id | version |
|---|---|---|
| compact-city-ehev-bom | compact-city-ehev | 1 |
| compact-dzire-cng-bom | compact-dzire-cng | 1 |
| compact-dzire-petrol-bom | compact-dzire-petrol | 1 |
| compact-tigor-bev-bom | compact-tigor-bev | 1 |

`bom_item` columns: id, bom_id, component, material_flow_id, mass_kg, origin, battery_id, provenance_id. Lines per bill of materials:

| bom_id | Lines |
|---|---|
| compact-city-ehev-bom | 72 |
| compact-dzire-cng-bom | 42 |
| compact-dzire-petrol-bom | 41 |
| compact-tigor-bev-bom | 64 |

## 7 Sources in the database (77)

`data/sources.csv` registers 107 sources; the `source` table holds only those the seed loads because a value or document in the database cites them. The others are used by file-based parts of the model (grid, fuels, prices, EXIOBASE, indicators) or are registered for reference.

| Id | Title | Publisher | Year | Tier | Licence | Provenance records |
|---|---|---|---|---|---|---|
| greet-2025-rev1 | R&D GREET 2025 Rev1 (GREET1 and GREET2 Excel models) | Argonne National Laboratory | 2025 | 3 | GREET-public | 333 |
| mos-greening-steel-roadmap-2024 | Greening the Steel Sector in India: Roadmap and Action Plan | Ministry of Steel, Government of India | 2024 | 1 | public-gov-publication | 5 |
| lse-aluminium-india-2026 | Decarbonising the aluminium sector in India: implications of the CCTS (policy brief) | Grantham Research Institute, LSE | 2026 | 2 | citation-only | 3 |
| msil-dzire-brochure-2024 | Maruti Suzuki Dzire brochure (2024) technical specifications | Maruti Suzuki India Ltd |  | 2 | public-disclosure | 3 |
| ccts-gei-gsr739e-2025 | GHG Emission Intensity Target Rules 2025 (G.S.R. 739(E)) | MoEFCC | 2025 | 1 | public-gov-publication | 2 |
| msil-integrated-report-2025-26 | Maruti Suzuki India Ltd Integrated Annual Report FY 2025-26 (BRSR) | Maruti Suzuki India Ltd | 2026 | 2 | public-disclosure | 2 |
| ccts-gei-gsr25e-2026 | GHG Emission Intensity Target (Amendment) Rules (G.S.R. 25(E)) | MoEFCC | 2026 | 1 | public-gov-publication | 1 |
| cea-general-review-2025 | All India Electricity Statistics, General Review 2025 | Central Electricity Authority | 2025 | 1 | public-gov-publication | 1 |
| hcil-city-brochure-2026 | Honda City brochure (Dec 2026) incl. City e:HEV specifications | Honda Cars India Ltd |  | 2 | public-disclosure | 1 |
| sail-brsr-2025-26 | Steel Authority of India Ltd Business Responsibility & Sustainability Report 2025-26 | Steel Authority of India Ltd | 2026 | 2 | public-disclosure | 1 |
| tata-motors-integrated-report-2024-25 | Tata Motors Ltd (passenger vehicles: TMPVL + TPEML) Integrated Annual Report FY 2024-25 (BRSR) | Tata Motors Ltd (passenger vehicles: TMPVL + TPEML) | 2025 | 2 | public-disclosure | 1 |
| tml-tigor-ev-brochure-2023 | Tata Tigor.ev brochure (MY2023) technical specifications | Tata Motors Ltd |  | 2 | public-disclosure | 1 |
| amara-raja-brsr-2025-26 | Amara Raja Energy & Mobility Ltd Business Responsibility & Sustainability Report FY 2025-26 | Amara Raja Energy & Mobility Ltd |  | 2 | public-disclosure | 0 |
| amara-raja-iar-2025-26 | Amara Raja Energy & Mobility Ltd Integrated Annual Report 2025-26 (BRSR) | Amara Raja Energy & Mobility Ltd |  | 2 | public-disclosure | 0 |
| bee-fuel-norms | Draft Corporate Average Fuel Efficiency standards 2027-32 (CAFE 2027), 25 Sep 2025 | Bureau of Energy Efficiency |  | 1 | public-gov-publication | 0 |
| bharat-forge-iar-2025-26 | Bharat Forge Ltd Integrated Annual Report 2025-26 (BRSR) | Bharat Forge Ltd |  | 2 | public-disclosure | 0 |
| bharatlca-supplier-vault | BharatLCA-Auto confidential supplier vault (published aggregates of >= 5 contributors) | BharatLCA-Auto contributors |  | 2 | CC-BY-4.0 | 0 |
| bosch-brsr-2025-26 | Bosch Ltd Business Responsibility & Sustainability Report 2025-26 (stock-exchange filing) | Bosch Ltd |  | 2 | public-disclosure | 0 |
| ccts-gei-draft-gsr405e-2025 | Draft GHG Emission Intensity Target Amendment Rules 2025 (G.S.R. 405(E) 23.06.2025) - iron and steel | MoEFCC / BEE |  | 1 | public-gov-publication | 0 |
| ccts-gei-gsr794e-2026 | GHG Emission Intensity Target (Amendment) Rules 2026 (G.S.R. 794(E) 07.09.2026) | MoEFCC / BEE |  | 1 | public-gov-publication | 0 |
| cea-co2-baseline-v22 | CO2 Baseline Database for the Indian Power Sector v22.0 | Central Electricity Authority |  | 1 | public-gov-publication | 0 |
| cea-nep | National Electricity Plan Vol-I Generation (2022-32; notified 18.05.2023) | Central Electricity Authority |  | 1 | public-gov-publication | 0 |
| cea-ogm-2029-30-v2 | Report on Optimal Generation Capacity Mix for 2029-30 (Version 2.0) | Central Electricity Authority |  | 1 | public-gov-publication | 0 |
| cea-psp-energy-2026-03 | Power Supply Position - Energy (Revised) - March 2026 | Central Electricity Authority |  | 1 | public-gov-publication | 0 |
| cea-re-generation-2026-03 | Monthly Report of Renewable Generation - March 2026 (state-wise; April 2025-March 2026 cumulative) | Central Electricity Authority |  | 1 | public-gov-publication | 0 |
| datameet-maps-states | India state and union territory boundaries (States/Admin2 shapefile) | DataMeet India community |  | 3 | CC-BY-4.0 | 0 |
| ef31-cfs | EF 3.1 characterisation factors | European Commission JRC |  | 3 | EF-public | 0 |
| endurance-brsr-2025-26 | Endurance Technologies Ltd Business Responsibility & Sustainability Report FY 2025-26 | Endurance Technologies Ltd |  | 2 | public-disclosure | 0 |
| eu-red-ii-2018-2001 | Directive (EU) 2018/2001 (RED II) Annex III V VIII | European Union |  | 3 | CC-BY-4.0 | 0 |
| exide-iar-2025-26 | Exide Industries Ltd Integrated Annual Report 2025-26 (BRSR) | Exide Industries Ltd |  | 2 | public-disclosure | 0 |
| exiobase3 | EXIOBASE 3 (IOT 2024 pxp) | EXIOBASE consortium |  | 3 | CC-BY-SA-4.0 | 0 |
| giz-chintan-elv-2012 | The Story of a Dying Car in India: Understanding the Economic and Materials Flow of End-of-Life Vehicles | GIZ IGEP and Chintan Environmental Research and Action Group |  | 3 | citation-only | 0 |
| grid-india-hourly | NLDC daily Power Supply Position reports ('TimeSeries' 15-min SCADA by source) - data days 14 Jan/Apr/Jul/Oct 2026 | Grid Controller of India |  | 1 | public-gov-publication | 0 |
| hindalco-brsr-2025-26 | Hindalco Industries Ltd Business Responsibility & Sustainability Report 2025-26 | Hindalco Industries Ltd |  | 2 | public-disclosure | 0 |
| hindalco-iar-2025-26 | Hindalco Industries Ltd Integrated Annual Report 2025-26 (BRSR) | Hindalco Industries Ltd |  | 2 | public-disclosure | 0 |
| icct-bs6-2016 | India Bharat Stage VI emission standards (ICCT policy update April 2016) | ICCT |  | 2 | citation-only | 0 |
| icct-eol-india-2026 | End-of-life vehicles in India (ID-424) | ICCT |  | 2 | citation-only | 0 |
| icct-global-lca-2021 | A global comparison of the life-cycle GHG emissions of combustion engine and electric passenger cars (Jul 2021) | ICCT |  | 2 | citation-only | 0 |
| icct-india-lca-2025 | Review of GHG life-cycle assessments of passenger cars in India | ICCT |  | 2 | citation-only | 0 |
| icra-pv-ev-2020 | ICRA Comment: Passenger Vehicles (February 2020) | ICRA Limited |  | 2 | citation-only | 0 |
| ieefa-ev-localisation-2026 | Beyond battery packs: Localisation in manufacturing EV components | Institute for Energy Economics and Financial Analysis (IEEFA) |  | 2 | citation-only | 0 |
| india-ghgp-rail-ef-2015 | India Specific Rail Transport Emission Factors for Passenger Travel and Material Transport, v1.0 (2015) | India GHG Program (WRI India, CII, TERI) |  | 1 | citation-only | 0 |
| india-ghgp-road-ef-2015 | India Specific Road Transport Emission Factors, v1.0 (2015) | India GHG Program (WRI India, CII, TERI) |  | 1 | citation-only | 0 |
| ipcc-2006-v3-ch7 | 2006 IPCC Guidelines for National Greenhouse Gas Inventories, Vol. 3 Ch. 7: Emissions of Fluorinated Substitutes for Ozone Depleting Substances | IPCC NGGIP |  | 1 | citation-only | 0 |
| ipcc-ar6-gwp | IPCC AR6 WG1 Ch7 GWP100 values | IPCC |  | 3 | citation-only | 0 |
| itf-passenger-lca-india | Life-Cycle Assessment of Passenger Transport: An Indian Case Study | International Transport Forum (OECD) |  | 2 | citation-only | 0 |
| jindal-stainless-brsr-2025-26 | Jindal Stainless Ltd Business Responsibility & Sustainability Report 2025-26 | Jindal Stainless Ltd |  | 2 | public-disclosure | 0 |
| jindal-steel-iar-2025-26 | Jindal Steel Ltd Integrated Report FY 2025-26 (BRSR) | Jindal Steel Ltd |  | 2 | public-disclosure | 0 |
| jsw-steel-iar-2025-26 | JSW Steel Ltd Integrated Annual Report FY 2025-26 (BRSR) | JSW Steel Ltd |  | 2 | public-disclosure | 0 |
| kelly-2015-lightweighting-si | Kelly et al. (2015) Impacts of vehicle weight reduction via material substitution on life-cycle GHG emissions, ES&T 49, Supporting Information | Argonne National Laboratory (Environ. Sci. Technol.) |  | 2 | citation-only | 0 |
| minda-corp-ar-2025-26 | Minda Corporation Ltd Annual Report 2025-26 (BRSR) | Minda Corporation Ltd |  | 2 | public-disclosure | 0 |
| minda-corp-brsr-2025-26 | Minda Corporation Ltd Business Responsibility & Sustainability Report 2025-26 | Minda Corporation Ltd |  | 2 | public-disclosure | 0 |
| moefcc-bwmr-2022 | Battery Waste Management Rules, 2022 (S.O. 3984(E), 22.08.2022) | Ministry of Environment Forest and Climate Change |  | 1 | public-gov-publication | 0 |
| moefcc-bwmr-amend-2023 | Battery Waste Management (Amendment) Rules, 2023 (S.O. 4669(E), 25.10.2023) | Ministry of Environment Forest and Climate Change |  | 1 | public-gov-publication | 0 |
| moefcc-bwmr-amend-2024-2 | Battery Waste Management (Second Amendment) Rules, 2024 (S.O. 2374(E), 20.06.2024) | Ministry of Environment Forest and Climate Change |  | 1 | public-gov-publication | 0 |
| moefcc-bwmr-amend-2024-3 | Battery Waste Management (Third Amendment) Rules, 2024 (S.O. 5210(E), 03.12.2024) | Ministry of Environment Forest and Climate Change |  | 1 | public-gov-publication | 0 |
| mop-cafe-revised-draft-2026 | Draft notification CAFE 2027 (revised), 16 Jul 2026 | Ministry of Power / Bureau of Energy Efficiency |  | 1 | public-gov-publication | 0 |
| morth-rvsf-rules-2021 | Motor Vehicles (Registration and Functions of Vehicle Scrapping Facility) Rules, 2021 (G.S.R. 653(E), 23.09.2021) | Ministry of Road Transport and Highways |  | 1 | public-gov-publication | 0 |
| mos-green-steel-taxonomy-2024 | Taxonomy for Green Steel for India (F. No. 1(6)-2024-ID-2 23.12.2024) | Ministry of Steel |  | 1 | public-gov-publication | 0 |
| motherson-ar-2025-26 | Samvardhana Motherson International Ltd Annual Report 2025-26 (BRSR) | Samvardhana Motherson International Ltd |  | 2 | public-disclosure | 0 |
| nalco-ar-2025-26 | National Aluminium Company Ltd 45th Annual Report 2025-26 (BRSR) | National Aluminium Company Ltd |  | 2 | public-disclosure | 0 |
| niti-ethanol-roadmap-2021 | Roadmap for Ethanol Blending in India 2020-25 | NITI Aayog / MoPNG |  | 1 | public-gov-publication | 0 |
| ntpc-brsr-2025-26 | NTPC Ltd Business Responsibility and Sustainability Report FY 2025-26 (NSE filing 04 Aug 2026) | NTPC Ltd |  | 2 | public-disclosure | 0 |
| pib-cafe-notified-2026 | New Corporate Average Fuel Economy (CAFE) norms notified (press release, 30 Sep 2026) | Press Information Bureau, Ministry of Power |  | 1 | public-gov-publication | 0 |
| pib-gst-2-0-autos-2025 | GST rate rationalisation for automobiles (GST 2.0) from 22 September 2025 | Press Information Bureau (Ministry of Road Transport & Highways) |  | 1 | public-gov-publication | 0 |
| ppac-ready-reckoner-2025-26 | PPAC Ready Reckoner FY 2025-26 (Tables 3.4 3.7 6.10 6.10A) | Petroleum Planning & Analysis Cell |  | 1 | public-gov-publication | 0 |
| rbi-handbook-t135-2024 | Handbook of Statistics on Indian Economy: Table 135 exchange rate of the rupee (calendar-year average) | Reserve Bank of India |  | 1 | public-gov-publication | 0 |
| sona-comstar-ar-2025-26 | Sona BLW Precision Forgings Ltd (Sona Comstar) Annual Report 2025-26 (BRSR) | Sona BLW Precision Forgings Ltd |  | 2 | public-disclosure | 0 |
| synthetic-day1 | Synthetic toy system for Day 1 pipeline test | BharatLCA-Auto team |  | 3 | CC-BY-4.0 | 0 |
| tata-steel-brsr-2025-26 | Tata Steel Ltd Business Responsibility and Sustainability Report FY 2025-26 | Tata Steel Ltd |  | 2 | public-disclosure | 0 |
| tata-steel-iar-2025-26 | Tata Steel Ltd Integrated Report and Annual Accounts 2025-26 (BRSR) | Tata Steel Ltd |  | 2 | public-disclosure | 0 |
| teri-nonurban-road-2024 | Baseline Study for Non-Urban Road Transport (2024) | The Energy and Resources Institute (TERI) |  | 2 | citation-only | 0 |
| tml-tigor-ev-owner-manual-2024 | Tata Tigor.ev Owner's Manual (Rev04 Mar 2024) technical information | Tata Motors Ltd |  | 2 | public-disclosure | 0 |
| uno-minda-iar-2025-26 | Uno Minda Ltd Integrated Annual Report 2025-26 (BRSR) | Uno Minda Ltd |  | 2 | public-disclosure | 0 |
| vedanta-iar-2025-26 | Vedanta Ltd Integrated Report and Annual Accounts 2025-26 (BRSR) | Vedanta Ltd |  | 2 | public-disclosure | 0 |
| vehicle-prices-mumbai-2026-12 | Ex-showroom prices of the CS-A cars in Mumbai (maker price pages and team survey) | BharatLCA-Auto team |  | 3 | citation-only | 0 |
| wri-e-auto-guidebook | Enabling the Shift to Electric Auto-Rickshaws (e-auto guidebook) | WRI India |  | 2 | citation-only | 0 |

## 8 Provenance and sign-off

Every exchange value points to one provenance record. Sign-off = a named reviewer approved all values of a source on the Provenance page; it is stored in `data/signoffs.csv` with a fingerprint of the values and re-applied at seed time only while the fingerprint matches (assumption A-PV-02). The automatic check `python -m ingestion.provenance_check` (A-PV-01) compares each value with its template and looks for its numbers on the cited page; its result is `data/processed/provenance_check.json`.

| Source | Extractor | Records | Approved | Approver |
|---|---|---|---|---|
| greet-2025-rev1 | template | 333 | 333 | Ayyam |
| mos-greening-steel-roadmap-2024 | template | 5 | 5 | Ayyam |
| lse-aluminium-india-2026 | template | 3 | 3 | Ayyam |
| msil-dzire-brochure-2024 | template | 3 | 3 | Ayyam |
| msil-integrated-report-2025-26 | template | 2 | 2 | Ayyam |
| ccts-gei-gsr739e-2025 | template | 2 | 2 | Ayyam |
| cea-general-review-2025 | template | 1 | 1 | Ayyam |
| tml-tigor-ev-brochure-2023 | template | 1 | 1 | Ayyam |
| ccts-gei-gsr25e-2026 | template | 1 | 1 | Ayyam |
| tata-motors-integrated-report-2024-25 | template | 1 | 1 | Ayyam |
| hcil-city-brochure-2026 | template | 1 | 1 | Ayyam |
| sail-brsr-2025-26 | template | 1 | 0 |  |

`sail-brsr-2025-26` has one record and no approval, so it has no sign-off row.

`data/signoffs.csv`: 11 rows; columns: source_id, reviewer, approved_at, values_approved, fingerprint, note.

## 9 Data quality scores

Each exchange carries five pedigree scores (1 best to 5 worst: reliability, completeness, temporal, geographic, technological), a basic uncertainty and the resulting geometric standard deviation (`gsd`). Rule A-INT-05: a value from a tier-3 source cannot score better than 3 on geography (synthetic data is exempt).

| Exchanges | Mean reliability | Mean completeness | Mean temporal | Mean geographic | Mean technological | Mean GSD | Max GSD |
|---|---|---|---|---|---|---|---|
| 130 | 2.82 | 2.06 | 1.90 | 4.15 | 2.83 | 1.393 | 1.420 |

| Synthetic processes | Processes | Gap-fill level | Count |
|---|---|---|---|
| 0 | 49 | 1 | 10 |
| 0 | 49 | 2 | 2 |
| 0 | 49 | 4 | 37 |

## 10 Reference tables

`impact_category`:

| id | method | name | unit |
|---|---|---|---|
| gwp100 | IPCC AR6 GWP100 | Climate change, GWP100 (total) | kg CO2e |

`cf`:

| impact_category_id | flow_id | value |
|---|---|---|
| gwp100 | co2-fossil-air | 1 |
| gwp100 | ch4-fossil-air | 29.8 |
| gwp100 | n2o-air | 273 |
| gwp100 | cf4-air | 7380 |
| gwp100 | c2f6-air | 12400 |
| gwp100 | sf6-air | 25200 |

`grid_scenario`:

| id | description | source_id |
|---|---|---|
| accelerated | Accelerated: faster RE build-out and coal retirement |  |
| planned | Planned: CEA National Electricity Plan trajectory |  |
| slow | Slow decarbonisation: CEA/NEP trajectory with delayed RE additions |  |

## 11 What is not in PostgreSQL

These are read from files at run time (see 02_data_inventory.md section 6): state grid factors by year and the 15-minute national profile (`data/processed/*.parquet`, read through DuckDB in `grid/store.py`); fuel pathway parameters (`fuels/`); EF 3.1 indicator factors (`data/processed/indicator_factors.json`); EXIOBASE multipliers and pollutant intensities (`data/processed/exiobase2024_*.csv`); vehicle prices (`data/prices/vehicle_prices_mumbai.csv`); N5 coverage (`data/n5_coverage.csv`); AI extraction runs (`curation/runs/`) and the gold set (`curation/gold/gold.csv`).
