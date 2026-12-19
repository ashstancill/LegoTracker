"""Regenerate the README screenshots from a running demo instance.

    DATA_DIR=./demo-data python scripts/demo_data.py
    DATA_DIR=./demo-data uvicorn app.main:app --port 8000 &
    python scripts/screenshots.py http://localhost:8000      # needs: pip install playwright && playwright install chromium
"""
import asyncio
import os
import sys

from playwright.async_api import async_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
OUT = os.path.join(os.path.dirname(__file__), "..", "docs")
CHROME = os.environ.get("CHROME")


async def shoot(p, scheme):
    b = await p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"]) if CHROME else await p.chromium.launch()
    ctx = await b.new_context(viewport={"width": 1440, "height": 960}, device_scale_factor=2, color_scheme=scheme)
    pg = await ctx.new_page()
    sfx = "" if scheme == "light" else "-dark"
    await pg.goto(URL)
    await pg.evaluate("localStorage.clear()")
    await pg.reload()
    await pg.wait_for_selector(".card")
    await pg.wait_for_timeout(800)
    await pg.screenshot(path=f"{OUT}/grid{sfx}.png")
    if scheme == "dark":
        return await b.close()
    await pg.click(".card:has-text('Grand Piano')")
    await pg.wait_for_timeout(700)
    await pg.screenshot(path=f"{OUT}/set-detail.png")
    await pg.evaluate("document.querySelector('.backdrop').scrollTo(0, document.querySelector('#info').offsetTop - 40)")
    await pg.wait_for_timeout(300)
    await pg.screenshot(path=f"{OUT}/set-info.png")
    await pg.keyboard.press("Escape")
    await pg.click("[data-s='wishlist']")
    await pg.wait_for_timeout(500)
    await pg.screenshot(path=f"{OUT}/wishlist.png")
    sp = await ctx.new_page()
    await sp.set_viewport_size({"width": 1200, "height": 900})
    await sp.goto(URL + "/share/demo-wishlist")
    await sp.wait_for_timeout(800)
    await sp.screenshot(path=f"{OUT}/wishlist-share.png")
    await sp.close()
    await pg.click("[data-s='storage']")
    await pg.select_option("#f-group", "tag")
    await pg.click("[data-l='list']")
    await pg.wait_for_timeout(500)
    await pg.screenshot(path=f"{OUT}/storage-list.png")
    await pg.click("[data-l='grid']")
    await pg.click("[data-s='all']")
    await pg.select_option("#f-group", "theme")
    await pg.click("#b-add")
    await pg.fill("#lk-num", "10497")
    await pg.wait_for_timeout(300)
    await pg.screenshot(path=f"{OUT}/add-set.png")
    await pg.keyboard.press("Escape")
    m = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, color_scheme="light")
    mp = await m.new_page()
    await mp.goto(URL)
    await mp.wait_for_selector(".card")
    await mp.evaluate("window.scrollTo(0, document.querySelector('.group').offsetTop - 70)")
    await mp.wait_for_timeout(600)
    await mp.screenshot(path=f"{OUT}/mobile.png")
    await b.close()


async def main():
    async with async_playwright() as p:
        await shoot(p, "light")
        await shoot(p, "dark")

asyncio.run(main())
