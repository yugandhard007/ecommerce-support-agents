"""Data access. The catalogue and order history are read-only (SQLite);
support actions (returns, cancellations) go to an ActionStore.

Every order lookup takes the signed-in customer_id and filters on it in SQL,
so one customer can never read another customer's order, whatever the model asks for.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol


class StoreDB:
    def __init__(self, path: Path):
        if not Path(path).exists():
            raise FileNotFoundError(f"{path} not found; run `python data/generate_store.py` first")
        # Read-only connection: tools can never modify the catalogue or orders.
        self._con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
        self._con.row_factory = sqlite3.Row
        self._lock = threading.Lock()

    def _all(self, sql: str, args: tuple = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._con.execute(sql, args).fetchall()]

    def _one(self, sql: str, args: tuple = ()) -> dict[str, Any] | None:
        rows = self._all(sql, args)
        return rows[0] if rows else None

    # --- customers -------------------------------------------------------------
    def customer(self, customer_id: str) -> dict[str, Any] | None:
        return self._one("SELECT customer_id, name, city, tier FROM customers WHERE customer_id=?", (customer_id,))

    # --- orders (always scoped to the customer) --------------------------------
    def orders_for(self, customer_id: str, limit: int = 10) -> list[dict[str, Any]]:
        return self._all(
            "SELECT order_id, placed_on, status, shipping_method, total FROM orders "
            "WHERE customer_id=? ORDER BY placed_on DESC LIMIT ?", (customer_id, limit))

    def order(self, customer_id: str, order_id: str) -> dict[str, Any] | None:
        order = self._one(
            "SELECT order_id, placed_on, status, shipping_method, total FROM orders "
            "WHERE customer_id=? AND order_id=?", (customer_id, order_id.strip().upper()))
        if not order:
            return None
        order["items"] = self._all(
            "SELECT i.sku, p.name, p.category, p.final_sale, i.qty, i.unit_price, i.opened "
            "FROM order_items i JOIN products p USING(sku) WHERE i.order_id=?", (order["order_id"],))
        order["shipment"] = self._one(
            "SELECT carrier, tracking_no, shipped_on, eta, delivered_on, last_event FROM shipments "
            "WHERE order_id=?", (order["order_id"],))
        return order

    # --- catalogue -------------------------------------------------------------
    def search_products(self, query: str = "", category: str = "", max_price: float | None = None,
                        in_stock_only: bool = False, limit: int = 8) -> list[dict[str, Any]]:
        sql = "SELECT sku, name, category, price, stock, final_sale, rating FROM products WHERE 1=1"
        args: list[Any] = []
        for word in [w for w in query.lower().split() if len(w) > 2]:
            sql += " AND (lower(name) LIKE ? OR lower(category) LIKE ?)"
            args += [f"%{word.rstrip('s')}%", f"%{word.rstrip('s')}%"]
        if category:
            sql += " AND category=?"
            args.append(category.lower())
        if max_price is not None:
            sql += " AND price<=?"
            args.append(max_price)
        if in_stock_only:
            sql += " AND stock>0"
        sql += " ORDER BY rating DESC LIMIT ?"
        args.append(limit)
        return self._all(sql, tuple(args))

    def product(self, sku: str) -> dict[str, Any] | None:
        return self._one("SELECT sku, name, category, price, stock, final_sale, rating, description "
                         "FROM products WHERE sku=?", (sku.strip().upper(),))


# --- support actions -----------------------------------------------------------

@dataclass
class Action:
    action_id: str
    kind: str            # "return" | "cancellation"
    customer_id: str
    order_id: str
    detail: dict[str, Any]
    created_at: str


class ActionStore(Protocol):
    def add(self, kind: str, customer_id: str, order_id: str, detail: dict[str, Any]) -> Action: ...
    def for_order(self, customer_id: str, order_id: str) -> list[Action]: ...


class MemoryActionStore:
    """Used locally and in tests/evals."""

    def __init__(self) -> None:
        self.actions: list[Action] = []

    def add(self, kind, customer_id, order_id, detail):
        a = Action(f"{kind[:3].upper()}-{uuid.uuid4().hex[:8]}", kind, customer_id, order_id, detail,
                   datetime.now(timezone.utc).isoformat())
        self.actions.append(a)
        return a

    def for_order(self, customer_id, order_id):
        return [a for a in self.actions if a.customer_id == customer_id and a.order_id == order_id]


class DynamoActionStore:
    """Used when deployed: one DynamoDB table, pk=customer_id, sk=order_id#action_id."""

    def __init__(self, table_name: str, region: str):
        import boto3
        self.table = boto3.resource("dynamodb", region_name=region).Table(table_name)

    def add(self, kind, customer_id, order_id, detail):
        a = Action(f"{kind[:3].upper()}-{uuid.uuid4().hex[:8]}", kind, customer_id, order_id, detail,
                   datetime.now(timezone.utc).isoformat())
        self.table.put_item(Item={"pk": customer_id, "sk": f"{order_id}#{a.action_id}", "kind": kind,
                                  "order_id": order_id, "detail": json.dumps(detail), "created_at": a.created_at})
        return a

    def for_order(self, customer_id, order_id):
        from boto3.dynamodb.conditions import Key
        res = self.table.query(KeyConditionExpression=Key("pk").eq(customer_id) & Key("sk").begins_with(order_id))
        return [Action(i["sk"].split("#")[1], i["kind"], customer_id, i["order_id"], json.loads(i["detail"]),
                       i["created_at"]) for i in res.get("Items", [])]
