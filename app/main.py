import asyncio
import csv
import hashlib
import hmac
import io
import json
import logging
import os
import re
import secrets
from datetime import date, datetime

import httpx
from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import db, providers

log = logging.getLogger("legotracker")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

STATUSES = ["boxed", "unboxed", "displayed", "storage"]
STATIC = os.path.join(os.path.dirname(__file__), "static")


def _version():
    try:
        with open(os.path.join(os.path.dirname(__file__), "VERSION")) as f:
            v = f.read().strip()
    except OSError:
        v = "dev"
    sha = (os.environ.get("GIT_SHA") or "")[:7]
    return {"version": v, "build": sha}


VERSION = _version()

db.init()


def _secret_key():
    path = os.path.join(db.DATA_DIR, "secret.key")
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(secrets.token_hex(32))
    with open(path) as f:
        return f.read().strip()


app = FastAPI(title="LegoTracker", docs_url=None, redoc_url=None)


# ------------------------------------------------------------------ auth
def _hash_pw(pw: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 200_000).hex()
    return f"{salt}${h}"


def _check_pw(pw: str) -> bool:
    env = os.environ.get("APP_PASSWORD")
    if env:
        return hmac.compare_digest(pw, env)
    stored = db.get_setting("password_hash")
    if not stored:
        return True
    salt, _ = stored.split("$", 1)
    return hmac.compare_digest(_hash_pw(pw, salt), stored)


def auth_required() -> bool:
    return bool(os.environ.get("APP_PASSWORD") or db.get_setting("password_hash"))


OPEN_PATHS = ("/api/state", "/api/auth/")


@app.middleware("http")
async def guard(request: Request, call_next):
    p = request.url.path
    if p.startswith("/api/") and not p.startswith(OPEN_PATHS) and auth_required():
        if not request.session.get("auth"):
            return JSONResponse({"detail": "Not logged in"}, status_code=401)
    return await call_next(request)


# Added after the guard so it wraps it (session available inside guard)
app.add_middleware(SessionMiddleware, secret_key=_secret_key(), max_age=60 * 60 * 24 * 90, same_site="lax")


@app.get("/api/state")
def state(request: Request):
    return {
        "setup_done": db.get_setting("setup_done") == "1",
        "auth_required": auth_required(),
        "authed": (not auth_required()) or bool(request.session.get("auth")),
        "password_from_env": bool(os.environ.get("APP_PASSWORD")),
        **VERSION,
    }


@app.post("/api/auth/login")
async def login(request: Request):
    body = await request.json()
    if not _check_pw(body.get("password", "")):
        raise HTTPException(401, "Wrong password")
    request.session["auth"] = True
    return {"ok": True}


@app.post("/api/auth/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}


# -------------------------------------------------------------- settings
SETTING_KEYS = {
    "collection_name": "My LEGO",
    "region": "UK",
    "key_brickeconomy": "",
    "key_brickset": "",
    "key_rebrickable": "",
    "key_bl_consumer_key": "",
    "key_bl_consumer_secret": "",
    "key_bl_token": "",
    "key_bl_token_secret": "",
    "value_provider": "auto",  # auto | bricklink | brickeconomy
    "refresh_enabled": "1",
    "refresh_hour": "4",
    "opened_value_basis": "used",  # value for unboxed/displayed sets: used | new
    "last_refresh": "",
}


def settings_dict(mask=True):
    out = {k: db.get_setting(k, v) for k, v in SETTING_KEYS.items()}
    if mask:
        for k in [k for k in SETTING_KEYS if k.startswith("key_")]:
            out[k + "_set"] = bool(out[k])
            out[k] = ("•" * 8 + out[k][-4:]) if out[k] else ""
        out["key_bricklink_set"] = all(out[f"key_bl_{x}_set"] for x in ("consumer_key", "consumer_secret", "token", "token_secret"))
    out["value_source_active"] = value_provider()
    region = out["region"] if out["region"] in providers.REGIONS else "UK"
    out["currency"], out["symbol"] = providers.REGIONS[region][:2]
    out["has_password"] = bool(db.get_setting("password_hash"))
    return out


def bl_creds():
    c = tuple(db.get_setting(f"key_bl_{x}", "") for x in ("consumer_key", "consumer_secret", "token", "token_secret"))
    return c if all(c) else None


def api_keys():
    return {
        "brickeconomy": db.get_setting("key_brickeconomy", ""),
        "brickset": db.get_setting("key_brickset", ""),
        "rebrickable": db.get_setting("key_rebrickable", ""),
        "bricklink": bl_creds(),
    }


def value_provider():
    """Which source the daily value update uses: 'bricklink', 'brickeconomy' or None."""
    pref = db.get_setting("value_provider", "auto")
    have = {"brickeconomy": bool(db.get_setting("key_brickeconomy")), "bricklink": bool(bl_creds())}
    if pref in have and have[pref]:
        return pref
    return "brickeconomy" if have["brickeconomy"] else ("bricklink" if have["bricklink"] else None)


@app.get("/api/settings")
def get_settings():
    return settings_dict()


@app.put("/api/settings")
async def put_settings(request: Request):
    body = await request.json()
    for k, v in body.items():
        if k not in SETTING_KEYS or k == "last_refresh":
            continue
        if k.startswith("key_") and isinstance(v, str) and v.startswith("•"):
            continue  # masked value sent back unchanged
        db.set_setting(k, (v or "").strip() if isinstance(v, str) else v)
    if "password" in body:
        pw = body.get("password") or ""
        db.set_setting("password_hash", _hash_pw(pw) if pw else None)
        if pw:
            request.session["auth"] = True
    return settings_dict()


@app.post("/api/settings/test-key")
async def test_key(request: Request):
    body = await request.json()
    provider = body.get("provider")
    key = body.get("key") or ""
    if provider == "bricklink":
        vals = body.get("keys") or {}
        key = tuple(
            (vals.get(x) or "") if (vals.get(x) and not vals.get(x).startswith("•")) else db.get_setting(f"key_bl_{x}", "")
            for x in ("consumer_key", "consumer_secret", "token", "token_secret")
        )
        try:
            ok, msg = await providers.test_key("bricklink", key)
        except Exception as e:
            ok, msg = False, str(e)[:200]
        return {"ok": ok, "message": msg}
    if key.startswith("•") or not key:
        key = db.get_setting(f"key_{provider}", "")
    if not key:
        return {"ok": False, "message": "No key entered"}
    try:
        ok, msg = await providers.test_key(provider, key)
    except Exception as e:
        ok, msg = False, str(e)[:200]
    return {"ok": ok, "message": msg}


@app.post("/api/setup")
async def setup(request: Request):
    body = await request.json()
    await put_settings_from(body, request)
    db.set_setting("setup_done", "1")
    snapshot_collection()
    return {"ok": True}


async def put_settings_from(body, request):
    class _R:  # reuse put_settings logic
        session = request.session

        async def json(self):
            return body

    await put_settings(_R())


# ------------------------------------------------------------------ sets
def money(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"[^\d.\-]", "", str(v))
    return float(s) if s not in ("", "-", ".") else None


def effective_value(s, basis=None):
    if s.get("value_override") is not None:
        return s["value_override"]
    basis = basis or db.get_setting("opened_value_basis", "used")
    if s["status"] == "boxed" or basis == "new":
        return s.get("value_new") if s.get("value_new") is not None else s.get("value_used")
    return s.get("value_used") if s.get("value_used") is not None else s.get("value_new")


def decorate(rows):
    tagmap = {}
    for r in db.q(
        "SELECT st.set_id, t.id, t.name, t.color FROM set_tags st JOIN tags t ON t.id=st.tag_id ORDER BY t.name"
    ):
        tagmap.setdefault(r["set_id"], []).append({"id": r["id"], "name": r["name"], "color": r["color"]})
    basis = db.get_setting("opened_value_basis", "used")
    for s in rows:
        s["tags"] = tagmap.get(s["id"], [])
        s["spent"] = s["paid"] if s["paid"] is not None else (s["rrp"] or 0)
        s["value"] = effective_value(s, basis)
        s["retired"] = None if s["retired"] is None else bool(s["retired"])
    return rows


def get_set(sid):
    rows = db.q("SELECT * FROM sets WHERE id=?", (sid,))
    if not rows:
        raise HTTPException(404, "Set not found")
    return decorate(rows)[0]


@app.get("/api/sets")
def list_sets():
    return decorate(db.q("SELECT * FROM sets ORDER BY theme, set_number"))


EDITABLE = [
    "set_number", "title", "theme", "subtheme", "pieces", "minifigs", "rrp", "paid",
    "value_new", "value_used", "value_override", "year", "retired", "status", "bags", "notes", "image_url",
]


def clean(body):
    out = {}
    for k in EDITABLE:
        if k not in body:
            continue
        v = body[k]
        if k in ("rrp", "paid", "value_new", "value_used", "value_override", "bags"):
            v = money(v) if v not in ("", None) else None
        elif k in ("pieces", "minifigs", "year"):
            v = int(float(v)) if v not in ("", None) else None
        elif k == "retired":
            v = None if v in ("", None) else (1 if v in (True, 1, "1", "true", "yes", "Yes") else 0)
        elif k == "status":
            v = v if v in STATUSES else "displayed"
        elif k == "set_number":
            v = providers.short_number(v)
        else:
            v = (v or "").strip() if isinstance(v, str) else v
        out[k] = v
    return out


def set_tags(sid, tags):
    """tags: list of names or {id}/{name} dicts. Creates unknown names."""
    with db.tx() as c:
        c.execute("DELETE FROM set_tags WHERE set_id=?", (sid,))
        for t in tags or []:
            name = t.get("name") if isinstance(t, dict) else str(t)
            name = (name or "").strip()
            if not name:
                continue
            c.execute("INSERT OR IGNORE INTO tags(name) VALUES(?)", (name,))
            tid = c.execute("SELECT id FROM tags WHERE name=? COLLATE NOCASE", (name,)).fetchone()[0]
            c.execute("INSERT OR IGNORE INTO set_tags(set_id, tag_id) VALUES(?,?)", (sid, tid))


def insert_set(data, tags=None):
    src = data.get("value_source") if data.get("value_source") in ("import", "brickeconomy", "bricklink", "manual") else None
    data = clean(data)
    data.setdefault("status", "displayed")
    data["added"] = datetime.now().isoformat(timespec="seconds")
    if data.get("value_new") is not None or data.get("value_used") is not None:
        data["value_updated"] = data["added"]
        data["value_source"] = src or value_provider() or "manual"
    cols = list(data.keys())
    with db.tx() as c:
        cur = c.execute(
            f"INSERT INTO sets({','.join(cols)}) VALUES({','.join('?' * len(cols))})", [data[k] for k in cols]
        )
        sid = cur.lastrowid
    if tags:
        set_tags(sid, tags)
    return sid


@app.post("/api/sets")
async def create_set(request: Request):
    body = await request.json()
    if not body.get("set_number") and not body.get("title"):
        raise HTTPException(400, "Set number or title needed")
    sid = insert_set(body, body.get("tags"))
    if body.get("value_new") is not None or body.get("value_used") is not None:
        record_history(sid, money(body.get("value_new")), money(body.get("value_used")))
    return get_set(sid)


@app.put("/api/sets/{sid}")
async def update_set(sid: int, request: Request):
    get_set(sid)
    body = await request.json()
    data = clean(body)
    if data:
        with db.tx() as c:
            c.execute(
                f"UPDATE sets SET {','.join(f'{k}=?' for k in data)} WHERE id=?", [*data.values(), sid]
            )
    if "tags" in body:
        set_tags(sid, body["tags"])
    return get_set(sid)


@app.delete("/api/sets/{sid}")
def delete_set(sid: int):
    with db.tx() as c:
        c.execute("DELETE FROM sets WHERE id=?", (sid,))
    return {"ok": True}


@app.get("/api/lookup/{num}")
async def lookup(num: str):
    keys = api_keys()
    existing = db.q("SELECT id, title FROM sets WHERE set_number=?", (providers.short_number(num),))
    if not any(keys.values()):
        return {"set_number": providers.short_number(num), "found": False, "sources": [],
                "errors": {"setup": "No API keys set — add one in Settings, or fill the details in by hand."},
                "existing": existing}
    res = await providers.lookup(num, keys, db.get_setting("region", "UK"))
    res["existing"] = existing
    return res


# ---------------------------------------------------------------- values
def record_history(sid, vnew, vused):
    with db.tx() as c:
        c.execute(
            "INSERT INTO value_history(set_id,date,value_new,value_used) VALUES(?,?,?,?) "
            "ON CONFLICT(set_id,date) DO UPDATE SET value_new=excluded.value_new, value_used=excluded.value_used",
            (sid, date.today().isoformat(), vnew, vused),
        )


def snapshot_collection():
    sets = decorate(db.q("SELECT * FROM sets"))
    total_v = sum(s["value"] or 0 for s in sets)
    total_s = sum(s["spent"] or 0 for s in sets)
    with db.tx() as c:
        c.execute(
            "INSERT INTO collection_history(date,total_value,total_spent,set_count) VALUES(?,?,?,?) "
            "ON CONFLICT(date) DO UPDATE SET total_value=excluded.total_value, total_spent=excluded.total_spent, "
            "set_count=excluded.set_count",
            (date.today().isoformat(), round(total_v, 2), round(total_s, 2), len(sets)),
        )


refresh_state = {"running": False, "done": 0, "total": 0, "message": "", "errors": []}


async def refresh_values(ids=None):
    source = value_provider()
    if not source:
        refresh_state.update(running=False, message="No value source set up")
        return
    if refresh_state["running"]:
        return
    region = db.get_setting("region", "UK")
    if source == "brickeconomy":
        key, fetch, pause = db.get_setting("key_brickeconomy", ""), providers.brickeconomy, 2.2  # 30/min max
    else:
        key, fetch, pause = bl_creds(), providers.bricklink, 1.0
    # Stalest first, so a run cut short by the daily limit picks up where it left off next time
    sql = ("SELECT id, set_number FROM sets WHERE set_number != '' {} "
           "ORDER BY value_updated IS NOT NULL, value_updated, id")
    if ids is None:
        rows = db.q(sql.format("AND value_override IS NULL"))
    else:
        rows = [r for r in db.q(sql.format("")) if r["id"] in ids]
    refresh_state.update(running=True, done=0, total=len(rows), message="Updating values…", errors=[])
    try:
        async with httpx.AsyncClient(timeout=providers.TIMEOUT) as client:
            for i, r in enumerate(rows):
                try:
                    res = await fetch(client, key, r["set_number"], region)
                    if res:
                        now = datetime.now().isoformat(timespec="seconds")
                        with db.tx() as c:
                            c.execute(
                                "UPDATE sets SET value_new=?, value_used=?, value_updated=?, value_source=?, "
                                "retired=COALESCE(?, retired) WHERE id=?",
                                (res["value_new"], res["value_used"], now, source,
                                 None if res["retired"] is None else int(res["retired"]), r["id"]),
                            )
                        record_history(r["id"], res["value_new"], res["value_used"])
                    else:
                        refresh_state["errors"].append(f"{r['set_number']}: not found")
                except providers.QuotaExceeded:
                    refresh_state["message"] = f"Daily API limit reached after {i} sets — the rest update next run."
                    break
                except Exception as e:
                    refresh_state["errors"].append(f"{r['set_number']}: {str(e)[:120]}")
                refresh_state["done"] = i + 1
                if len(rows) > 1:
                    await asyncio.sleep(pause)
            else:
                refresh_state["message"] = f"Updated {len(rows)} set(s)."
        if ids is None:
            db.set_setting("last_refresh", date.today().isoformat())
    finally:
        snapshot_collection()
        refresh_state["running"] = False


@app.post("/api/sets/{sid}/refresh")
async def refresh_one(sid: int):
    get_set(sid)
    await refresh_values([sid])
    return {"set": get_set(sid), "status": refresh_state}


@app.post("/api/refresh-all")
async def refresh_all():
    if not value_provider():
        raise HTTPException(400, "Set up BrickLink (or BrickEconomy Premium) in Settings first")
    asyncio.create_task(refresh_values())
    await asyncio.sleep(0.1)
    return refresh_state


@app.get("/api/refresh-status")
def refresh_status():
    return refresh_state


async def scheduler():
    while True:
        try:
            snapshot_collection()
            if (
                db.get_setting("refresh_enabled", "1") == "1"
                and value_provider()
                and db.get_setting("last_refresh", "") != date.today().isoformat()
                and datetime.now().hour >= int(db.get_setting("refresh_hour", "4") or 4)
            ):
                log.info("Scheduled value refresh starting")
                await refresh_values()
        except Exception:
            log.exception("scheduler error")
        await asyncio.sleep(30 * 60)


@app.on_event("startup")
async def _start():
    asyncio.create_task(scheduler())


# ------------------------------------------------------------------ stats
@app.get("/api/stats")
def stats():
    sets = decorate(db.q("SELECT * FROM sets"))
    hist = db.q("SELECT * FROM collection_history ORDER BY date")
    return {
        "sets": len(sets),
        "pieces": sum(s["pieces"] or 0 for s in sets),
        "spent": round(sum(s["spent"] or 0 for s in sets), 2),
        "value": round(sum(s["value"] or 0 for s in sets), 2),
        "valued_sets": sum(1 for s in sets if s["value"] is not None),
        "valued_spent": round(sum(s["spent"] or 0 for s in sets if s["value"] is not None), 2),
        "by_status": {st: sum(1 for s in sets if s["status"] == st) for st in STATUSES},
        "history": hist,
    }


@app.get("/api/sets/{sid}/history")
def set_history(sid: int):
    return db.q("SELECT date, value_new, value_used FROM value_history WHERE set_id=? ORDER BY date", (sid,))


# ------------------------------------------------------------------- tags
@app.get("/api/tags")
def list_tags():
    return db.q(
        "SELECT t.*, (SELECT COUNT(*) FROM set_tags st WHERE st.tag_id=t.id) AS count FROM tags t ORDER BY t.name"
    )


@app.post("/api/tags")
async def create_tag(request: Request):
    body = await request.json()
    name = (body.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "Name needed")
    with db.tx() as c:
        c.execute("INSERT OR IGNORE INTO tags(name, color) VALUES(?,?)", (name, body.get("color", "")))
    return db.q1("SELECT * FROM tags WHERE name=? COLLATE NOCASE", (name,))


@app.put("/api/tags/{tid}")
async def update_tag(tid: int, request: Request):
    body = await request.json()
    with db.tx() as c:
        if "name" in body and body["name"].strip():
            c.execute("UPDATE tags SET name=? WHERE id=?", (body["name"].strip(), tid))
        if "color" in body:
            c.execute("UPDATE tags SET color=? WHERE id=?", (body["color"], tid))
    return db.q1("SELECT * FROM tags WHERE id=?", (tid,))


@app.delete("/api/tags/{tid}")
def delete_tag(tid: int):
    with db.tx() as c:
        c.execute("DELETE FROM tags WHERE id=?", (tid,))
    return {"ok": True}


# --------------------------------------------------------- import/export
HEADER_ALIASES = {
    "set_number": ["set number", "set", "set no", "number", "set_number"],
    "title": ["title", "name", "set name"],
    "theme": ["theme"],
    "subtheme": ["subtheme", "sub theme", "sub-theme"],
    "pieces": ["pieces", "piece count", "parts"],
    "rrp": ["rrp", "retail price", "retail"],
    "paid": ["paid", "price paid", "spent", "cost"],
    "value": ["value", "current value", "value new"],
    "year": ["released", "year", "release year"],
    "retired": ["retired?", "retired"],
    "storage_box": ["storage box", "box", "storage"],
    "bags": ["# bags", "bags", "no. bags"],
    "status": ["status"],
    "tags": ["tags", "storage tags"],
    "notes": ["notes"],
}


def _map_headers(headers):
    m = {}
    for i, h in enumerate(headers):
        hn = h.strip().lower()
        for field, aliases in HEADER_ALIASES.items():
            if field in m:
                continue
            if hn in aliases or (field == "value" and hn.startswith("value")):
                m[field] = i
                break
    return m


@app.post("/api/import/csv")
async def import_csv(file: UploadFile, request: Request):
    raw = await file.read()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):  # Excel on Windows often saves cp1252 (£ as 0xA3)
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    if not rows:
        raise HTTPException(400, "Empty file")
    m = _map_headers(rows[0])
    if "set_number" not in m and "title" not in m:
        raise HTTPException(400, "Couldn't find a 'Set Number' or 'Title' column")
    update_existing = request.query_params.get("update", "0") == "1"
    existing = {r["set_number"]: r for r in db.q("SELECT id, set_number, value_source FROM sets")}
    added = skipped = updated = 0
    for row in rows[1:]:
        get = lambda f: row[m[f]].strip() if f in m and m[f] < len(row) else ""
        num, title = get("set_number"), get("title")
        if not num or not title:  # totals rows etc.
            continue
        num = providers.short_number(num)
        value = money(get("value"))
        value = value if value else None  # £0.00 means "unknown" in most sheets
        box = get("storage_box")
        tags = [t.strip() for t in get("tags").split(";") if t.strip()]
        if box:
            tags.append(box if not box.isdigit() else f"Box {box}")
        status = get("status").lower()
        status = {"in storage": "storage", "stored": "storage", "sealed": "boxed", "new": "boxed"}.get(status, status)
        retired = get("retired").lower()
        data = {
            "set_number": num,
            "title": title,
            "theme": get("theme"),
            "subtheme": get("subtheme"),
            "pieces": get("pieces") or None,
            "rrp": money(get("rrp")),
            "paid": money(get("paid")) if get("paid") else None,
            "year": get("year") or None,
            "retired": None if not retired else retired.startswith("y"),
            "bags": money(get("bags")) if get("bags") else None,
            "notes": get("notes"),
        }
        if num in existing:
            if not update_existing:
                skipped += 1
                continue
            ex = existing[num]
            # Only overwrite with columns that have something in them; keep API values and manual tweaks
            patch = {k: v for k, v in data.items() if v not in (None, "") and k != "set_number"}
            if status in STATUSES:  # a Storage Box alone never moves a set you've since put on display
                patch["status"] = status
            if value is not None and ex["value_source"] in (None, "import"):
                patch["value_new"] = patch["value_used"] = value
            patch = clean(patch)
            if value is not None and ex["value_source"] in (None, "import"):
                patch["value_source"] = "import"
            if patch:
                with db.tx() as c:
                    c.execute(f"UPDATE sets SET {','.join(f'{k}=?' for k in patch)} WHERE id=?",
                              [*patch.values(), ex["id"]])
            if tags:
                current = [t["name"] for t in db.q(
                    "SELECT t.name FROM set_tags st JOIN tags t ON t.id=st.tag_id WHERE st.set_id=?", (ex["id"],))]
                set_tags(ex["id"], current + [t for t in tags if t.lower() not in {c.lower() for c in current}])
            updated += 1
            continue
        data["status"] = status if status in STATUSES else ("storage" if box else "displayed")
        if value is not None:
            # A sheet value is a single manual figure: use it for both until the first API refresh
            data["value_new"] = data["value_used"] = value
            data["value_source"] = "import"
        sid = insert_set(data, tags)
        if value is not None:
            record_history(sid, value, value)
        existing[num] = {"id": sid, "set_number": num, "value_source": "import" if value is not None else None}
        added += 1
    snapshot_collection()
    return {"added": added, "skipped": skipped, "updated": updated}


EXPORT_COLS = [
    ("Set Number", "set_number"), ("Title", "title"), ("Theme", "theme"), ("Subtheme", "subtheme"),
    ("Pieces", "pieces"), ("Minifigs", "minifigs"), ("RRP", "rrp"), ("Paid", "paid"), ("Spent", "spent"),
    ("Value", "value"), ("Value New", "value_new"), ("Value Used", "value_used"),
    ("Value Override", "value_override"), ("Released", "year"), ("Retired?", "retired"),
    ("Status", "status"), ("Tags", "tags"), ("# Bags", "bags"), ("Notes", "notes"),
]


@app.get("/api/export/csv")
def export_csv():
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([h for h, _ in EXPORT_COLS])
    for s in decorate(db.q("SELECT * FROM sets ORDER BY theme, set_number")):
        row = []
        for _, k in EXPORT_COLS:
            v = s.get(k)
            if k == "tags":
                v = "; ".join(t["name"] for t in v)
            elif k in ("rrp", "paid", "spent", "value", "value_new", "value_used", "value_override") and v is not None:
                v = f"{v:.2f}"
            elif k == "retired":
                v = "" if v is None else ("Yes" if v else "No")
            row.append("" if v is None else v)
        w.writerow(row)
    return Response(
        buf.getvalue(), media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="lego-sets-{date.today()}.csv"'},
    )


@app.get("/api/backup")
def backup():
    data = {
        "app": "legotracker", "version": 1, "exported": datetime.now().isoformat(),
        "settings": {k: v for k, v in settings_dict(mask=False).items() if k in SETTING_KEYS and not k.startswith("key_")},
        "sets": db.q("SELECT * FROM sets"),
        "tags": db.q("SELECT * FROM tags"),
        "set_tags": db.q("SELECT * FROM set_tags"),
        "value_history": db.q("SELECT * FROM value_history"),
        "collection_history": db.q("SELECT * FROM collection_history"),
    }
    return Response(
        json.dumps(data, indent=1), media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="legotracker-backup-{date.today()}.json"'},
    )


@app.post("/api/restore")
async def restore(file: UploadFile):
    data = json.loads(await file.read())
    if data.get("app") != "legotracker":
        raise HTTPException(400, "Not a LegoTracker backup")
    with db.tx() as c:
        for t in ("set_tags", "value_history", "collection_history", "sets", "tags"):
            c.execute(f"DELETE FROM {t}")
        for table in ("sets", "tags", "set_tags", "value_history", "collection_history"):
            for row in data.get(table, []):
                cols = list(row.keys())
                c.execute(f"INSERT INTO {table}({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                          [row[k] for k in cols])
    for k, v in (data.get("settings") or {}).items():
        if k in SETTING_KEYS:
            db.set_setting(k, v)
    return {"ok": True, "sets": len(data.get("sets", []))}


@app.post("/api/remove-all")
def remove_all():
    with db.tx() as c:
        for t in ("set_tags", "value_history", "collection_history", "sets", "tags"):
            c.execute(f"DELETE FROM {t}")
    return {"ok": True}


@app.post("/api/factory-reset")
async def factory_reset(request: Request):
    body = await request.json()
    if body.get("confirm") != "RESET":
        raise HTTPException(400, "Type RESET to confirm")
    with db.tx() as c:
        for t in ("set_tags", "value_history", "collection_history", "sets", "tags", "settings"):
            c.execute(f"DELETE FROM {t}")
        c.execute("DELETE FROM sqlite_sequence")
    with db._lock:
        db._conn.execute("VACUUM")
    for f in os.listdir(db.IMAGE_DIR):
        try:
            os.remove(os.path.join(db.IMAGE_DIR, f))
        except OSError:
            pass
    refresh_state.update(running=False, done=0, total=0, message="", errors=[])
    request.session.clear()
    log.warning("Factory reset: all data removed")
    return {"ok": True}


# ----------------------------------------------------------------- images
_img_locks: dict[str, asyncio.Lock] = {}


@app.get("/api/image/{sid}")
async def image(sid: int):
    s = db.q1("SELECT set_number, image_url FROM sets WHERE id=?", (sid,))
    if not s:
        raise HTTPException(404)
    url_key = hashlib.md5((s["image_url"] or s["set_number"]).encode()).hexdigest()[:10]
    path = os.path.join(db.IMAGE_DIR, f"{re.sub(r'[^A-Za-z0-9-]', '_', s['set_number'])}-{url_key}.img")
    miss = path + ".miss"
    headers = {"Cache-Control": "public, max-age=604800"}
    if os.path.exists(path):
        return FileResponse(path, media_type="image/jpeg", headers=headers)
    if os.path.exists(miss) and (datetime.now().timestamp() - os.path.getmtime(miss)) < 86400:
        raise HTTPException(404)
    lock = _img_locks.setdefault(path, asyncio.Lock())
    async with lock:
        if os.path.exists(path):
            return FileResponse(path, media_type="image/jpeg", headers=headers)
        full = providers.full_number(s["set_number"]) if s["set_number"] else ""
        urls = ([s["image_url"]] if s["image_url"] else []) + (
            [u.format(full=full) for u in providers.IMAGE_FALLBACKS] if full else []
        )
        async with httpx.AsyncClient(timeout=10, follow_redirects=True, headers={"User-Agent": providers.UA}) as cl:
            for u in urls:
                try:
                    r = await cl.get(u)
                    if r.status_code == 200 and r.headers.get("content-type", "").startswith("image"):
                        with open(path, "wb") as f:
                            f.write(r.content)
                        return Response(r.content, media_type=r.headers["content-type"], headers=headers)
                except Exception:
                    continue
        open(miss, "w").close()
    raise HTTPException(404)


# ---------------------------------------------------------------- frontend
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/{path:path}")
def index(path: str):
    return FileResponse(os.path.join(STATIC, "index.html"), headers={"Cache-Control": "no-cache"})
