"""Read the data store into an engine System (Data store -> Computation layer)."""
from __future__ import annotations

import math

import psycopg

from engine.lca import Exchange, Process, System


def load_system(conn: psycopg.Connection, statuses: tuple[str, ...] = ("draft", "approved", "released")) -> System:
    cur = conn.cursor()
    cur.execute(
        """SELECT id, reference_flow, reference_amount, is_synthetic, state_code, gapfill_level, year
           FROM process WHERE status = ANY(%s)""",
        (list(statuses),))
    processes = [Process(id=r[0], reference_flow=r[1], reference_amount=r[2], is_synthetic=r[3], state_code=r[4],
                         gapfill_level=r[5], year=r[6])
                 for r in cur.fetchall()]
    ids = [p.id for p in processes]
    cur.execute(
        """SELECT e.id, e.process_id, e.flow_id, e.direction, e.amount, f.kind, e.provider_process_id, e.gsd
           FROM exchange e JOIN flow f ON f.id = e.flow_id WHERE e.process_id = ANY(%s) ORDER BY e.id""",
        (ids,))
    exchanges = [Exchange(id=r[0], process_id=r[1], flow_id=r[2], direction=r[3], amount=r[4], kind=r[5],
                          provider_process_id=r[6], sigma_ln=math.log(r[7]))
                 for r in cur.fetchall()]
    cur.execute("SELECT impact_category_id, flow_id, value FROM cf")
    cfs: dict[str, dict[str, float]] = {}
    for cat, flow, val in cur.fetchall():
        cfs.setdefault(cat, {})[flow] = val
    return System(processes, exchanges, cfs)
