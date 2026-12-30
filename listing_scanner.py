"""Official Binance spot-coin listing announcements (public endpoints; no API key)."""
import json
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

# Binance's composite endpoint exposes the spot listing catalog directly.
# Keep the Apex endpoint as a fallback because Binance changes public APIs.
ENDPOINTS = (
    ("https://www.binance.com/bapi/composite/v1/public/cms/article/catalog/list/query",
     {"catalogId": 48}),
    ("https://www.binance.com/bapi/apex/v1/public/apex/cms/article/list/query",
     {"type": 1, "catalogId": 48}),
)
BASE = "https://www.binance.com/en/support/announcement/"


def _request_articles(limit):
    last_error = None
    for endpoint, params in ENDPOINTS:
        query = urllib.parse.urlencode({**params, "pageNo": 1,
                                        "pageSize": min(50, max(1, int(limit)))})
        req = urllib.request.Request(endpoint + "?" + query, headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36 AstraListingWatch/1.1",
            "Referer": "https://www.binance.com/en/support/announcement",
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.9",
            "lang": "en",
        })
        try:
            with urllib.request.urlopen(req, timeout=20) as response:
                payload = json.loads(response.read().decode("utf-8"))
            if not isinstance(payload, dict) or payload.get("success") is False:
                raise RuntimeError("Binance announcement response unsuccessful")
            data = payload.get("data") or {}
            articles = data.get("articles") or []
            if not articles:
                for catalog in data.get("catalogs") or []:
                    if int(catalog.get("catalogId") or 0) == 48:
                        articles.extend(catalog.get("articles") or [])
            if articles:
                return articles
            # A valid empty catalog is a successful response, not an API error.
            if "articles" in data or "catalogs" in data:
                return []
            raise RuntimeError("Unexpected Binance announcement response shape")
        except Exception as exc:
            last_error = exc
            print("Binance listing endpoint unavailable {}: {}: {}".format(
                endpoint, type(exc).__name__, exc))
    raise RuntimeError("All Binance listing endpoints failed: {}".format(last_error))


def fetch_listing_announcements(limit=30):
    articles = _request_articles(limit)
    results = []
    for article in articles:
        title = str(article.get("title") or "").strip()
        code = str(article.get("code") or "").strip()
        low = title.lower()
        # Spot asset listings only; exclude margin, futures and pair-add notices.
        is_listing = ("will list" in low or "binance lists" in low or "binance to list" in low)
        excluded = any(word in low for word in ("futures", "margin", "trading pair", "trading pairs", "adds "))
        if not title or not code or not is_listing or excluded:
            continue
        stamp = article.get("releaseDate") or article.get("publishDate") or article.get("publishTime")
        try:
            stamp = int(stamp)
            if stamp > 10**12:
                stamp //= 1000
            published = datetime.fromtimestamp(stamp, tz=timezone.utc).isoformat()
        except (TypeError, ValueError, OSError, OverflowError):
            stamp, published = None, None
        results.append({
            "id": str(article.get("id") or code),
            "title": title[:240],
            "url": BASE + code,
            "published_at_utc": published,
            "published_timestamp": stamp,
            "source": "Binance official announcement",
            "status": "UPCOMING LISTING ANNOUNCEMENT" if "will list" in low or "to list" in low else "LISTING ANNOUNCEMENT",
        })
    results.sort(key=lambda item: item.get("published_timestamp") or 0, reverse=True)
    return results[:limit]


def is_recent_listing(item, max_age_days=14, now=None):
    stamp = item.get("published_timestamp")
    if not stamp:
        return False
    now = time.time() if now is None else now
    age = now - stamp
    return -3600 <= age <= max_age_days * 86400
