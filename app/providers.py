"""Lookups against BrickLink, BrickEconomy, Brickset and Rebrickable.

Every provider is optional; each needs its own API key entered in Settings.
- BrickLink: market value from the price guide (average sold price, new + used). Free account;
  OAuth 1.0 keys tied to the IP address the server calls from.
- BrickEconomy: current market value (new + used), RRP, theme, retired status. Needs Premium.
- Brickset: names, theme/subtheme, pieces, regional RRP, images.
- Rebrickable: name, year, pieces, images, theme tree (good fallback).
"""
import base64
import hashlib
import hmac
import json
import secrets
import time
from datetime import date
from urllib.parse import quote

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
    mm = d.get("market_momentum") or {}
    info = {
        "released_date": d.get("released_date"),
        "retired_date": d.get("retired_date"),
        "availability": d.get("availability"),
        "rrp_regions": {k: _num(d.get(f"retail_price_{k.lower()}")) for k in ("US", "UK", "CA", "EU", "AU")
                        if _num(d.get(f"retail_price_{k.lower()}"))},
        "ean": d.get("ean"),
        "upc": d.get("upc"),
        "minifig_ids": d.get("minifigs") or None,
        "value_used_low": _num(d.get("current_value_used_low")),
        "value_used_high": _num(d.get("current_value_used_high")),
        "forecast_2y": _num(d.get("forecast_value_new_2_years")),
        "forecast_5y": _num(d.get("forecast_value_new_5_years")),
        "growth_last_year": _num(d.get("rolling_growth_lastyear") if d.get("rolling_growth_lastyear") is not None
                                 else d.get("rolling_growth_12months")),
        "momentum": (mm.get("reading") or mm.get("stage")) if isinstance(mm, dict) else None,
        "value_currency": d.get("currency"),
    }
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
        "history_new": events_history(d.get("price_events_new")),
        "history_used": [],
        "info": info,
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
    lc = s.get("LEGOCom") or {}
    dims = s.get("dimensions") or {}
    bc = s.get("barcode") or {}
    rating = _num(s.get("rating"))
    info = {
        "released_date": s.get("launchDate") or lego.get("dateFirstAvailable"),
        "retired_date": s.get("exitDate") or lego.get("dateLastAvailable"),
        "availability": s.get("availability"),
        "rrp_regions": {k: _num((lc.get(src) or {}).get("retailPrice"))
                        for k, src in (("US", "US"), ("UK", "UK"), ("CA", "CA"), ("EU", "DE"))
                        if _num((lc.get(src) or {}).get("retailPrice"))},
        "ean": bc.get("EAN"),
        "upc": bc.get("UPC"),
        "age_min": (s.get("ageRange") or {}).get("min"),
        "dimensions_cm": [dims.get(k) for k in ("width", "depth", "height")] if dims.get("height") else None,
        "weight_kg": _num(dims.get("weight")),
        "packaging": s.get("packagingType") if s.get("packagingType") not in (None, "{Not specified}") else None,
        "rating": rating if rating else None,
        "brickset_url": s.get("bricksetURL"),
    }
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
        "info": info,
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
        "info": {"rebrickable_url": s.get("set_url")},
    }


# --------------------------------------------------------------------- history
def weekly_history(details, weeks: int = 26):
    """Turn individual sales [{quantity, unit_price, date_ordered}] into weekly average prices
    [(monday 'YYYY-MM-DD', price)], oldest first, so a new install has a value history straight away."""
    from datetime import datetime, timedelta
    buckets: dict[str, list[float]] = {}
    cutoff = (date.today() - timedelta(weeks=weeks)).isoformat()
    for x in details or []:
        try:
            d = datetime.fromisoformat(str(x.get("date_ordered", ""))[:10]).date()
            price = float(x.get("unit_price"))
            qty = max(1, int(x.get("quantity") or 1))
        except (TypeError, ValueError):
            continue
        monday = (d - timedelta(days=d.weekday())).isoformat()
        if monday < cutoff or monday >= date.today().isoformat():
            continue
        b = buckets.setdefault(monday, [0.0, 0])
        b[0] += price * qty
        b[1] += qty
    return [(k, round(v[0] / v[1], 2)) for k, v in sorted(buckets.items()) if v[1]]


def events_history(events):
    """Best-effort read of BrickEconomy's price_events_new: a list of dated prices."""
    out = []
    for e in events or []:
        if not isinstance(e, dict):
            continue
        dk = next((k for k in e if "date" in k.lower()), None)
        vk = next((k for k in e if k.lower() in ("value", "price", "amount", "value_new")), None)
        if not dk or not vk:
            continue
        try:
            out.append((str(e[dk])[:10], round(float(e[vk]), 2)))
        except (TypeError, ValueError):
            continue
    return sorted(out)


# ------------------------------------------------------------------- BrickLink
BL_API = "https://api.bricklink.com/api/store/v1"
# region: (country_code, wider region to fall back to)
BL_REGIONS = {
    "UK": ("UK", "europe"),
    "US": ("US", "north_america"),
    "CA": ("CA", "north_america"),
    "EU": (None, "eu"),
    "AU": ("AU", "oceania"),
}


def _pct(v) -> str:
    return quote(str(v), safe="~-._")


def oauth1_header(method, url, params, consumer_key, consumer_secret, token, token_secret,
                  nonce=None, timestamp=None):
    """OAuth 1.0a HMAC-SHA1 Authorization header (RFC 5849)."""
    oauth = {
        "oauth_consumer_key": consumer_key,
        "oauth_nonce": nonce or secrets.token_hex(12),
        "oauth_signature_method": "HMAC-SHA1",
        "oauth_timestamp": str(timestamp or int(time.time())),
        "oauth_token": token,
        "oauth_version": "1.0",
    }
    allp = sorted((_pct(k), _pct(v)) for k, v in {**params, **oauth}.items())
    base = "&".join([method.upper(), _pct(url), _pct("&".join(f"{k}={v}" for k, v in allp))])
    key = f"{_pct(consumer_secret)}&{_pct(token_secret)}"
    oauth["oauth_signature"] = base64.b64encode(hmac.new(key.encode(), base.encode(), hashlib.sha1).digest()).decode()
    return "OAuth " + ", ".join(f'{_pct(k)}="{_pct(v)}"' for k, v in sorted(oauth.items()))


async def _bl_get(client, creds, path, params=None):
    url = f"{BL_API}{path}"
    params = {k: v for k, v in (params or {}).items() if v is not None}
    hdr = oauth1_header("GET", url, params, *creds)
    r = await client.get(url, params=params, headers={"Authorization": hdr, "User-Agent": UA})
    j = r.json() if r.content else {}
    meta = j.get("meta") or {}
    code = meta.get("code", r.status_code)
    if code == 429 or "exceed" in (meta.get("description") or "").lower():
        raise QuotaExceeded(meta.get("description") or "BrickLink daily limit")
    if code == 404 or meta.get("message") == "RESOURCE_NOT_FOUND":
        return None
    if code != 200:
        raise RuntimeError(f"BrickLink {code}: {meta.get('description') or meta.get('message') or r.text[:120]}")
    return j.get("data")


async def _bl_price(client, creds, num, cond, currency, country, wider):
    """Average price over the last 6 months of sales; falls back to a wider region, then current listings.
    Returns (value, stats)."""
    attempts = []
    if country:
        attempts.append(("sold", {"country_code": country}))
    attempts.append(("sold", {"region": wider}))
    if country:
        attempts.append(("stock", {"country_code": country}))
    attempts.append(("stock", {"region": wider}))
    for guide, where in attempts:
        d = await _bl_get(client, creds, f"/items/SET/{full_number(num)}/price", {
            "guide_type": guide, "new_or_used": cond, "currency_code": currency, "vat": "Y", **where,
        })
        if d is None:
            return None, None
        avg = _num(d.get("qty_avg_price")) or _num(d.get("avg_price"))
        qty = int(d.get("total_quantity") or d.get("unit_quantity") or 0)
        if avg and qty > 0:
            return round(avg, 2), {
                "history": weekly_history(d.get("price_detail")) if guide == "sold" else [],
                "avg": round(avg, 2), "min": _num(d.get("min_price")), "max": _num(d.get("max_price")),
                "qty": qty, "kind": guide, "where": where.get("country_code") or where.get("region"),
            }
    return None, None


async def bricklink(client: httpx.AsyncClient, creds, num: str, region: str = "UK"):
    """creds = (consumer_key, consumer_secret, token, token_secret)."""
    currency = REGIONS.get(region, REGIONS["UK"])[0]
    country, wider = BL_REGIONS.get(region, BL_REGIONS["UK"])
    item = await _bl_get(client, creds, f"/items/SET/{full_number(num)}")
    if not item:
        return None
    vn, sn = await _bl_price(client, creds, num, "N", currency, country, wider)
    vu, su = await _bl_price(client, creds, num, "U", currency, country, wider)
    img = item.get("image_url") or ""
    if img.startswith("//"):
        img = "https:" + img
    return {
        "title": item.get("name"),
        "year": item.get("year_released"),
        "image_url": img or None,
        "value_new": vn,
        "value_used": vu,
        "retired": None,
        "history_new": (sn or {}).pop("history", None) or [],
        "history_used": (su or {}).pop("history", None) or [],
        "info": {"bl_new": sn, "bl_used": su, "bl_currency": currency},
    }


# ---------------------------------------------------------------------- merged
async def lookup(num: str, keys: dict, region: str = "UK"):
    """Ask every configured provider, merge. Brickset > BrickEconomy > Rebrickable for catalogue data."""
    results, errors = {}, {}
    async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True) as client:
        for name, fn in (("brickset", brickset), ("brickeconomy", brickeconomy), ("rebrickable", rebrickable),
                         ("bricklink", bricklink)):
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
    order = ["brickset", "brickeconomy", "rebrickable", "bricklink"]
    for field in ("title", "theme", "subtheme", "pieces", "minifigs", "year", "retired", "rrp", "image_url"):
        for p in order:
            v = results.get(p, {}).get(field)
            if v not in (None, ""):
                merged[field] = v
                break
    be = results.get("brickeconomy") or {}
    bl = results.get("bricklink") or {}
    merged["value_new"] = be.get("value_new") if be.get("value_new") is not None else bl.get("value_new")
    merged["value_used"] = be.get("value_used") if be.get("value_used") is not None else bl.get("value_used")
    merged["value_source"] = "brickeconomy" if be.get("value_new") is not None else ("bricklink" if bl else None)
    merged["info"] = merge_info({}, *[results.get(p, {}).get("info") or {} for p in
                                      ("brickeconomy", "brickset", "bricklink", "rebrickable")])
    merged["sources"] = list(results.keys())
    merged["errors"] = errors
    merged["found"] = bool(results)
    return merged


def merge_info(base: dict, *newer: dict) -> dict:
    """Merge info dicts. Earlier arguments in `newer` win over later ones; anything new wins over `base`.
    Empty values never overwrite; rrp_regions merge per region."""
    out = dict(base or {})
    fresh: dict = {}
    for d in newer:
        for k, v in (d or {}).items():
            if v in (None, "", [], {}):
                continue
            if k == "rrp_regions":
                cur = dict(fresh.get(k) or {})
                for rk, rv in v.items():
                    cur.setdefault(rk, rv)
                fresh[k] = cur
            elif k not in fresh:
                fresh[k] = v
    for k, v in fresh.items():
        if k == "rrp_regions":
            out[k] = {**(out.get(k) or {}), **v}
        else:
            out[k] = v
    return out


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
        if provider == "bricklink":
            creds = key if isinstance(key, (list, tuple)) else None
            if not creds or not all(creds):
                return False, "All four BrickLink values are needed"
            try:
                item = await _bl_get(client, creds, "/items/SET/10497-1")
            except RuntimeError as e:
                msg = str(e)
                if "401" in msg or "IP" in msg.upper():
                    msg += " (check the four values, and that the token's IP matches this server's public IP)"
                return False, msg
            return bool(item), "Keys OK" if item else "Unexpected reply"
        if provider == "brickeconomy":
            r = await client.get(
                "https://www.brickeconomy.com/api/v1/set/10274-1",
                params={"currency": "GBP"},
                headers={"x-apikey": key, "accept": "application/json", "User-Agent": UA},
            )
            if r.status_code == 200:
                return True, "Key OK (uses 1 of your daily calls)"
            if r.status_code in (401, 403):
                return False, f"HTTP {r.status_code}. The API needs BrickEconomy Premium"
            try:
                return False, r.json().get("message") or r.json().get("error") or f"HTTP {r.status_code}"
            except Exception:
                return False, f"HTTP {r.status_code}"
    return False, "Unknown provider"


IMAGE_FALLBACKS = [
    "https://images.brickset.com/sets/images/{full}.jpg",
    "https://cdn.rebrickable.com/media/sets/{full}.jpg",
]
