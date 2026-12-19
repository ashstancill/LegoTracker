"""Fill a fresh LegoTracker data folder with a made-up demo collection (used for README screenshots).

    DATA_DIR=./demo-data python scripts/demo_data.py
"""
import os
import random
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import db, main  # noqa: E402

random.seed(7)
DEMO = [
    # number, title, theme, subtheme, pieces, rrp, paid, new, used, year, retired, status, tags, bags
    ("10497", "Galaxy Explorer", "Icons", "Space", 1254, 89.99, 72.00, 104, 78, 2022, 0, "boxed", [], None),
    ("10305", "Lion Knights' Castle", "Icons", "Castle", 4514, 349.99, None, 372, 301, 2022, 1, "displayed", [], None),
    ("10294", "Titanic", "Icons", "Ships", 9090, 589.99, 520.00, 655, 540, 2021, 1, "displayed", [], None),
    ("10316", "Rivendell", "Icons", "Lord of the Rings", 6167, 429.99, None, 455, 390, 2023, 0, "boxed", [], None),
    ("10315", "Tranquil Garden", "Icons", "Botanical", 1363, 94.99, None, 101, 74, 2023, 0, "storage", ["Loft", "Box A"], 9),
    ("21318", "Tree House", "Ideas", "Misc", 3036, 179.99, None, 262, 205, 2019, 1, "displayed", [], None),
    ("21323", "Grand Piano", "Ideas", "Misc", 3662, 299.99, 249.99, 318, 241, 2020, 1, "storage", ["Loft", "Box B"], 21),
    ("21335", "Motorised Lighthouse", "Ideas", "Misc", 2065, 249.99, None, 268, 205, 2022, 1, "unboxed", [], None),
    ("21338", "A-Frame Cabin", "Ideas", "Misc", 2082, 179.99, None, 176, 139, 2023, 0, "storage", ["Under stairs"], 13),
    ("75313", "AT-AT", "Star Wars", "Ultimate Collector Series", 6785, 734.99, None, 799, 650, 2021, 0, "boxed", [], None),
    ("75355", "X-wing Starfighter", "Star Wars", "Ultimate Collector Series", 1949, 209.99, 179.99, 205, 162, 2023, 0, "displayed", [], None),
    ("75331", "The Razor Crest", "Star Wars", "Ultimate Collector Series", 6187, 549.99, None, 588, 468, 2022, 1, "displayed", [], None),
    ("75308", "R2-D2", "Star Wars", "Characters", 2314, 199.99, None, 214, 158, 2021, 1, "storage", ["Box A"], 12),
    ("42115", "Lamborghini Sián FKP 37", "Technic", "Supercars", 3696, 379.99, None, 401, 298, 2020, 1, "storage", ["Box B"], 18),
    ("42143", "Ferrari Daytona SP3", "Technic", "Supercars", 3778, 399.99, 360.00, 381, 312, 2022, 0, "boxed", [], None),
    ("76417", "Gringotts Wizarding Bank", "Harry Potter", "Collectors' Edition", 4803, 399.99, None, 405, 330, 2023, 0, "boxed", [], None),
    ("76405", "Hogwarts Express", "Harry Potter", "Collectors' Edition", 5129, 469.99, None, 498, 402, 2022, 0, "storage", ["Loft"], 24),
    ("31120", "Medieval Castle", "Creator", "3 in 1", 1426, 99.99, 79.99, 141, 103, 2021, 1, "unboxed", [], None),
    ("40220", "London Bus", "Creator", "Promotional", 118, 0, None, 14, 9, 2016, 1, "storage", ["Box A"], 1),
    ("40517", "Vespa", "Creator", "Promotional", 118, 0, None, 11, 7, 2021, 1, "displayed", [], None),
    # wishlist
    ("10333", "The Lord of the Rings: Barad-dûr", "Icons", "Lord of the Rings", 5471, 399.99, None, 405, 330, 2024, 0, "wishlist", [], None),
    ("21348", "Dungeons & Dragons: Red Dragon's Tale", "Ideas", "Misc", 3745, 309.99, None, 318, 262, 2024, 0, "wishlist", [], None),
    ("75192", "Millennium Falcon", "Star Wars", "Ultimate Collector Series", 7541, 734.99, None, 760, 610, 2017, 0, "wishlist", [], None),
    ("10326", "Natural History Museum", "Icons", "Modular", 4014, 269.99, None, 289, 228, 2023, 1, "wishlist", [], None),
]

INFO = {
    "21323": {"released_date": "2020-08-01", "retired_date": "2022-12-31", "availability": "Retail",
              "rrp_regions": {"UK": 299.99, "US": 349.99, "CA": 449.99, "EU": 349.99, "AU": 549.99},
              "ean": "5702016799522", "upc": "673419333450", "value_used_low": 205, "value_used_high": 288,
              "growth_last_year": 4.2, "age_min": 18, "dimensions_cm": [57.9, 11.6, 47.9], "weight_kg": 4.31,
              "packaging": "Box", "rating": 4.6,
              "bl_new": {"avg": 318, "min": 279, "max": 365, "qty": 23, "kind": "sold", "where": "UK"},
              "bl_used": {"avg": 241, "min": 190, "max": 290, "qty": 11, "kind": "sold", "where": "UK"}},
}
WISH_BL = {"10333": 372, "21348": 289, "75192": 689, "10326": 279}

db.set_setting("setup_done", "1")
db.set_setting("collection_name", "Demo collection")
db.set_setting("last_refresh", date.today().isoformat())
for (num, title, theme, sub, pcs, rrp, paid, vn, vu, yr, ret, st, tags, bags) in DEMO:
    sid = main.insert_set({
        "set_number": num, "title": title, "theme": theme, "subtheme": sub, "pieces": pcs, "rrp": rrp, "paid": paid,
        "value_new": vn, "value_used": vu, "year": yr, "retired": ret, "status": st, "bags": bags,
        "value_source": "bricklink",
        "info": INFO.get(num) or ({"bl_new": {"avg": WISH_BL[num] + 20, "min": WISH_BL[num], "max": WISH_BL[num] + 60,
                                               "qty": 9, "kind": "sold", "where": "UK"}, "age_min": 18} if num in WISH_BL else None),
    }, tags)
    # a year of made-up weekly value history drifting towards today's value
    rate = random.uniform(0.002, 0.006)
    for w in range(52, -1, -1):
        f = 1 - w * rate + (random.uniform(-0.012, 0.012) if w else 0)
        d = (date.today() - timedelta(weeks=w)).isoformat()
        with db.tx() as c:
            c.execute("INSERT OR REPLACE INTO value_history(set_id,date,value_new,value_used) VALUES(?,?,?,?)", (sid, d, round(vn * f, 2), round(vu * f, 2)))

sets = main.owned_sets()
total_now = sum(s["value"] or 0 for s in sets)
spent = sum(s["spent"] for s in sets)
for w in range(52, -1, -1):
    d = (date.today() - timedelta(weeks=w)).isoformat()
    v = total_now * (1 - w * 0.0042) + random.uniform(-25, 25) * (w > 0)
    with db.tx() as c:
        c.execute("INSERT OR REPLACE INTO collection_history(date,total_value,total_spent,set_count) VALUES(?,?,?,?)", (d, round(v, 2), spent, len(sets)))
db.set_setting("share_token", "demo-wishlist")
db.set_setting("share_title", "Demo wishlist")
print(f"Demo collection: {len(sets)} sets, worth {total_now:.2f}")
