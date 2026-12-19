# LegoTracker

A self-hosted tracker for a LEGO collection. It keeps what you spent, what the collection is worth now, and where every set lives.

![Collection grid](docs/grid.png)

- **Image grid or list**, sort by theme, value, gain, pieces, year and more, and group by theme, status, storage tag, year or retired status. Groups can be **Compact** (each group is a panel sized to its sets, with small groups side by side) or **Rows** (each group full width).
- **Add by set number.** Type the number off the box and the name, theme, subtheme, pieces, RRP, year, retired status, image and current value fill in.
- **Spending:** RRP by default, or tick *I paid a different amount* to record what you actually paid.
- **Values:** updated daily from BrickLink's price guide (or BrickEconomy, with Premium). Sealed sets use the new price and opened sets the used price (you can change this). You can also fix a value by hand.
- **Status:** Boxed, Unboxed, Displayed or In storage, plus free-form **storage tags** ("Box 3", "Loft") and a bag count.
- **Wishlist:** sets you want, kept out of every total. When you buy one, **I bought it** moves it into your collection with what you paid and the date.
- **Share your wishlist** with a private read-only link (turn it on, off or change it any time), or save it as a PDF. It shows RRP, the lowest recent BrickLink price and links to shops.
- **Set info:** each set shows regional RRPs, new and used value, growth, forecasts (BrickEconomy), recent BrickLink sales, release and retirement dates, age, box size, weight, barcodes and shop links.
- **Values for new sets fetch straight away**, at the new price for boxed and wishlist sets and the used price for opened ones.
- **History:** a full-width collection value chart (worth vs spent, 1M/6M/1Y/All), plus per-set value history. With BrickLink connected, the first value update also fills in about 6 months of weekly values from recent sales, so a new install has a chart straight away. These past points are marked as estimates.
- **CSV import and export**, JSON backup and restore, an optional password, a setup wizard, and a full reset (type `RESET` to confirm) that returns to the wizard.

## Screenshots

| Set details | Set info |
| --- | --- |
| ![Set details: status, storage tags, paid vs RRP, value history](docs/set-detail.png) | ![Set info: regional RRP, growth, BrickLink sales, dates, barcodes, shop links](docs/set-info.png) |
| **Wishlist** | **Shared wishlist page (also prints to PDF)** |
| ![Wishlist tab](docs/wishlist.png) | ![Shared wishlist page](docs/wishlist-share.png) |
| **Storage view** | |
| ![List view filtered to In storage](docs/storage-list.png) | |
| **Add by set number** | **Dark mode** |
| ![Adding a set by number](docs/add-set.png) | ![Dark mode](docs/grid-dark.png) |

<p align="center"><img src="docs/mobile.png" width="300" alt="Mobile layout"></p>

<sub>Screenshots use a made-up demo collection (`scripts/demo_data.py`). Box art is replaced by theme-coloured placeholders here; a live install shows real box images.</sub>

## Data sources

Every source is optional. Add keys in the setup wizard or in **Settings → Data sources**.

| Source | Used for | Cost |
| --- | --- | --- |
| [BrickLink](https://www.bricklink.com/v2/api/register_consumer.page) | **Values:** average sold price over the last 6 months, new and used, in your currency. Also names, year and images | Free account |
| [Brickset](https://brickset.com/tools/webservices/requestkey) | Names, theme/subtheme, pieces, regional RRP, retired status, images | Free account |
| [Rebrickable](https://rebrickable.com/api/) | Fallback for names, pieces, year and images | Free account |
| [BrickEconomy](https://www.brickeconomy.com/api-reference) | **Values** (alternative): estimated value new/used, RRP, retired status | Premium membership; 100 calls/day |

### Setting up BrickLink

1. Sign in to BrickLink and open [API registration](https://www.bricklink.com/v2/api/register_consumer.page). Register to get a **consumer key** and **consumer secret**.
2. Under **Access Tokens**, add a token for the **public IP address** your server's traffic leaves from. BrickLink only accepts calls from registered IPs. If your home IP changes, add a new token for the new IP.
3. Paste all four values (consumer key, consumer secret, token value, token secret) into LegoTracker and press **Test**.

Prices are looked up for your country first. If there have been no sales there, it falls back to the wider region (for the UK, Europe), and if there are still no sales, to the average of current listings.

Without a value source, you can still enter values by hand on each set. Without any keys, you fill in set details yourself; images still load from public set image URLs where available, and are cached in the data folder.

The daily value update refreshes the stalest values first, so a run stopped by an API limit carries on the next day.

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

## Sharing the wishlist

Open the **Wishlist** tab and press **Share or save as PDF**.

- **Save as PDF** opens a printable page; choose *Save as PDF* in the print dialog. It works without turning sharing on.
- **Create link** makes a private address like `http://<host>:8716/share/<random>`. Anyone with it can see the wishlist, but nothing else, and no password is needed. **New link** makes the old one stop working; **Turn off sharing** disables it.
- The link only works where people can reach your server. To share outside your home network, expose LegoTracker (or just `/share/` and `/static/`) through something like Tailscale Funnel or a reverse proxy.

Shop links are searches on each site for the set number, because none of these shops offer a free price API.

## Importing a spreadsheet

Import from the setup wizard, or later from **Settings → Import & backup → Import CSV**. Columns are matched by name, in any order, and any you don't have can be left out. It recognises: `Set Number`, `Title`, `Theme`, `Subtheme`, `Pieces`, `RRP`, `Paid`, `Value…` (e.g. `Value 2026`), `Released`/`Year`, `Retired?`, `Status`, `Storage Box`, `# Bags`, `Tags` (`;`-separated) and `Notes`. See [`app/static/example.csv`](app/static/example.csv).

- Google Sheets and Excel exports both work: UTF-8 or Windows encoding, comma or semicolon separated.
- Currency symbols and thousands separators are handled.
- `Status` accepts Boxed, Unboxed, Displayed, In storage or Wishlist.
- A value of `0` is treated as *unknown*.
- A numeric `Storage Box` becomes a `Box N` tag and puts the set *In storage*.
- Rows without a set number and title (such as totals rows) are skipped.
- Set numbers you already have are skipped, unless you tick **Update sets I already have**. Then the sheet's filled-in columns update those sets and its tags are added. Values fetched from BrickLink or BrickEconomy, and any status you've changed, are kept unless the sheet has a `Status` column.

## Development

```bash
pip install -r requirements.txt
DATA_DIR=./data uvicorn app.main:app --reload --port 8000
```

For a demo collection: `DATA_DIR=./demo-data python scripts/demo_data.py`. To regenerate the README screenshots, run `scripts/screenshots.py`, which needs Playwright.

The backend is FastAPI with SQLite. The frontend is plain HTML, CSS and JavaScript in `app/static/` with no build step. Each push to `main` builds a multi-arch image to GHCR, tagged `latest`, the version in `app/VERSION` and the commit ID. The version and commit are shown at the bottom of every page. Bump `app/VERSION` when releasing changes.

## Licence

MIT
