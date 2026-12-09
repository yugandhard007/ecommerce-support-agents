"""Tools the specialist agents can call.

`build_tools(ctx)` creates the tools for ONE signed-in customer. The customer_id is
captured in the closure and never appears as a tool argument, so the model cannot
ask for someone else's data: there is no parameter to put another id in.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date

from strands import tool

from . import policy_search, rules
from .store import ActionStore, StoreDB

NOT_FOUND = "No order with that number was found on this account."


@dataclass
class SupportContext:
    customer_id: str
    tier: str
    db: StoreDB
    actions: ActionStore
    today: date


def _j(obj) -> str:
    return json.dumps(obj, indent=1, default=str)


def build_tools(ctx: SupportContext) -> dict[str, list]:
    cid = ctx.customer_id

    # ---------------- orders ----------------
    @tool
    def list_my_orders(limit: int = 5) -> str:
        """List the signed-in customer's most recent orders (newest first).

        Args:
            limit: How many orders to return, 1 to 10.
        """
        return _j(ctx.db.orders_for(cid, max(1, min(int(limit), 10))))

    @tool
    def get_order_details(order_id: str) -> str:
        """Get one order of the signed-in customer: status, items, totals and shipment.

        Args:
            order_id: Order number such as "NW-50012".
        """
        order = ctx.db.order(cid, order_id)
        if not order:
            return NOT_FOUND
        order["actions"] = [vars(a) for a in ctx.actions.for_order(cid, order["order_id"])]
        return _j(order)

    @tool
    def track_shipment(order_id: str) -> str:
        """Tracking status of a shipped order: carrier, tracking number, ETA, last event,
        and whether a late-delivery shipping refund is due.

        Args:
            order_id: Order number such as "NW-50012".
        """
        order = ctx.db.order(cid, order_id)
        if not order:
            return NOT_FOUND
        if not order["shipment"]:
            return _j({"order_id": order["order_id"], "status": order["status"], "shipment": None,
                       "note": "Not shipped yet."})
        return _j({"order_id": order["order_id"], "status": order["status"], **order["shipment"],
                   "shipping_refund_due": rules.shipping_refund_due(order, ctx.today)})

    # ---------------- catalogue ----------------
    @tool
    def search_products(query: str = "", category: str = "", max_price: float = 0,
                        in_stock_only: bool = False) -> str:
        """Search the product catalogue.

        Args:
            query: Words from the product name, e.g. "headphones" or "yoga mat".
            category: Optional: electronics, home, kitchen, fitness or apparel.
            max_price: Optional price ceiling in USD; 0 means no limit.
            in_stock_only: Only return products with stock > 0.
        """
        rows = ctx.db.search_products(query, category, max_price or None, in_stock_only)
        return _j(rows) if rows else "No matching products."

    @tool
    def get_product(sku: str) -> str:
        """Full details and live stock for one product.

        Args:
            sku: Product SKU such as "ELE-101".
        """
        p = ctx.db.product(sku)
        return _j(p) if p else "No product with that SKU."

    # ---------------- policies ----------------
    @tool
    def search_policies(question: str) -> str:
        """Search the store's policy pages (returns, shipping, cancellations, warranty, payments, privacy).
        Returns the best-matching sections with their ids; quote from these only.

        Args:
            question: The customer's policy question in plain words.
        """
        hits = policy_search.search(question, k=3)
        return _j(hits) if hits else "No policy section matches."

    # ---------------- returns & cancellations ----------------
    @tool
    def check_return_eligibility(order_id: str, reason: str, skus: str = "") -> str:
        """Check whether items in an order can be returned and the exact refund. Read-only.

        Args:
            order_id: Order number such as "NW-50012".
            reason: One of changed_mind, wrong_size, defective, damaged, not_as_described, other.
            skus: Optional comma-separated SKUs; empty means every item in the order.
        """
        order = ctx.db.order(cid, order_id)
        if not order:
            return NOT_FOUND
        sku_list = [s.strip().upper() for s in skus.split(",") if s.strip()] or None
        return _j(rules.evaluate_return(order, reason, ctx.today, ctx.tier, sku_list).as_dict())

    @tool
    def create_return(order_id: str, reason: str, customer_confirmed: bool, skus: str = "") -> str:
        """Open a return for eligible items. Only call after the customer has explicitly
        confirmed the items and the refund amount you quoted.

        Args:
            order_id: Order number such as "NW-50012".
            reason: One of changed_mind, wrong_size, defective, damaged, not_as_described, other.
            customer_confirmed: True only if the customer said yes to this exact return.
            skus: Optional comma-separated SKUs; empty means every eligible item.
        """
        order = ctx.db.order(cid, order_id)
        if not order:
            return NOT_FOUND
        sku_list = [s.strip().upper() for s in skus.split(",") if s.strip()] or None
        decision = rules.evaluate_return(order, reason, ctx.today, ctx.tier, sku_list)
        if not decision.eligible:
            return _j({"created": False, **decision.as_dict()})
        if not customer_confirmed:
            return _j({"created": False, "needs_confirmation": True, **decision.as_dict()})
        existing = [a for a in ctx.actions.for_order(cid, order["order_id"]) if a.kind == "return"]
        if existing:
            return _j({"created": False, "already_open": vars(existing[0])})
        action = ctx.actions.add("return", cid, order["order_id"], {
            "reason": reason, "refund_total": round(decision.refund_total, 2),
            "skus": [i.sku for i in decision.items if i.eligible]})
        return _j({"created": True, "return_id": action.action_id, **decision.as_dict(),
                   "next_step": "A prepaid return label is emailed; refund in 5-7 business days after receipt."})

    @tool
    def cancel_order(order_id: str, customer_confirmed: bool) -> str:
        """Cancel an order that is still processing. Only call with customer_confirmed=True
        after the customer explicitly asked to cancel this order.

        Args:
            order_id: Order number such as "NW-50012".
            customer_confirmed: True only if the customer said yes to cancelling this order.
        """
        order = ctx.db.order(cid, order_id)
        if not order:
            return NOT_FOUND
        ok, msg = rules.evaluate_cancellation(order)
        if not ok:
            return _j({"cancelled": False, "message": msg})
        if not customer_confirmed:
            return _j({"cancelled": False, "needs_confirmation": True, "message": msg})
        action = ctx.actions.add("cancellation", cid, order["order_id"], {"refund_total": order["total"]})
        return _j({"cancelled": True, "cancellation_id": action.action_id, "message": msg})

    return {
        "orders": [list_my_orders, get_order_details, track_shipment],
        "catalog": [search_products, get_product],
        "policy": [search_policies],
        "returns": [get_order_details, check_return_eligibility, create_return, cancel_order],
    }
