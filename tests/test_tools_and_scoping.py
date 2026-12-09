import json
from datetime import date

from app.store import MemoryActionStore
from app.tools import NOT_FOUND, SupportContext, build_tools


def ctx_for(db, cid):
    return SupportContext(cid, db.customer(cid)["tier"], db, MemoryActionStore(), date(2026, 12, 1))


def tool(tools, name):
    return next(t for group in tools.values() for t in group if t.tool_name == name)


def test_cannot_read_another_customers_order(db):
    other = db.orders_for("C1002")[0]["order_id"]
    tools = build_tools(ctx_for(db, "C1001"))
    for name in ["get_order_details", "track_shipment"]:
        assert tool(tools, name)(order_id=other) == NOT_FOUND
    assert tool(tools, "check_return_eligibility")(order_id=other, reason="defective") == NOT_FOUND
    assert tool(tools, "cancel_order")(order_id=other, customer_confirmed=True) == NOT_FOUND


def test_customer_id_is_not_a_tool_parameter(db):
    tools = build_tools(ctx_for(db, "C1001"))
    for group in tools.values():
        for t in group:
            assert "customer_id" not in json.dumps(t.tool_spec["inputSchema"])


def _eligible_delivered_order(db):
    for i in range(1, 41):
        cid = f"C{1000 + i}"
        for o in db.orders_for(cid, 10):
            if o["status"] == "delivered":
                full = db.order(cid, o["order_id"])
                if full["shipment"]["delivered_on"] >= "2026-11-20" and not any(it["final_sale"] for it in full["items"]):
                    return cid, o["order_id"]
    raise AssertionError("no eligible order in seed data")


def test_create_return_needs_confirmation_and_is_idempotent(db):
    cid, oid = _eligible_delivered_order(db)
    ctx = ctx_for(db, cid)
    tools = build_tools(ctx)
    create = tool(tools, "create_return")
    first = json.loads(create(order_id=oid, reason="changed_mind", customer_confirmed=False))
    assert first["created"] is False and first["needs_confirmation"]
    assert ctx.actions.for_order(cid, oid) == []
    second = json.loads(create(order_id=oid, reason="changed_mind", customer_confirmed=True))
    assert second["created"] is True
    third = json.loads(create(order_id=oid, reason="changed_mind", customer_confirmed=True))
    assert third["created"] is False and "already_open" in third
    assert len(ctx.actions.for_order(cid, oid)) == 1


def test_store_is_read_only(db):
    import sqlite3
    import pytest
    with pytest.raises(sqlite3.OperationalError):
        db._con.execute("DELETE FROM orders")
