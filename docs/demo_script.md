# BharatLCA-Auto: Grand Finale demo script (10 minutes)

The demo the Round 1 PDF promises (§6.3): pick a car and state and switch states live; move the purchase year and
charging time and watch the break-even point update; trace a value to its source page and approver; replay a
recorded AI extraction run with its failed checks; show ICAT's top-3 data gaps; and export an openLCA package.

Numbers below were read from the live model on 14 Dec 2026 (Monte Carlo medians, so they can move by a few hundred km
between runs). Re-read them on the demo laptop after the last data change and correct this page.

## Before the demo

| When | What | Who |
|---|---|---|
| Before the day | Load `dist/bharatlca-auto-offline.tar.gz` on the demo laptop: `docker load -i ...`. Set `BHARATLCA_DEMO_ADMIN_EMAIL` and `BHARATLCA_DEMO_ADMIN_PASSWORD` in the shell (or an `.env` file next to the compose file), then `docker compose -f docker-compose.offline.yml up -d`; open http://localhost:8080. Wait for "warm-up done" in `docker compose -f docker-compose.offline.yml logs app` (about a minute) | Presenter |
| Before the day | If you did not set the two variables, make the presenter account once: `docker compose -f docker-compose.offline.yml exec app python -m api.auth create-admin --email demo@bharatlca.local --name Presenter` (type the password, then Enter). The Review queue is for admins only; a guest sees "Admins only" there | Presenter |
| Morning of | Sign in once, offline: **Sign in** with the presenter account (not Google: it needs a network). The session lasts 14 days, so the sign-in survives the demo. Use "Continue as a guest" only as a fallback: Compare, Provenance, Data quality and About work as a guest, the Review queue does not | Presenter |
| Morning of | Wi-Fi off. Open the tabs below in order, each already loaded once | Presenter |
| Morning of | Plug in the charger and run `caffeinate -d` in a Terminal (or set the display never to sleep), so the laptop cannot sleep mid-demo | Presenter |
| Morning of | Backup video on the laptop desktop and on a USB stick | Presenter |

### Presenting from a Linux laptop

The bundle is built for 64-bit Intel/AMD (x86_64) Linux; check with `uname -m`. It needs Docker Engine with the
compose plugin (`docker compose version`) and about 3 GB of free disk.

1. Copy `dist/bharatlca-auto-offline.tar.gz` and `dist/docker-compose.offline.yml` to one folder on the laptop
   (USB stick; the archive is about 800 MB).
2. In that folder, make a file named `.env` with two lines, your own presenter email and a password of 8 or more
   characters: `BHARATLCA_DEMO_ADMIN_EMAIL=...` and `BHARATLCA_DEMO_ADMIN_PASSWORD=...`.
3. `docker load -i bharatlca-auto-offline.tar.gz` (a few minutes), then
   `docker compose -f docker-compose.offline.yml up -d`. Put `sudo` in front if your user is not in the `docker`
   group.
4. `docker compose -f docker-compose.offline.yml logs app` until it prints `review queue: 247 values waiting for
   review`, `presenter account ...: ready` and `warm-up done`.
5. Open http://localhost:8080 and sign in with the presenter email and password.
6. Keep the laptop awake: switch off automatic suspend and screen blanking in the power settings (`caffeinate` is
   macOS only), and plug in the charger.

To start again from a clean database: `docker compose -f docker-compose.offline.yml down -v`, then `up -d`.
With a network, the hosted site https://bharatlca-auto-ev-infra.vercel.app is the fallback.

Tabs (all under the Calculator): `/tools/compare`, `/tools/map`, `/tools/provenance`, `/tools/review`, `/tools/quality`, `/tools/about`, and `/tools/compare?case=e-3W` (spare, for questions). The first start of the offline image puts the recorded AI runs in the review queue, so the Waiting list has values to open. Open them while signed in, so no tab stops at the sign-in page.

## Run of show

Ten minutes: one to open, seven of live demonstration, two on the roadmap. Steps marked *optional* go first if the
slot is shorter. The organisers ask for three things: a live demonstration that addresses the Expected Deliverables,
a brief account of how the solution builds on the Round 1 roadmap, and a question session.

| Time | Page | Do | Say (and what the audience should see) |
|---|---|---|---|
| 0:00–0:45 | Landing | Open the landing page | India has no open, India-specific vehicle LCA database, so studies borrow European or US data. Ours uses Indian data first, traces every number to a page and a person, and shows its uncertainty. Everything you will see is live. |
| 0:45–1:45 | Compare | Case: compact cars. State **Maharashtra**, purchase year **2026**, charging **At home, at night**, grid **Planned** | Four powertrains of one compact car, 15 years and 1.5 lakh km. Each line starts at what it takes to build the car; the bands are where 9 runs in 10 fall. BEV against petrol: **break-even ≈ 88,000 km**. |
| 1:45–2:45 | Compare | Switch state to **Jharkhand**, then **Himachal Pradesh** | Same car, other grid. Jharkhand (coal): break-even ≈ **139,000 km**, the BEV is lower in only ~21 % of runs. Himachal (hydro): ≈ **19,000 km**. "Which car is greener" depends on the state. |
| 2:45–3:30 | Compare | Back to Maharashtra. Charging → **Workplace, solar noon**; then purchase year → **2030** | Solar-noon charging: break-even falls from ≈ 88,000 to ≈ **46,000 km**. Buying in 2030, night charging: ≈ **57,000 km**; with solar-noon charging ≈ **35,000 km**. The "In plain words" box is written by fixed rules from the same result, no AI. |
| 3:30–4:00 | State map | *Optional.* Show "Chance an electric car is lower" | The same comparison for every state at once. |
| 4:00–5:00 | Provenance | Search **steel**, open *Crude steel, BF-BOF route, India average, FY 2023-24*, click the CO2 value | 2,400 kg CO2 per tonne, from the Ministry of Steel *Greening the Steel Sector* roadmap (2024), **page 52**, pedigree score, uncertainty, and the person who approved it. Every value opens like this. |
| 5:00–5:45 | Review queue | Runs table → Maruti Suzuki FY 2025-26 (gemini) → **Replay** | The AI reads BRSR disclosures: only the Principle 6 pages, one call per table. Replay shows the recorded run: 10 values, 8 pass. The 2 GHG intensities **fail the verbatim-span check**: the model's quote is not on the page. |
| 5:45–6:45 | Review queue | **Open** one waiting value. Point at the reasons, the checks and the five scores. With a network and an AI key, ask one question in the question box | Written rules suggest a decision and five quality scores and say why. A reviewer who disagrees can question it; the assistant answers from this value's record and says whether the reviewer is right. Nothing enters the database until a person approves it here and a second person approves it again. |
| 6:45–7:15 | Add data (templates) | *Optional.* Show the five steps and the supplier vault | A dataset joins in five logged steps without a change to the code. A supplier can contribute confidentially: only an average of five or more companies is published. |
| 7:15–8:00 | Data quality | "What to collect next", compact car | The top three gaps for ICAT, ranked by Sobol sensitivity × data quality ÷ cost: **1. CNG supply chain**, **2. petrol refining and crude supply**, **3. real-world energy use**. |
| 8:00–8:30 | About, Database | Click **Database for openLCA 2.x**; open the Database area for a moment | The whole database downloads as a JSON-LD package for the free openLCA and is open to browse and query. Release v1.0.3 has a Zenodo DOI. Methodology, the numbered assumptions and the validation report are in Docs. |
| 8:30–9:45 | Slide | Roadmap walkthrough | Everything in the Round 1 plan is built, including the stretch items (N5, N8, N9, CS-C, e-3W). Added beyond the plan: the database explorer, accounts and roles, assisted review, a hosted site, steel makers from disclosures. Short of the plan: the gold set (182 values, one labeller; target 300, double-labelled) and the second review of the AI-read values, in progress. Next: two- and three-wheelers and buses (P1), ICAT hosting (P2), other sectors (P3). |
| 9:45–10:00 | — | Close | Open data, open code, runs offline, and every number shows where it came from. |

The question box needs a network and `GEMINI_API_KEY`. On the offline laptop it says the assistant is not available:
show the reasons and checks on the card, and run the question on the hosted site if the key is set there.

## If something goes wrong

- A page asks you to sign in: the session ended or the browser was reset. Sign in again with the presenter account;
  the warmed results are kept by the server, not by the tab.
- A page is slow or blank: reload it once; the API keeps the warmed results. If it still fails, switch to the
  backup video at the same minute.
- Compare takes a few seconds after each change (1,000 Monte Carlo runs per car). Say the line while it updates.
- No approver shown in step 3: sign-off was not done on this database. Say "approval pending" and show the page
  number. Do not approve values live.

## Likely questions

- **Why does the BEV lose in Jharkhand?** Coal-heavy consumption mix, A-N1 assumptions; see `/tools/map` for every state.
- **Only carbon?** No: Assess → "Other impacts" (the EF 3.1 indicators) shows particulate matter, acidification, water and
  minerals. E20's ethanol drives the petrol car's water use; coal power drives the BEV's acidification
  (docs/ef31_indicators.md).
- **Three-wheelers?** `/tools/compare?case=e-3W`: e-3W 82 vs CNG 147 g CO2e/km in Maharashtra (docs/cs_e3w.md).
- **How accurate is the AI?** On 182 values that a person read from 21 reports: precision 80 %, recall 100 %;
  95 % precision for values that pass the automatic checks. Single-labelled and below the 300-value target, and we
  say so (validation report §3).
- **Licensed data?** None redistributed: GREET, EF 3.1, CEA and Indian public reports only.
