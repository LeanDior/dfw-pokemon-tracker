#!/usr/bin/env python3
"""
RSS-based Pokémon restock poller for DFW Pokémon Restock Tracker.

Instead of polling Walmart, Target, or Best Buy product pages directly (which
often return bot checks or HTTP 403/429 from cloud servers), this script reads
public Atom/RSS feeds configured in watchlist.json, filters for sealed ETBs and
Booster Bundles at Best Buy, Target, and Walmart, and writes stock.json in the
exact schema consumed by pokemon_restock_tracker.html.

Zero external packages required (uses Python 3 standard library only).
"""

from __future__ import annotations

import json
import re
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
WATCHLIST_PATH = BASE_DIR / "watchlist.json"
OUTPUT_PATH = BASE_DIR / "stock.json"

DEFAULT_FEEDS = [
    "https://www.reddit.com/r/PKMNTCGDeals/new/.rss",
    "https://www.reddit.com/r/PokemonDeals/new/.rss",
]

RETAILER_PATTERNS = {
    "Best Buy": re.compile(r"\bbest\s*buy\b", re.IGNORECASE),
    "Target": re.compile(r"\btarget\b", re.IGNORECASE),
    "Walmart": re.compile(r"\bwalmart\b", re.IGNORECASE),
}

PRODUCT_PATTERNS = {
    "ETB": re.compile(r"\b(etb|elite\s+trainer\s+box)\b", re.IGNORECASE),
    "Booster Bundle": re.compile(r"\bbooster\s+bundle\b", re.IGNORECASE),
}

SOLD_OUT_RE = re.compile(r"\b(sold\s*out|oos|out\s+of\s+stock|expired|dead)\b", re.IGNORECASE)


def parse_timestamp(raw: str | None, fallback: str) -> str:
    if not raw:
        return fallback
    raw = raw.strip()
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(raw)
        return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    except Exception:
        return fallback


def parse_feed_xml(xml_text: str, now_iso: str) -> list[dict]:
    """Parse either Atom (<entry>) or RSS 2.0 (<item>) feeds into normalized dicts."""
    root = ET.fromstring(xml_text)
    entries: list[dict] = []

    # Strip namespaces for simple tag matching
    def local(tag: str) -> str:
        return tag.split("}", 1)[-1].lower()

    for elem in root.iter():
        tag = local(elem.tag)
        if tag not in ("entry", "item"):
            continue
        title = ""
        link = ""
        updated = ""
        summary = ""
        for child in elem:
            ctag = local(child.tag)
            text = (child.text or "").strip()
            if ctag == "title":
                title = text
            elif ctag == "link":
                link = child.attrib.get("href", "").strip() or text
            elif ctag in ("updated", "published", "pubdate"):
                if not updated:
                    updated = text
            elif ctag in ("content", "description", "summary"):
                summary = re.sub(r"<[^>]+>", " ", text)

        if title:
            entries.append(
                {
                    "title": title,
                    "link": link,
                    "summary": summary[:300],
                    "updated_at": parse_timestamp(updated, now_iso),
                }
            )
    return entries


def fetch_feed(url: str, timeout: int = 12) -> list[dict]:
    now_iso = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "DFW-Pokemon-Restock-Tracker/1.0 (+personal RSS reader)",
            "Accept": "application/atom+xml,application/rss+xml,application/xml,text/xml",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        xml_text = resp.read().decode("utf-8", errors="ignore")
    return parse_feed_xml(xml_text, now_iso)


def match_posts(entries: list[dict], keywords: list[str]) -> dict[str, dict]:
    """Return the newest matching sealed ETB/Booster Bundle post per retailer."""
    matches: dict[str, dict] = {}
    kw_lower = [k.lower() for k in keywords if k.strip()]

    # Sort newest first
    sorted_entries = sorted(entries, key=lambda e: e["updated_at"], reverse=True)

    for entry in sorted_entries:
        blob = f"{entry['title']} {entry['summary']}"
        if kw_lower and not any(k in blob.lower() for k in kw_lower):
            continue

        product_type = None
        for ptype, pat in PRODUCT_PATTERNS.items():
            if pat.search(blob):
                product_type = ptype
                break
        if not product_type:
            continue

        status = "sold_out" if SOLD_OUT_RE.search(blob) else "in_stock"

        for retailer, rpat in RETAILER_PATTERNS.items():
            if retailer in matches:
                continue
            if rpat.search(blob):
                matches[retailer] = {
                    "status": status,
                    "product_type": product_type,
                    "title": entry["title"],
                    "link": entry["link"],
                    "updated_at": entry["updated_at"],
                }
    return matches


def build_stock_payload(watchlist: dict, matches: dict[str, dict], feed_errors: list[str], now_iso: str) -> dict:
    results = []
    for store in watchlist.get("stores", []):
        retailer = store.get("retailer", "")
        hit = matches.get(retailer)
        if hit:
            results.append(
                {
                    "store_id": store["store_id"],
                    "status": hit["status"],
                    "qty": 0 if hit["status"] == "sold_out" else None,
                    "product_type": hit["product_type"],
                    "set_name": store.get("set_name", ""),
                    "note": f"RSS alert: {hit['title'][:90]}",
                    "updated_at": hit["updated_at"],
                    "url": hit["link"] or store.get("url", ""),
                }
            )
        else:
            note = "No matching ETB/Bundle post in RSS feed"
            if feed_errors:
                note = f"No match ({feed_errors[0][:60]})"
            results.append(
                {
                    "store_id": store["store_id"],
                    "status": "unknown",
                    "qty": None,
                    "product_type": store.get("product_type", "ETB"),
                    "set_name": store.get("set_name", ""),
                    "note": note,
                    "updated_at": now_iso,
                    "url": store.get("url", ""),
                }
            )

    return {
        "generated_at": now_iso,
        "source": "poll_stock.py (public RSS feeds)",
        "feed_errors": feed_errors,
        "stores": results,
    }


def main() -> int:
    if not WATCHLIST_PATH.exists():
        print(f"Missing {WATCHLIST_PATH}", file=sys.stderr)
        return 1

    watchlist = json.loads(WATCHLIST_PATH.read_text(encoding="utf-8"))
    feeds = watchlist.get("rss_feeds") or DEFAULT_FEEDS
    keywords = watchlist.get("keywords") or ["pokemon", "tcg"]
    now_iso = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")

    all_entries: list[dict] = []
    feed_errors: list[str] = []

    for feed_url in feeds:
        try:
            items = fetch_feed(feed_url)
            print(f"[RSS OK] {feed_url} -> {len(items)} posts")
            all_entries.extend(items)
        except urllib.error.HTTPError as e:
            msg = f"{feed_url} HTTP {e.code}"
            print(f"[RSS WARN] {msg}")
            feed_errors.append(msg)
        except Exception as e:
            msg = f"{feed_url} {type(e).__name__}"
            print(f"[RSS WARN] {msg}")
            feed_errors.append(msg)

    matches = match_posts(all_entries, keywords)
    for retailer, hit in matches.items():
        print(f"[MATCH] {retailer}: {hit['status']} — {hit['title']}")

    payload = build_stock_payload(watchlist, matches, feed_errors, now_iso)
    OUTPUT_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(payload['stores'])} store statuses to {OUTPUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
