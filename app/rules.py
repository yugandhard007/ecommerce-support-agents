"""Business rules for returns and cancellations, in plain Python.

The model never decides whether a refund is allowed or how much it is: it calls a
tool, and the tool applies these rules. That keeps refunds auditable and testable.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

STANDARD_WINDOW_DAYS = 30
ELECTRONICS_WINDOW_DAYS = 15
RESTOCKING_FEE = 0.10
WARRANTY_DAYS = 365
PLUS_ELECTRONICS_WARRANTY_DAYS = 730
REASONS = {"changed_mind", "wrong_size", "defective", "damaged", "not_as_described", "other"}


@dataclass
class ItemDecision:
    sku: str
    name: str
    eligible: bool
    refund: float
    reason: str


@dataclass
class ReturnDecision:
    order_id: str
    eligible: bool
    refund_total: float
    items: list[ItemDecision] = field(default_factory=list)
    message: str = ""

    def as_dict(self) -> dict:
        return {
            "order_id": self.order_id,
            "eligible": self.eligible,
            "refund_total": round(self.refund_total, 2),
            "message": self.message,
            "items": [vars(i) for i in self.items],
        }


def evaluate_return(order: dict, reason: str, today: date, tier: str = "standard",
                    skus: list[str] | None = None) -> ReturnDecision:
    reason = reason if reason in REASONS else "other"
    fault = reason in {"defective", "damaged"}
    oid = order["order_id"]

    if order["status"] != "delivered":
        msg = (f"Order {oid} is {order['status']}; a return can only start after delivery."
               + (" It can be cancelled instead." if order["status"] == "processing" else ""))
        return ReturnDecision(oid, False, 0.0, message=msg)

    delivered = date.fromisoformat(order["shipment"]["delivered_on"])
    days = (today - delivered).days
    decisions = []
    for it in order["items"]:
        if skus and it["sku"] not in skus:
            continue
        line = it["qty"] * it["unit_price"]
        is_elec = it["category"] == "electronics"
        if fault:
            limit = PLUS_ELECTRONICS_WARRANTY_DAYS if (is_elec and tier == "plus") else WARRANTY_DAYS
            ok = days <= limit
            decisions.append(ItemDecision(it["sku"], it["name"], ok, line if ok else 0.0,
                                          f"defect claim, {days} days after delivery (warranty {limit} days)"))
            continue
        if it["final_sale"]:
            decisions.append(ItemDecision(it["sku"], it["name"], False, 0.0,
                                          "final-sale item; returnable only if defective or damaged"))
            continue
        window = ELECTRONICS_WINDOW_DAYS if is_elec else STANDARD_WINDOW_DAYS
        if days > window:
            decisions.append(ItemDecision(it["sku"], it["name"], False, 0.0,
                                          f"delivered {days} days ago; return window is {window} days"))
            continue
        if is_elec and it["opened"]:
            refund = round(line * (1 - RESTOCKING_FEE), 2)
            decisions.append(ItemDecision(it["sku"], it["name"], True, refund,
                                          f"opened electronics: 10% restocking fee (${line - refund:.2f})"))
        else:
            decisions.append(ItemDecision(it["sku"], it["name"], True, round(line, 2),
                                          f"within the {window}-day window, full refund"))

    if not decisions:
        return ReturnDecision(oid, False, 0.0, message=f"None of the requested items are in order {oid}.")
    ok = [d for d in decisions if d.eligible]
    total = sum(d.refund for d in ok)
    msg = (f"{len(ok)} of {len(decisions)} item(s) eligible; refund ${total:.2f}." if ok
           else "No item in this order is eligible for return.")
    return ReturnDecision(oid, bool(ok), total, decisions, msg)


def evaluate_cancellation(order: dict) -> tuple[bool, str]:
    if order["status"] == "processing":
        return True, f"Order {order['order_id']} is still processing and can be cancelled for a full refund of ${order['total']:.2f}."
    if order["status"] == "cancelled":
        return False, f"Order {order['order_id']} is already cancelled."
    return False, (f"Order {order['order_id']} is {order['status']} and can no longer be cancelled; "
                   "it can be returned after delivery.")


def shipping_refund_due(order: dict, today: date) -> bool:
    s = order.get("shipment")
    if not s or not s.get("eta"):
        return False
    arrived = date.fromisoformat(s["delivered_on"]) if s.get("delivered_on") else today
    return (arrived - date.fromisoformat(s["eta"])).days > 3
