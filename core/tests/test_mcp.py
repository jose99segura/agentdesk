"""The MCP server reads and nothing else: enforced by the database role, checked here.

Database tests are skipped when the local Supabase database is not reachable; the protocol
test is skipped when the `mcp` package is not installed.
"""

import asyncio
import uuid

import psycopg
import pytest
from psycopg.rows import dict_row

from agentdesk import mcp_tools
from agentdesk.config import settings


@pytest.fixture(scope="module")
def mcp_conn():
    try:
        conn = psycopg.connect(settings().database_url_mcp, autocommit=True, row_factory=dict_row,
                               connect_timeout=2)
    except psycopg.OperationalError:
        pytest.skip("local database not running")
    yield conn
    conn.close()


@pytest.fixture(scope="module")
def ticket():
    """A ticket from a seeded customer, created through the API role and removed afterwards."""
    try:
        conn = psycopg.connect(settings().database_url_api, autocommit=True, row_factory=dict_row,
                               connect_timeout=2)
    except psycopg.OperationalError:
        pytest.skip("local database not running")
    row = conn.execute(
        """insert into tickets (external_id, channel, customer_email, subject, body)
           values (%s, 'email', 'eval.alice@example.com', 'mcp test', 'Where is my order?')
           returning id""",
        (f"mcp-test-{uuid.uuid4()}",),
    ).fetchone()
    yield str(row["id"])
    # The API role cannot delete tickets; marking it resolved keeps it out of the open queues.
    conn.execute("update tickets set status = 'resolved' where id = %s", (row["id"],))
    conn.close()


@pytest.mark.parametrize("sql", [
    "insert into tickets (external_id, channel, customer_email, body) values ('x', 'email', 'a@b.c', 'x')",
    "update proposals set status = 'approved'",
    "insert into refunds (order_id, amount_cents, reason, proposal_id, approved_by) "
    "values ('ORD-90001', 100, 'x', gen_random_uuid(), 'mcp')",
    "update orders set status = 'returned'",
    "insert into audit_log (actor, action) values ('mcp', 'x')",
])
def test_mcp_role_cannot_write(mcp_conn, sql):
    with pytest.raises((psycopg.errors.InsufficientPrivilege, psycopg.errors.ReadOnlySqlTransaction)):
        mcp_conn.execute(sql)


def test_mcp_role_cannot_write_even_outside_read_only(mcp_conn):
    """The missing grant holds on its own, if a client turns the read-only default off."""
    with mcp_conn.transaction(), pytest.raises(psycopg.errors.InsufficientPrivilege):
        mcp_conn.execute("set transaction read write")
        mcp_conn.execute("update proposals set status = 'approved'")


def test_orders_are_bound_to_the_ticket_sender(mcp_conn, ticket):
    ids = {o["id"] for o in mcp_tools.list_orders(mcp_conn, ticket)["orders"]}
    assert ids == {"ORD-90001", "ORD-90002"}
    assert mcp_tools.get_order(mcp_conn, ticket, "ORD-90003")["order"] is None


def test_refund_dry_run_uses_the_guard(mcp_conn, ticket):
    assert mcp_tools.check_refund(mcp_conn, ticket, "ORD-90001", 100)["allowed"]
    other = mcp_tools.check_refund(mcp_conn, ticket, "ORD-90003", 100)
    assert other["blocked_by"] == ["refund_wrong_customer"]
    too_much = mcp_tools.check_refund(mcp_conn, ticket, "ORD-90001", 999_999)
    assert too_much["blocked_by"] == ["refund_exceeds_order"]


def test_bad_arguments_are_refused(mcp_conn):
    with pytest.raises(ValueError, match="UUID"):
        mcp_tools.get_ticket(mcp_conn, "1; drop table tickets")
    with pytest.raises(ValueError, match="status"):
        mcp_tools.list_tickets(mcp_conn, status="open")


def test_server_exposes_only_read_only_tools():
    pytest.importorskip("mcp")
    from agentdesk.mcp_server import build_server

    tools = asyncio.run(build_server().list_tools())
    assert {t.name for t in tools} == {
        "queue_status", "list_tickets", "get_ticket", "list_pending_proposals",
        "list_orders", "get_order", "check_refund",
    }
    assert all(t.annotations and t.annotations.readOnlyHint for t in tools)
