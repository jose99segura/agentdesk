"""Keeping a public demo alive, tidy and affordable.

- A trickle of simulated customers, so the live dashboard has something to show.
- Proposals nobody decides expire: closed, audited, and nothing is executed.
- Old simulated tickets are pruned.
- Daily caps on what visitors can trigger, counted in the database. The dashboard's per-visitor
  limit lives in one instance's memory and the n8n webhook does not pass through it, so this is
  the limit that bounds the bill.
"""

import random

from fastapi import HTTPException
from psycopg import Connection
from psycopg.types.json import Jsonb

SIMULATED = "sim-"
# Tickets per tick of the scheduler: uneven on purpose, 1.1 on average.
BURST_WEIGHTS = {0: 30, 1: 40, 2: 20, 3: 10}


def burst(rng: random.Random) -> int:
    return rng.choices(list(BURST_WEIGHTS), weights=list(BURST_WEIGHTS.values()))[0]


def expire_proposals(conn: Connection, hours: int) -> int:
    """Close proposals left undecided for `hours`; 0 keeps them forever. Executes nothing."""
    if hours <= 0:
        return 0
    with conn.transaction():
        rows = conn.execute(
            """update proposals set status = 'expired', decided_by = 'nobody (expired)',
                 decided_at = now()
               where status = 'pending' and created_at < now() - make_interval(hours => %s)
               returning id, ticket_id, kind""",
            (hours,),
        ).fetchall()
        for r in rows:
            conn.execute(
                "insert into audit_log (actor, action, subject, detail) values (%s, %s, %s, %s)",
                ("system:expiry", "expired", str(r["id"]),
                 Jsonb({"ticket_id": str(r["ticket_id"]), "kind": r["kind"], "after_hours": hours})),
            )
        if rows:
            # The customer never got an answer: the ticket is not resolved, it needs a person.
            conn.execute(
                """update tickets t set status = 'needs_human'
                   where t.id = any(%s) and t.status = 'awaiting_approval'
                     and not exists (select 1 from proposals p
                                     where p.ticket_id = t.id and p.status = 'pending')""",
                ([r["ticket_id"] for r in rows],),
            )
    return len(rows)


def prune(conn: Connection, keep_days: int) -> int:
    return conn.execute("select prune_simulated_traffic(%s) as n", (keep_days,)).fetchone()["n"]


def check_ticket_cap(conn: Connection, cap: int) -> None:
    """Refuse a new visitor ticket past the daily cap; 0 means no cap."""
    if cap <= 0:
        return
    n = conn.execute(
        """select count(*) as n from tickets
           where created_at > now() - interval '24 hours' and external_id not like 'sim-%'"""
    ).fetchone()["n"]
    if n >= cap:
        raise HTTPException(status_code=429, detail="the demo has reached its daily message limit")


def check_voice_cap(conn: Connection, cap: int) -> None:
    if cap <= 0:
        return
    n = conn.execute(
        """select count(*) as n from audit_log
           where action = 'voice_session' and at > now() - interval '24 hours'"""
    ).fetchone()["n"]
    if n >= cap:
        raise HTTPException(status_code=429, detail="the demo has reached its daily call limit")
