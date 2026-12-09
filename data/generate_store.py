"""Generate the demo store database (data/store.db) from a fixed seed.

The store is fictional ("Northwind Home & Tech"): 40 customers, 60 products,
~180 orders, shipments and payments. Dates are relative to a fixed STORE_TODAY
so return-window rules, evals and tests give the same answer on any day.

    python data/generate_store.py            # writes data/store.db
"""

from __future__ import annotations

import argparse
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

SEED = 7
STORE_TODAY = date(2026, 12, 1)

FIRST = ["Aarav", "Maya", "Liam", "Sara", "Kabir", "Emma", "Noah", "Ira", "Lucas", "Zoe",
         "Arjun", "Nina", "Omar", "Leah", "Ravi", "Mia", "Ethan", "Anya", "Leo", "Tara"]
LAST = ["Shah", "Patel", "Brown", "Khan", "Garcia", "Iyer", "Lee", "Nair", "Silva", "Kim"]
CITIES = ["Pune", "Mumbai", "Bengaluru", "Austin", "Seattle", "London", "Dubai", "Toronto"]

# category -> [(product name, typical price in USD)]
CATALOG = {
    "electronics": [("Wireless Earbuds", 59), ("Bluetooth Speaker", 79), ("4K Webcam", 119),
                    ("Mechanical Keyboard", 99), ("USB-C Hub", 39), ("Noise-Cancelling Headphones", 229),
                    ("Smart Watch", 199), ("Portable SSD 1TB", 109), ("Wi-Fi 7 Router", 249),
                    ("Streaming Stick", 49), ("E-Reader", 139), ("Gaming Mouse", 59)],
    "home": [("Linen Duvet Cover", 89), ("Blackout Curtains", 45), ("Memory Foam Pillow", 39),
             ("Wool Throw", 69), ("Ceramic Table Lamp", 59), ("Bamboo Bath Towels", 35), ("Wall Clock", 29),
             ("Area Rug 5x7", 149), ("Air Purifier", 179), ("Storage Baskets (3)", 32),
             ("Scented Candle Set", 24), ("Shoe Rack", 42)],
    "kitchen": [("Cast Iron Skillet", 39), ("Pour-Over Coffee Set", 45), ("Chef Knife 8in", 79),
                ("Air Fryer 5L", 119), ("Glass Meal-Prep Boxes", 29), ("Stand Mixer", 329),
                ("Electric Kettle", 49), ("Spice Rack", 25), ("Non-Stick Pan Set", 99), ("Blender 1200W", 89),
                ("Cutting Board", 22), ("French Press", 34)],
    "fitness": [("Yoga Mat", 35), ("Adjustable Dumbbells", 249), ("Resistance Bands", 19), ("Foam Roller", 25),
                ("Jump Rope", 15), ("Kettlebell 12kg", 49), ("Running Belt", 22), ("Pull-Up Bar", 39),
                ("Smart Scale", 59), ("Gym Bag", 45), ("Water Bottle 1L", 18), ("Ab Wheel", 16)],
    "apparel": [("Merino T-Shirt", 65), ("Rain Jacket", 129), ("Running Shoes", 119), ("Wool Socks (3)", 29),
                ("Hoodie", 59), ("Chinos", 69), ("Sun Hat", 25), ("Leather Belt", 39), ("Puffer Vest", 99),
                ("Thermal Leggings", 45), ("Canvas Sneakers", 69), ("Beanie", 19)],
}
CARRIERS = ["BlueDart", "UPS", "DHL", "FedEx"]
STATUSES = ["processing", "shipped", "delivered", "delivered", "delivered", "delivered", "cancelled"]

SCHEMA = """
CREATE TABLE customers (customer_id TEXT PRIMARY KEY, name TEXT, email TEXT, city TEXT, tier TEXT);
CREATE TABLE products (sku TEXT PRIMARY KEY, name TEXT, category TEXT, price REAL, stock INTEGER,
                       final_sale INTEGER, rating REAL, description TEXT);
CREATE TABLE orders (order_id TEXT PRIMARY KEY, customer_id TEXT, placed_on TEXT, status TEXT,
                     shipping_method TEXT, total REAL);
CREATE TABLE order_items (order_id TEXT, sku TEXT, qty INTEGER, unit_price REAL, opened INTEGER);
CREATE TABLE shipments (order_id TEXT PRIMARY KEY, carrier TEXT, tracking_no TEXT, shipped_on TEXT,
                        eta TEXT, delivered_on TEXT, last_event TEXT);
"""


def build(db_path: Path) -> None:
    rng = random.Random(SEED)
    db_path.unlink(missing_ok=True)
    con = sqlite3.connect(db_path)
    con.executescript(SCHEMA)

    customers = []
    for i in range(1, 41):
        name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
        cid = f"C{1000 + i}"
        email = f"{name.lower().replace(' ', '.')}{i}@example.com"
        tier = rng.choices(["standard", "plus"], weights=[3, 1])[0]
        customers.append((cid, name, email, rng.choice(CITIES), tier))
    con.executemany("INSERT INTO customers VALUES (?,?,?,?,?)", customers)

    products = []
    n = 0
    for category, items in CATALOG.items():
        for name, base in items:
            n += 1
            sku = f"{category[:3].upper()}-{100 + n}"
            price = round(base * rng.uniform(0.9, 1.1)) - 0.01
            stock = rng.choice([0, 0, 3, 8, 15, 40, 120])
            final_sale = 1 if rng.random() < 0.12 else 0
            rating = round(rng.uniform(3.4, 4.9), 1)
            desc = f"{name} from the Northwind {category} range."
            products.append((sku, name, category, price, stock, final_sale, rating, desc))
    con.executemany("INSERT INTO products VALUES (?,?,?,?,?,?,?,?)", products)

    oid = 50000
    for cid, *_ in customers:
        for _ in range(rng.randint(2, 7)):
            oid += 1
            order_id = f"NW-{oid}"
            age = rng.randint(1, 75)
            placed = STORE_TODAY - timedelta(days=age)
            status = rng.choice(STATUSES)
            if age <= 2:
                status = "processing"
            elif status == "processing":
                status = "shipped"
            if status == "shipped" and age > 12:
                status = "delivered"
            method = rng.choices(["standard", "express"], weights=[4, 1])[0]
            items = rng.sample(products, rng.randint(1, 3))
            total = 0.0
            rows = []
            for p in items:
                qty = rng.choice([1, 1, 1, 2])
                opened = 1 if (status == "delivered" and rng.random() < 0.5) else 0
                rows.append((order_id, p[0], qty, p[3], opened))
                total += qty * p[3]
            con.executemany("INSERT INTO order_items VALUES (?,?,?,?,?)", rows)
            con.execute("INSERT INTO orders VALUES (?,?,?,?,?,?)",
                        (order_id, cid, placed.isoformat(), status, method, round(total, 2)))
            if status in ("shipped", "delivered"):
                shipped = placed + timedelta(days=1)
                transit = 2 if method == "express" else rng.randint(3, 6)
                eta = shipped + timedelta(days=transit)
                delivered = None
                arrival = eta + timedelta(days=rng.choice([0, 0, 0, 1, 4]))
                if status == "delivered" and arrival >= STORE_TODAY:
                    status = "shipped"  # cannot be delivered in the future
                    con.execute("UPDATE orders SET status='shipped' WHERE order_id=?", (order_id,))
                if status == "delivered":
                    delivered = arrival.isoformat()
                    event = "Delivered"
                elif eta < STORE_TODAY:
                    event = "Delayed at regional hub"
                else:
                    event = "In transit"
                carrier = rng.choice(CARRIERS)
                con.execute("INSERT INTO shipments VALUES (?,?,?,?,?,?,?)",
                            (order_id, carrier, f"{carrier[:2].upper()}{rng.randint(10**8, 10**9)}",
                             shipped.isoformat(), eta.isoformat(), delivered, event))
    # Only delivered orders can have opened items.
    con.execute("UPDATE order_items SET opened=0 WHERE order_id IN "
                "(SELECT order_id FROM orders WHERE status!='delivered')")
    con.commit()
    con.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).with_name("store.db")))
    build(Path(ap.parse_args().out))
    print("wrote", ap.parse_args().out)
