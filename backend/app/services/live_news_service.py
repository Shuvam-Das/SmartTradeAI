"""
Live News Service — Direct NewsAPI + RSS fallback feed
Returns real-time articles with sentiment tagging for the AI dashboard.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import httpx

from backend.app.core.config import settings

logger = logging.getLogger(__name__)

# ── RSS Fallback URLs (no API key needed) ──────────────────────────────────
# These are used when NEWS_API_KEY is not configured
RSS_FEEDS = [
    "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
    "https://www.moneycontrol.com/rss/MCtopnews.xml",
]

# Simple keyword-based sentiment tagger
_BULLISH_WORDS = {"surge", "rally", "gain", "record", "jump", "growth", "profit", "upgrade", "buy", "target"}
_BEARISH_WORDS = {"crash", "fall", "decline", "loss", "downgrade", "sell", "risk", "slump", "concern", "warning"}


def _tag_sentiment(text: str) -> str:
    lower = text.lower()
    bull = sum(1 for w in _BULLISH_WORDS if w in lower)
    bear = sum(1 for w in _BEARISH_WORDS if w in lower)
    if bull > bear:
        return "BULLISH"
    elif bear > bull:
        return "BEARISH"
    return "NEUTRAL"


async def fetch_live_news(
    symbol: Optional[str] = None,
    page_size: int = 15,
) -> List[Dict[str, Any]]:
    """
    Fetch live market news.
    - Primary: NewsAPI (if NEWS_API_KEY is set)
    - Fallback: RSS parsing (no key required)
    Returns normalized article dicts with sentiment tags.
    """
    articles: List[Dict[str, Any]] = []

    if settings.NEWS_API_KEY:
        articles = await _fetch_newsapi(symbol=symbol, page_size=page_size)

    if not articles:
        articles = await _fetch_rss_fallback(page_size=page_size)

    # Tag sentiment on each article
    for a in articles:
        text = f"{a.get('title', '')} {a.get('description', '')}"
        a["sentiment"] = _tag_sentiment(text)

    return articles[:page_size]


async def _fetch_newsapi(symbol: Optional[str], page_size: int) -> List[Dict]:
    """Fetch from NewsAPI.org."""
    q = f"{symbol} NSE BSE India stock" if symbol else "Indian stock market NSE BSE Nifty Sensex"
    from_date = (datetime.now() - timedelta(days=2)).strftime("%Y-%m-%d")

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                "https://newsapi.org/v2/everything",
                params={
                    "q": q,
                    "apiKey": settings.NEWS_API_KEY,
                    "language": "en",
                    "sortBy": "publishedAt",
                    "pageSize": page_size,
                    "from": from_date,
                },
            )
            data = resp.json()
            raw = data.get("articles", [])

            return [
                {
                    "title": a.get("title", ""),
                    "description": a.get("description", ""),
                    "url": a.get("url", ""),
                    "source": a.get("source", {}).get("name", "NewsAPI"),
                    "publishedAt": a.get("publishedAt", ""),
                    "imageUrl": a.get("urlToImage", ""),
                }
                for a in raw
                if a.get("title") and "[Removed]" not in a.get("title", "")
            ]
    except Exception as e:
        logger.warning("NewsAPI fetch failed: %s", e)
        return []


async def _fetch_rss_fallback(page_size: int) -> List[Dict]:
    """Parse RSS feeds as fallback when no API key is set."""
    import xml.etree.ElementTree as ET

    articles = []

    async with httpx.AsyncClient(timeout=8.0) as client:
        for feed_url in RSS_FEEDS:
            try:
                resp = await client.get(feed_url)
                root = ET.fromstring(resp.content)
                for item in root.iter("item"):
                    title = item.findtext("title", "")
                    link = item.findtext("link", "")
                    desc = item.findtext("description", "")
                    pub = item.findtext("pubDate", "")
                    if title:
                        articles.append(
                            {
                                "title": title.strip(),
                                "description": desc.strip()[:200],
                                "url": link,
                                "source": feed_url.split("/")[2],
                                "publishedAt": pub,
                                "imageUrl": "",
                            }
                        )
                if len(articles) >= page_size:
                    break
            except Exception as e:
                logger.warning("RSS feed failed (%s): %s", feed_url, e)

    return articles[:page_size]
