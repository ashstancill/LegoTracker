"""Lookups against BrickEconomy, Brickset and Rebrickable.

Every provider is optional; each needs its own (free) API key entered in Settings.
- BrickEconomy: current market value (new + used), RRP, theme, retired status.
- Brickset: names, theme/subtheme, pieces, regional RRP, images.
- Rebrickable: name, year, pieces, images, theme tree (good fallback).
"""
import json
from datetime import date

import httpx

UA = "LegoTracker/1.0 (self-hosted LEGO collection tracker)"
TIMEOUT = httpx.Timeout(15.0)

REGIONS = {
    # region: (currency code, symbol, brickset LEGOCom key, brickeconomy rrp field)
    "UK": ("GBP", "£", "UK", "retail_price_uk"),
    "US": ("USD", "$", "US", "retail_price_us"),
    "CA": ("CAD", "$", "CA", "retail_price_ca"),
    "EU": ("EUR", "€", "DE", "retail_price_eu"),
    "AU": ("AUD", "$", "AU", "retail_price_au"),
}


class QuotaExceeded(Exception):
    pass


def full_number(num: str) -> str:
    num = str(num).strip()
    return num if "-" in num else f"{num}-1"


def short_number(num: str) -> str:
    num = str(num).strip()
    return num[:-2] if num.endswith("-1") else num


def _num(v):
    try:
        if v is None or v == "":
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- BrickEconomy
async def brickeconomy(client: httpx.AsyncClient, key: str, num: str, region: str = "UK"):
    currency, _, _, rrp_field = REGIONS.get(region, REGIONS["UK"])
    r = await client.get(
        f"https://www.brickeconomy.com/api/v1/set/{full_number(num)}",
        params={"currency": currency},
        headers={"x-apikey": key, "accept": "application/json", "User-Agent": UA},
    )
    if r.status_code == 429:
        raise QuotaExceeded(r.json().get("error", "quota") if r.content else "quota")
    if r.status_code == 404:
        return None
    r.raise_for_status()
    d = (r.json() or {}).get("data") or {}
    if not d:
        return None
    retired = d.get("retired")
    year = d.get("year")
    return {
        "title": d.get("name"),
        "theme": d.get("theme"),
        "subtheme": d.get("subtheme"),
        "pieces": d.get("pieces_count"),
        "minifigs": d.get("minifigs_count"),
        "year": int(year) if year else None,
        "retired": None if retired is None else bool(retired),
        "rrp": _num(d.get(rrp_field)),
        "value_new": _num(d.get("current_value_new")),
        "value_used": _num(d.get("current_value_used")),
    }


# -------------------------------------------------------------------- Brickset
async def brickset(client: httpx.AsyncClient, key: str, num: str, region: str = "UK"):
    _, _, bs_region, _ = REGIONS.get(region, REGIONS["UK"])
    r = await client.get(
        "https://brickset.com/api/v3.asmx/getSets",
        params={"apiKey": key, "userHash": "", "params": json.dumps({"setNumber": full_number(num)})},
        headers={"User-Agent": UA},
    )
    r.raise_for_status()
    j = r.json()
    if j.get("status") != "success" or not j.get("sets"):
        if j.get("status") == "error" and "limit" in (j.get("message") or "").lower():
            raise QuotaExceeded(j.get("message"))
        return None
    s = j["sets"][0]
    lego = (s.get("LEGOCom") or {}).get(bs_region) or {}
    last = lego.get("dateLastAvailable")
    availability = (s.get("availability") or "").lower()
    retired = None
    if "retired" in availability:
        retired = True
    elif last:
        retired = last[:10] < date.today().isoformat()
    elif lego.get("dateFirstAvailable"):
        retired = False
    img = (s.get("image") or {}).get("imageURL")
    return {
        "title": s.get("name"),
        "theme": s.get("theme"),
        "subtheme": s.get("subtheme"),
        "pieces": s.get("pieces"),
        "minifigs": s.get("minifigs"),
        "year": s.get("year"),
        "retired": retired,
        "rrp": _num(lego.get("retailPrice")),
        "image_url": img,
    }


# ----------------------------------------------------------------- Rebrickable
_theme_cache: dict[int, dict] = {}


async def _rb_theme(client, key, tid):
    if tid in _theme_cache:
        return _theme_cache[tid]
    r = await client.get(
        f"https://rebrickable.com/api/v3/lego/themes/{tid}/",
        headers={"Authorization": f"key {key}", "User-Agent": UA},
    )
    if r.status_code != 200:
        return None
    _theme_cache[tid] = r.json()
    return _theme_cache[tid]


async def rebrickable(client: httpx.AsyncClient, key: str, num: str, region: str = "UK"):
    r = await client.get(
        f"https://rebrickable.com/api/v3/lego/sets/{full_number(num)}/",
        headers={"Authorization": f"key {key}", "User-Agent": UA},
    )
    if r.status_code == 404:
        return None
    if r.status_code == 429:
        raise QuotaExceeded("rebrickable throttled")
    r.raise_for_status()
    s = r.json()
    theme = subtheme = None
    if s.get("theme_id"):
        t = await _rb_theme(client, key, s["theme_id"])
        if t:
            if t.get("parent_id"):
                p = await _rb_theme(client, key, t["parent_id"])
                theme, subtheme = (p or {}).get("name"), t.get("name")
            else:
                theme = t.get("name")
    return {
        "title": s.get("name"),
        "theme": theme,
        "subtheme": subtheme,
        "pieces": s.get("num_parts"),
        "year": s.get("year"),
        "image_url": s.get("set_img_url"),
    }


# ---------------------------------------------------------------------- merged
async def lookup(num: str, keys: dict, region: str = "UK"):
    """Ask every configured provider, merge. Brickset > BrickEconomy > Rebrickable for catalogue data."""
    results, errors = {}, {}
    async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True) as client:
        for name, fn in (("brickset", brickset), ("brickeconomy", brickeconomy), ("rebrickable", rebrickable)):
            k = keys.get(name)
            if not k:
                continue
            try:
                res = await fn(client, k, num, region)
                if res:
                    results[name] = res
            except QuotaExceeded as e:
                errors[name] = f"Daily limit reached ({e})"
            except Exception as e:  # network / auth problems shouldn't kill the lookup
                errors[name] = str(e)[:200]

    merged = {"set_number": short_number(num)}
    order = ["brickset", "brickeconomy", "rebrickable"]
    for field in ("title", "theme", "subtheme", "pieces", "minifigs", "year", "retired", "rrp", "image_url"):
        for p in order:
            v = results.get(p, {}).get(field)
            if v not in (None, ""):
                merged[field] = v
                break
    be = results.get("brickeconomy") or {}
    merged["value_new"] = be.get("value_new")
    merged["value_used"] = be.get("value_used")
    merged["sources"] = list(results.keys())
    merged["errors"] = errors
    merged["found"] = bool(results)
    return merged


async def test_key(provider: str, key: str):
    async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True) as client:
        if provider == "brickset":
            r = await client.get("https://brickset.com/api/v3.asmx/checkKey", params={"apiKey": key})
            j = r.json()
            return j.get("status") == "success", j.get("message", "Key OK")
        if provider == "rebrickable":
            r = await client.get(
                "https://rebrickable.com/api/v3/lego/sets/10274-1/", headers={"Authorization": f"key {key}"}
            )
            return r.status_code == 200, "Key OK" if r.status_code == 200 else f"HTTP {r.status_code}"
        if provider == "brickeconomy":
            r = await client.get(
                "https://www.brickeconomy.com/api/v1/set/10274-1",
                params={"currency": "GBP"},
                headers={"x-apikey": key, "accept": "application/json", "User-Agent": UA},
            )
            if r.status_code == 200:
                return True, "Key OK (uses 1 of your daily calls)"
            try:
                return False, r.json().get("message") or r.json().get("error") or f"HTTP {r.status_code}"
            except Exception:
                return False, f"HTTP {r.status_code}"
    return False, "Unknown provider"


IMAGE_FALLBACKS = [
    "https://images.brickset.com/sets/images/{full}.jpg",
    "https://cdn.rebrickable.com/media/sets/{full}.jpg",
]
