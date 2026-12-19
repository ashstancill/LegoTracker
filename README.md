# LegoTracker

A self-hosted tracker for a LEGO collection. It keeps what you spent, what the collection is worth now, and where every set lives.

![Collection grid](docs/grid.png)

- **Image grid or list**, sort by theme, value, gain, pieces, year and more, and group by theme, status, storage tag, year or retired status.
- **Add by set number.** Type the number off the box and the name, theme, subtheme, pieces, RRP, year, retired status, image and current value fill in.
- **Spending:** RRP by default, or tick *I paid a different amount* to record what you actually paid.
- **Values:** updated daily from BrickEconomy. Sealed sets use the new price and opened sets the used price (you can change this). You can also fix a value by hand.
- **Status:** Boxed, Unboxed, Displayed or In storage, plus free-form **storage tags** ("Box 3", "Loft") and a bag count.
- **History:** collection value and per-set value over time.
- **CSV import and export**, JSON backup and restore, an optional password, and a setup wizard.

## Screenshots

| Set details | Storage view |
| --- | --- |
| ![Set details: status, storage tags, paid vs RRP, value history](docs/set-detail.png) | ![List view filtered to In storage](docs/storage-list.png) |
| **Add by set number** | **Dark mode** |
| ![Adding a set by number](docs/add-set.png) | ![Dark mode](docs/grid-dark.png) |

<p align="center"><img src="docs/mobile.png" width="300" alt="Mobile layout"></p>

<sub>Screenshots use a made-up demo collection (`scripts/demo_data.py`). Box art is replaced by theme-coloured placeholders here; a live install shows real box images.</sub>

## Data sources

Every source is optional and free. Add keys in the setup wizard or in **Settings → Data sources**.

| Source | Used for | Key |
| --- | --- | --- |
| [BrickEconomy](https://www.brickeconomy.com/api) | Current value (new/used), RRP, retired status | 100 calls/day |
| [Brickset](https://brickset.com/tools/webservices/requestkey) | Names, theme/subtheme, pieces, regional RRP, images | Free with an account |
| [Rebrickable](https://rebrickable.com/api/) | Fallback for names, pieces, year and images | Free with an account |

Without any keys, you fill in set details yourself. Images still load from public set image URLs where available, and are cached in the data folder.

The daily value update uses one BrickEconomy call per set. If a collection is larger than the daily allowance, the update stops at the limit and carries on the next day.

## Run it

```yaml
services:
  legotracker:
    image: ghcr.io/ashstancill/legotracker:latest
    container_name: legotracker
    restart: unless-stopped
    user: "1000:1000"
    ports:
      - "8716:8000"
    environment:
      - TZ=Europe/London
      # - APP_PASSWORD=change-me   # optional; overrides the password set in the app
    volumes:
      - ./data:/data
```

Create the data folder first so it's owned by the right user (`mkdir data`), then open `http://<host>:8716`.

Everything lives in `/data`: `legotracker.db` (SQLite), `images/` (cached box art) and `secret.key` (session signing).

## Importing a spreadsheet

Import from the setup wizard, or later from **Settings → Import & backup → Import CSV**. Columns are matched by name, in any order, and any you don't have can be left out. It recognises: `Set Number`, `Title`, `Theme`, `Subtheme`, `Pieces`, `RRP`, `Paid`, `Value…` (e.g. `Value 2026`), `Released`/`Year`, `Retired?`, `Status`, `Storage Box`, `# Bags`, `Tags` (`;`-separated) and `Notes`. See [`app/static/example.csv`](app/static/example.csv).

- Google Sheets and Excel exports both work: UTF-8 or Windows encoding, comma or semicolon separated.
- Currency symbols and thousands separators are handled.
- `Status` accepts Boxed, Unboxed, Displayed or In storage.
- A value of `0` is treated as *unknown*.
- A numeric `Storage Box` becomes a `Box N` tag and puts the set *In storage*.
- Rows without a set number and title (such as totals rows) are skipped.
- Set numbers you already have are skipped, unless you tick **Update sets I already have**. Then the sheet's filled-in columns update those sets and its tags are added. Values fetched from BrickEconomy, and any status you've changed, are kept unless the sheet has a `Status` column.

## Development

```bash
pip install -r requirements.txt
DATA_DIR=./data uvicorn app.main:app --reload --port 8000
```

For a demo collection: `DATA_DIR=./demo-data python scripts/demo_data.py`. To regenerate the README screenshots, run `scripts/screenshots.py`, which needs Playwright.

The backend is FastAPI with SQLite. The frontend is plain HTML, CSS and JavaScript in `app/static/` with no build step. Each push to `main` builds a multi-arch image to GHCR.

## Licence

MIT
