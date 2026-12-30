# DFW Pokémon Restock Backend Kit (RSS Mode)

This starter kit pulls public **RSS/Atom restock feeds** (such as `r/PKMNTCGDeals` and `r/PokemonDeals`), filters for sealed **Elite Trainer Boxes (ETBs)** and **Booster Bundles** at **Best Buy, Target, and Walmart**, and outputs `stock.json` in the exact format used by **pokemon_restock_tracker.html**.

## 1. Quick Local Test
```bash
python3 poll_stock.py
```
Then open `pokemon_restock_tracker.html`, go to the **Live** tab, and tap **Import JSON** to load `stock.json`.

## 2. Free Automated Hosting (GitHub Actions + GitHub Pages)
1. Create a public GitHub repository and upload `poll_stock.py`, `watchlist.json`, `stock.json`, and `pokemon_restock_tracker.html` (renamed to `index.html`).
2. Add `github-action-poll.yml` at `.github/workflows/poll.yml`.
3. In **Settings → Pages**, deploy from the `main` branch root.
4. Paste `https://<your-username>.github.io/<repo-name>/stock.json` into **Live → Live Stock Feed Sync** inside the app and set **Auto-refresh** to 5 or 15 minutes.

## Notes
- You can customize `rss_feeds` and `keywords` inside `watchlist.json`.
- Because these are public community deal feeds, matches reflect **online/reported drops** for that retailer—not guaranteed shelf counts at a specific Fort Worth or Arlington store.
- Reddit occasionally rate-limits datacenter IPs; if a feed returns HTTP 429, `poll_stock.py` records the error in `stock.json` cleanly instead of failing.
