"""Data quality: the summary of pedigree scores, sources and gap-filling, and the N4 data-gap ranking (read from
the precomputed files, A-G-08), also as a spreadsheet."""
from __future__ import annotations

import csv
import io

from fastapi import APIRouter
from fastapi.responses import Response

from api import service
from api.routers.engine import _call
from db.connect import connect

router = APIRouter()


@router.get("/quality/summary")
def quality_summary():
    with connect() as c, c.cursor() as cur:
        cur.execute("SELECT count(*), count(*) FILTER (WHERE is_synthetic) FROM process")
        n_proc, n_syn = cur.fetchone()
        cur.execute("""SELECT round((dqi_reliability + dqi_completeness + dqi_temporal + dqi_geographic
                                     + dqi_technological) / 5.0)::int AS d, count(*) FROM exchange GROUP BY d""")
        hist = {str(d): n for d, n in cur.fetchall()}
        cur.execute("SELECT count(*) FROM exchange")
        n_ex = cur.fetchone()[0]
        cur.execute("""SELECT s.tier, count(*) FROM exchange e JOIN provenance pv ON pv.id = e.provenance_id
                       JOIN source s ON s.id = pv.source_id GROUP BY s.tier""")
        tiers = {str(t): n for t, n in cur.fetchall()}
        cur.execute("SELECT gapfill_level, count(*) FROM process GROUP BY gapfill_level")
        gap = {str(g): n for g, n in cur.fetchall()}
    return {"n_processes": n_proc, "n_exchanges": n_ex, "dqi_histogram": hist, "by_tier": tiers,
            "by_gapfill_level": gap, "synthetic_count": n_syn}


@router.get("/quality/gaps")
def quality_gaps(case_study: str = "CS-A", top: int = 10):
    return _call(service.gaps, case_study, top)


@router.get("/quality/gaps.csv")
def quality_gaps_csv(case_study: str = "CS-A", top: int = 10):
    """N4 for ICAT: the ranked data-collection list as a spreadsheet (Eq. 2 with what to collect and where)."""
    rows = _call(service.gaps, case_study, top)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["rank", "parameter", "priority", "sobol_total", "mean_pedigree", "cost_class", "what_to_collect"])
    for r in rows:
        w.writerow([r["rank"], r["parameter"], f"{r['priority']:.4f}", f"{r['sobol_total']:.4f}", f"{r['dqi']:.2f}",
                    r["cost_class"], r.get("suggested_source", "")])
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="data_gaps_{case_study}.csv"'})
