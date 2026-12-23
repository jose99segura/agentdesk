"""Daily simulated traffic: it expires, it is pruned, it is capped, and it never pings anyone.

Database tests roll back; they are skipped when the local database is not running.
"""

import json
import uuid

import psycopg
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from psycopg.rows import dict_row
from test_telegram import FakeBot, service

from agentdesk import cloud, demo
from agentdesk.approvals import decide
from agentdesk.config import settings


@pytest.fixture
def conn():
    try:
        c = psycopg.connect(settings().database_url_api, autocommit=True, row_factory=dict_row,
                            connect_timeout=2)
    except psycopg.OperationalError:
        pytest.skip("local database not running")
    with c.transaction(force_rollback=True):
        yield c
    c.close()


def ticket(conn, prefix="sim-", days_old=0, status="awaiting_approval"):
    return conn.execute(
        """insert into tickets (external_id, channel, customer_email, body, status, created_at)
           values (%s, 'chat', 'someone@example.com', 'hi', %s, now() - make_interval(days => %s))
           returning id""",
        (f"{prefix}{uuid.uuid4()}", status, days_old),
    ).fetchone()["id"]


def proposal(conn, ticket_id, days_old=0, status="pending"):
    # Runs belong to the agent role, so borrow one; never a simulated ticket's, which prune may delete.
    run = conn.execute(
        """select r.id from runs r left join tickets t on t.id = r.ticket_id
           where t.id is null or t.external_id not like 'sim-%' limit 1"""
    ).fetchone()
    if run is None:
        pytest.skip("needs at least one run in the local database")
    return conn.execute(
        """insert into proposals (ticket_id, run_id, kind, tier, payload, status, created_at)
           values (%s, %s, 'send_reply', 2, %s::jsonb, %s, now() - make_interval(days => %s))
           returning id""",
        (ticket_id, run["id"], json.dumps({"body": "hello"}), status, days_old),
    ).fetchone()["id"]


def status_of(conn, table, row_id):
    row = conn.execute(f"select status::text from {table} where id = %s", (row_id,)).fetchone()
    return row and row["status"]


def test_an_undecided_proposal_expires_without_executing(conn):
    old_t, new_t = ticket(conn, days_old=3), ticket(conn)
    old, new = proposal(conn, old_t, days_old=3), proposal(conn, new_t)
    assert demo.expire_proposals(conn, 24) >= 1
    assert status_of(conn, "proposals", old) == "expired" and status_of(conn, "proposals", new) == "pending"
    assert status_of(conn, "tickets", old_t) == "needs_human"
    assert decide(conn, str(old), True, "late")["already_decided"] is True
    sent = conn.execute("select count(*) as n from outbound_messages where ticket_id = %s", (old_t,))
    assert sent.fetchone()["n"] == 0


def test_expiry_is_off_by_default(conn):
    pid = proposal(conn, ticket(conn, days_old=300), days_old=300)
    assert demo.expire_proposals(conn, 0) == 0
    assert status_of(conn, "proposals", pid) == "pending"


def test_prune_drops_only_old_simulated_tickets_nobody_approved(conn):
    gone, recent = ticket(conn, days_old=40), ticket(conn, days_old=5)
    visitor, approved = ticket(conn, "shop-", days_old=40), ticket(conn, days_old=40)
    proposal(conn, gone, status="expired")
    proposal(conn, approved, status="executed")
    demo.prune(conn, 30)
    assert status_of(conn, "tickets", gone) is None
    for kept in (recent, visitor, approved):
        assert status_of(conn, "tickets", kept)


def test_the_api_role_cannot_delete_tickets_itself(conn):
    with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
        conn.execute("delete from tickets")


def test_daily_cap_counts_visitors_and_ignores_simulated_tickets(conn):
    n = conn.execute("""select count(*) as n from tickets
                        where created_at > now() - interval '24 hours' and external_id not like 'sim-%'"""
                     ).fetchone()["n"]
    ticket(conn, "sim-")
    demo.check_ticket_cap(conn, n + 1)
    ticket(conn, "n8n-")
    with pytest.raises(HTTPException) as exc:
        demo.check_ticket_cap(conn, n + 1)
    assert exc.value.status_code == 429
    demo.check_ticket_cap(conn, 0)  # 0 = no cap


def test_simulated_proposals_never_reach_telegram(conn):
    conn.execute("update proposals set notified_at = now() where notified_at is null")
    proposal(conn, ticket(conn, "sim-"))
    bot = FakeBot()
    service(bot).announce(conn)
    service(bot, cards_per_hour=0).announce(conn)
    assert bot.sent() == []


def test_traffic_tick_files_simulated_tickets_and_drains(monkeypatch, conn):
    filed = []

    class FakeWorker:
        def drain(self, *_):
            return len(filed)

    monkeypatch.setattr(cloud, "worker", FakeWorker)
    monkeypatch.setattr(demo, "burst", lambda rng: 2)
    monkeypatch.setattr("agentdesk.api.create_ticket", filed.append)
    monkeypatch.setattr(demo, "prune", lambda *_: 0)
    assert TestClient(cloud.app).post("/traffic").json() == {"created": 2, "processed": 2, "pruned": 0}
    assert all(t.external_id.startswith("sim-") and not t.customer_email.startswith("eval.") for t in filed)
