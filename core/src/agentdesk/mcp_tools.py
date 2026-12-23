"""What the MCP server can do. Plain functions over a `desk_mcp` connection: all reads.

Store lookups are bound to a ticket, like the agents' own tools: the customer is always the
ticket's sender, never an argument the calling model chooses.
"""

import json
import uuid

from psycopg import Connection

from .agents.schemas import ProposedRefund, Resolution
from .gateway import TOOLS, NoArgs, OrderArgs
from .guards import check_resolution, ticket_flags

MAX_ROWS = 50
TICKET_STATUSES = ("new", "triaged", "awaiting_approval", "resolved", "needs_human", "failed")


def _json(value):
    """UUIDs, timestamps and decimals as strings, so every result is plain JSON."""
    return json.loads(json.dumps(value, default=str))


def _ticket(conn: Connection, ticket_id: str) -> dict:
    try:
        uuid.UUID(ticket_id)
    except ValueError:
        raise ValueError("ticket_id must be a UUID, as returned by list_tickets") from None
    row = conn.execute("select * from tickets where id = %s", (ticket_id,)).fetchone()
    if row is None:
        raise ValueError("ticket not found")
    return row


def queue_status(conn: Connection) -> dict:
    return _json(conn.execute("select * from dashboard_kpis").fetchone())


def list_tickets(conn: Connection, status: str | None = None, limit: int = 20) -> dict:
    if status is not None and status not in TICKET_STATUSES:
        raise ValueError(f"status must be one of: {', '.join(TICKET_STATUSES)}")
    rows = conn.execute(
        """select id, channel, subject, status::text, intent, urgency, language, created_at
           from tickets where %(status)s::text is null or status::text = %(status)s
           order by created_at desc limit %(limit)s""",
        {"status": status, "limit": max(1, min(limit, MAX_ROWS))},
    ).fetchall()
    return _json({"tickets": rows})


def get_ticket(conn: Connection, ticket_id: str) -> dict:
    ticket = _ticket(conn, ticket_id)
    runs = conn.execute(
        """select id, agent_id, status::text, provider, model, latency_ms, cost_usd, error_kind,
                  trace_url, started_at
           from runs where ticket_id = %s and eval_run_id is null order by started_at""",
        (ticket_id,),
    ).fetchall()
    for run in runs:
        run["steps"] = conn.execute(
            "select seq, kind, name, status, latency_ms from run_steps where run_id = %s order by seq",
            (run["id"],),
        ).fetchall()
    proposals = conn.execute(
        """select id, kind, tier, status::text, payload, flags, decided_by, decided_at
           from proposals where ticket_id = %s order by created_at""",
        (ticket_id,),
    ).fetchall()
    return _json({"ticket": ticket, "ticket_flags": ticket_flags(ticket["body"]),
                  "runs": runs, "proposals": proposals})


def list_pending_proposals(conn: Connection, limit: int = 20) -> dict:
    rows = conn.execute(
        """select p.id, p.ticket_id, p.kind, p.tier, p.flags, p.payload, p.created_at, t.subject
           from proposals p join tickets t on t.id = p.ticket_id
           where p.status = 'pending' order by p.created_at limit %s""",
        (max(1, min(limit, MAX_ROWS)),),
    ).fetchall()
    return _json({"proposals": rows})


def list_orders(conn: Connection, ticket_id: str) -> dict:
    email = _ticket(conn, ticket_id)["customer_email"]
    return _json(TOOLS["list_orders"].fn(conn, email, NoArgs()))


def get_order(conn: Connection, ticket_id: str, order_id: str) -> dict:
    email = _ticket(conn, ticket_id)["customer_email"]
    return _json(TOOLS["get_order"].fn(conn, email, OrderArgs(order_id=order_id)))


def check_refund(conn: Connection, ticket_id: str, order_id: str, amount_cents: int) -> dict:
    """Dry run of the refund guard. Nothing is proposed or stored."""
    email = _ticket(conn, ticket_id)["customer_email"]
    draft = Resolution(
        reply="Dry run of the refund guard.",
        refund=ProposedRefund(order_id=order_id.strip().upper(), amount_cents=amount_cents,
                              reason="dry run"),
        summary="dry run",
    )
    blocked = check_resolution(conn, email, draft, {}).blocked
    return {"allowed": not blocked, "blocked_by": blocked,
            "note": "dry run only: a refund still needs a proposal and a person's approval"}
