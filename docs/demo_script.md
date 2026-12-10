# BharatLCA-Auto: Grand Finale demo script (8 minutes)

The demo the Round 1 PDF promises (§6.3): pick a car and state and switch states live; move the purchase year and
charging time and watch the break-even point update; trace a value to its source page and approver; replay a
recorded AI extraction run with its failed checks; show ICAT's top-3 data gaps; and export an openLCA package.

Numbers below are from the build of 9 Dec 2026 (Monte Carlo medians, so they can move by a few hundred km between
runs). Re-read them on the demo laptop after the last data change and correct this page.

## Before the demo

| When | What | Who |
|---|---|---|
| Before 12 Dec | Load `dist/bharatlca-auto-offline.tar.gz` on the demo laptop: `docker load -i ...`, then `docker compose -f docker-compose.offline.yml up -d`; open http://localhost:8080. Wait ~20 s for the warm-up | Presenter |
| Morning of | Wi-Fi off. Open the six tabs below in order, each already loaded once | Presenter |
| Morning of | Plug in the charger and run `caffeinate -d` in a Terminal (or set the display never to sleep), so the laptop cannot sleep mid-demo | Presenter |
| Morning of | Backup video on the laptop desktop and on a USB stick | Presenter |

Tabs: `/compare`, `/provenance`, `/review`, `/quality`, `/about`, and `/compare?case=e-3W` (spare, for questions).

## Run of show

| Time | Page | Do | Say (and what the audience should see) |
|---|---|---|---|
| 0:00–0:45 | — | Title slide | India has no open, India-specific vehicle LCA database. Ours uses Indian data first, keeps every value traceable, and shows its uncertainty. |
| 0:45–2:30 | Compare | Case: compact cars. State **Maharashtra**, purchase year **2026**, charging **Home, night**, grid **planned** | Four powertrains of one compact car, 15 years and 1.5 lakh km. The bands are 90 % Monte Carlo intervals. Read the BEV vs petrol row: **break-even ≈ 88,000 km**, BEV lower in 100 % of paired runs. |
| | | Switch state to **Jharkhand**, then **Himachal Pradesh** | Same car, other grid. Jharkhand (coal): break-even ≈ **139,000 km**, the BEV is lower in only ~21 % of runs. Himachal (hydro): ≈ **19,000 km**. "Which car is greener" depends on the state. |
| 2:30–3:30 | Compare | Back to Maharashtra. Charging → **Workplace, solar noon**; then purchase year → **2030** | Charging at solar noon instead of night: break-even falls from ≈ 88,000 to ≈ **46,000 km**. Buying in 2030 on the planned grid, night charging: ≈ **57,000 km**; with solar-noon charging ≈ **35,000 km**. Read the "In plain language" box: the insight generator writes it from the same result. |
| 3:30–4:45 | Provenance | Search **steel**, open *Crude steel, BF-BOF route, India average, FY 2023-24*, click the CO2 value | 2,400 kg CO2 per tonne, from the Ministry of Steel *Greening the Steel Sector* roadmap (2024), **page 52**, pedigree score, uncertainty, and the person who approved it. Every value in the database opens like this. |
| 4:45–6:00 | Review queue | Runs table → Maruti Suzuki FY 2025-26 (gemini) → **Replay** | The AI reads BRSR disclosures. It sees only the Principle 6 pages, one call per table. Replay shows the recorded run: 10 values, 8 pass. The 2 GHG intensities **fail the verbatim-span check**: the model's quote does not appear on the page. Nothing enters the database without passing the checks and a human approval. |
| 6:00–7:00 | Data quality | Top gaps chart, case CS-A | The top three gaps for ICAT, ranked by Sobol sensitivity × data quality ÷ cost: **1. CNG supply chain** (GAIL/ONGC BRSR, PNGRB data), **2. petrol refining and crude supply** (IOCL, BPCL, HPCL BRSR; PPAC), **3. real-world energy use** (an on-road campaign by climate zone). |
| 7:00–7:40 | About | Click **Database for openLCA 2.x** | Downloads a JSON-LD package: 53 processes and 53 flows with EF 3.1 elementary-flow UUIDs. It imports into the free openLCA. Release v1.0.1 has a Zenodo DOI. |
| 7:40–8:00 | — | Close | Open data, open code, runs offline: this laptop has no network. Next: two-wheelers, three-wheelers and buses (scalability roadmap). |

## If something goes wrong

- A page is slow or blank: reload it once; the API keeps the warmed results. If it still fails, switch to the
  backup video at the same minute.
- Compare takes a few seconds after each change (1,000 Monte Carlo runs per car). Say the line while it updates.
- No approver shown in step 3: sign-off was not done on this database. Say "approval pending" and show the page
  number. Do not approve values live.

## Likely questions

- **Why does the BEV lose in Jharkhand?** Coal-heavy consumption mix, A-N1 assumptions; see `/map` for every state.
- **Only carbon?** No: Assess → "Other impacts (EF 3.1)" shows particulate matter, acidification, water and
  minerals. E20's ethanol drives the petrol car's water use; coal power drives the BEV's acidification
  (docs/ef31_indicators.md).
- **Three-wheelers?** `/compare?case=e-3W`: e-3W 82 vs CNG 147 g CO2e/km in Maharashtra (docs/cs_e3w.md).
- **How accurate is the AI?** On 182 values that a person read from 21 reports: precision 80 %, recall 100 %;
  95 % precision for values that pass the automatic checks. Single-labelled and below the 300-value target, and we
  say so (validation report §3).
- **Licensed data?** None redistributed: GREET, EF 3.1, CEA and Indian public reports only.
