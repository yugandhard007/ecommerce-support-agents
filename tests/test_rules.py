from datetime import date

from app import rules

TODAY = date(2026, 12, 1)


def order(status="delivered", delivered="2026-11-25", items=None):
    return {"order_id": "NW-1", "status": status, "total": 100.0,
            "shipment": {"delivered_on": delivered, "eta": "2026-11-24"},
            "items": items or [{"sku": "HOM-1", "name": "Rug", "category": "home", "final_sale": 0,
                                "qty": 1, "unit_price": 100.0, "opened": 0}]}


def elec(opened=1, final_sale=0):
    return {"sku": "ELE-1", "name": "Speaker", "category": "electronics", "final_sale": final_sale,
            "qty": 1, "unit_price": 200.0, "opened": opened}


def test_full_refund_inside_window():
    d = rules.evaluate_return(order(), "changed_mind", TODAY)
    assert d.eligible and d.refund_total == 100.0


def test_window_expired():
    d = rules.evaluate_return(order(delivered="2026-10-01"), "changed_mind", TODAY)
    assert not d.eligible and "30 days" in d.items[0].reason


def test_opened_electronics_restocking_fee():
    d = rules.evaluate_return(order(items=[elec(opened=1)]), "changed_mind", TODAY)
    assert d.refund_total == 180.0


def test_electronics_window_is_15_days():
    d = rules.evaluate_return(order(delivered="2026-11-10", items=[elec(opened=0)]), "changed_mind", TODAY)
    assert not d.eligible


def test_defective_overrides_window_and_fee():
    d = rules.evaluate_return(order(delivered="2026-03-01", items=[elec(opened=1)]), "defective", TODAY)
    assert d.eligible and d.refund_total == 200.0


def test_plus_members_get_two_year_electronics_warranty():
    old = order(delivered="2025-06-01", items=[elec()])
    assert not rules.evaluate_return(old, "defective", TODAY, tier="standard").eligible
    assert rules.evaluate_return(old, "defective", TODAY, tier="plus").eligible


def test_final_sale_only_if_defective():
    o = order(items=[elec(opened=0, final_sale=1)])
    assert not rules.evaluate_return(o, "changed_mind", TODAY).eligible
    assert rules.evaluate_return(o, "damaged", TODAY).eligible


def test_not_delivered():
    d = rules.evaluate_return(order(status="processing", delivered=None), "changed_mind", TODAY)
    assert not d.eligible and "cancelled instead" in d.message


def test_cancellation():
    assert rules.evaluate_cancellation({"order_id": "X", "status": "processing", "total": 10.0})[0]
    assert not rules.evaluate_cancellation({"order_id": "X", "status": "shipped", "total": 10.0})[0]


def test_shipping_refund_due_after_three_days_late():
    o = order(delivered="2026-11-28")  # eta 11-24 -> 4 days late
    assert rules.shipping_refund_due(o, TODAY)
    assert not rules.shipping_refund_due(order(delivered="2026-11-26"), TODAY)
