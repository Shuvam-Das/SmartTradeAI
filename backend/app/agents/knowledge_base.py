"""
ChromaDB Knowledge Base — RAG for Trading
Local vector database, no cloud needed.
Uses sentence-transformers for embedding (runs locally, free).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    import chromadb
    from chromadb.config import Settings as ChromaSettings
except ImportError:
    chromadb = None  # type: ignore
    ChromaSettings = None  # type: ignore

try:
    from sentence_transformers import SentenceTransformer
except ImportError:
    SentenceTransformer = None  # type: ignore

from backend.app.core.config import settings
from backend.app.core.logger import get_logger

logger = get_logger("knowledge_base")


class KnowledgeBase:
    """
    Local RAG knowledge base using ChromaDB + sentence-transformers.
    No API key needed for embeddings — runs fully offline.
    Ingests: news, trade history, market research, instruments data.
    """

    def __init__(self):
        self._client: Optional[chromadb.Client] = None
        self._collection: Optional[chromadb.Collection] = None
        self._embedder: Optional[SentenceTransformer] = None
        self._initialized = False

    async def initialize(self):
        """Initialize ChromaDB and embedding model (skipped if optional deps absent)."""
        if self._initialized:
            return
        if chromadb is None or SentenceTransformer is None:
            logger.info("[KB] Optional chromadb/sentence-transformers not installed — RAG vector KB disabled in local mode.")
            return
        logger.info("[KB] Initializing Knowledge Base...")

        os.makedirs(settings.CHROMADB_PATH, exist_ok=True)

        # Persistent local ChromaDB
        self._client = chromadb.PersistentClient(
            path=settings.CHROMADB_PATH,
            settings=ChromaSettings(anonymized_telemetry=False),
        )

        self._collection = self._client.get_or_create_collection(
            name=settings.CHROMADB_COLLECTION,
            metadata={"hnsw:space": "cosine"},
        )

        # Local embedding model (no API needed)
        logger.info("Loading embedding model: %s", settings.EMBEDDING_MODEL)
        self._embedder = SentenceTransformer(settings.EMBEDDING_MODEL)

        # Seed with base knowledge if collection is empty
        if self._collection.count() == 0:
            await self._seed_base_knowledge()

        self._initialized = True
        logger.info("[OK] Knowledge Base ready. Documents: %d", self._collection.count())

    def _embed(self, texts: List[str]) -> List[List[float]]:
        """Generate embeddings locally using sentence-transformers."""
        if self._embedder is None:
            raise RuntimeError("Embedder not initialized")
        return self._embedder.encode(texts, convert_to_numpy=True).tolist()

    def add_documents(self, docs: List[str], metadatas: List[Dict], ids: Optional[List[str]] = None):
        """Add documents to the knowledge base."""
        if not docs:
            return
        embeddings = self._embed(docs)
        if ids is None:
            import uuid

            ids = [str(uuid.uuid4()) for _ in docs]

        self._collection.upsert(
            documents=docs,
            embeddings=embeddings,
            metadatas=metadatas,
            ids=ids,
        )
        logger.info("Added %d documents to KB", len(docs))

    def query(self, query_text: str, k: int = 5, filter_dict: Optional[Dict] = None) -> List[Dict]:
        """Semantic search over the knowledge base."""
        if not self._initialized:
            return [{"content": "Knowledge base not initialized", "source": "system"}]

        embedding = self._embed([query_text])[0]
        results = self._collection.query(
            query_embeddings=[embedding],
            n_results=min(k, self._collection.count()),
            where=filter_dict,
            include=["documents", "metadatas", "distances"],
        )

        output = []
        docs = results.get("documents", [[]])[0]
        metas = results.get("metadatas", [[]])[0]
        dists = results.get("distances", [[]])[0]

        for doc, meta, dist in zip(docs, metas, dists):
            output.append(
                {
                    "content": doc,
                    "source": meta.get("source", "unknown"),
                    "type": meta.get("type", "general"),
                    "symbol": meta.get("symbol", ""),
                    "relevance": round(1 - dist, 3),  # cosine distance → similarity
                    "date": meta.get("date", ""),
                }
            )
        return output

    # ── Ingestion Pipeline ─────────────────────────────────────────────────────────

    async def ingest_news(self, symbol: str = "", days: int = 3):
        """Ingest news articles for a symbol or general market news."""
        try:
            import requests
            from textblob import TextBlob

            if not settings.NEWS_API_KEY:
                return

            q = f"{symbol} NSE stock" if symbol else "Indian stock market NSE BSE"
            resp = requests.get(
                "https://newsapi.org/v2/everything",
                params={
                    "q": q,
                    "apiKey": settings.NEWS_API_KEY,
                    "language": "en",
                    "sortBy": "publishedAt",
                    "pageSize": 20,
                    "from": (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d"),
                },
                timeout=10,
            )

            articles = resp.json().get("articles", [])
            docs, metas, ids = [], [], []
            for a in articles:
                text = f"{a.get('title', '')}. {a.get('description', '')}. {a.get('content', '')}"
                text = text[:500].strip()
                if len(text) < 50:
                    continue
                blob_sentiment = TextBlob(text).sentiment.polarity
                docs.append(text)
                metas.append(
                    {
                        "type": "news",
                        "symbol": symbol.upper(),
                        "source": a.get("source", {}).get("name", "news"),
                        "date": datetime.now().strftime("%Y-%m-%d"),
                        "sentiment": str(round(blob_sentiment, 3)),
                        "url": a.get("url", ""),
                    }
                )
                ids.append(f"news-{hash(a.get('url', text))}")

            if docs:
                self.add_documents(docs, metas, ids)
                logger.info("Ingested %d news articles for %s", len(docs), symbol or "market")
        except Exception as e:
            logger.error("News ingestion failed: %s", e)

    async def ingest_trade_history(self, trades: List[Dict]):
        """
        Ingest past trades as learning data.
        Agent uses this to understand what worked and what didn't.
        """
        docs, metas, ids = [], [], []
        for t in trades:
            pnl = float(t.get("net_pnl", 0))
            outcome = "PROFIT" if pnl > 0 else "LOSS"
            text = (
                f"Trade: {t.get('side', '')} {t.get('symbol', '')} "
                f"qty={t.get('quantity', 0)} "
                f"entry={t.get('entry_price', 0)} exit={t.get('exit_price', 0)} "
                f"PnL=₹{pnl:.2f} ({outcome}). "
                f"Strategy: {t.get('strategy_name', 'MANUAL')}"
            )
            docs.append(text)
            metas.append(
                {
                    "type": "trade_history",
                    "symbol": t.get("symbol", ""),
                    "outcome": outcome,
                    "pnl": str(pnl),
                    "date": str(t.get("closed_at", datetime.now().date())),
                    "source": "trade_history",
                }
            )
            ids.append(f"trade-{t.get('id', hash(text))}")

        if docs:
            self.add_documents(docs, metas, ids)

    async def ingest_instruments(self, exchange: str = "NSE"):
        """
        Ingest Kite instruments list for symbol lookup.
        Helps agent know all valid trading symbols.
        """
        try:
            from backend.app.services.zerodha_service import zerodha_service

            instruments = zerodha_service.get_all_instruments(exchange)

            # Only ingest equity instruments (not all 200k)
            equities = [i for i in instruments if i.get("instrument_type") == "EQ"][:500]

            docs, metas, ids = [], [], []
            for i in equities:
                text = (
                    f"Symbol: {i.get('tradingsymbol')} "
                    f"Name: {i.get('name')} "
                    f"Exchange: {i.get('exchange')} "
                    f"Token: {i.get('instrument_token')}"
                )
                docs.append(text)
                metas.append(
                    {
                        "type": "instrument",
                        "symbol": i.get("tradingsymbol", ""),
                        "exchange": i.get("exchange", exchange),
                        "source": "kite_instruments",
                        "date": datetime.now().strftime("%Y-%m-%d"),
                    }
                )
                ids.append(f"inst-{i.get('instrument_token', hash(text))}")

            if docs:
                self.add_documents(docs, metas, ids)
                logger.info("Ingested %d instruments for %s", len(docs), exchange)
        except Exception as e:
            logger.error("Instrument ingestion failed: %s", e)

    async def ingest_file(self, file_path: str, doc_type: str = "research"):
        """Ingest a text/PDF file into the knowledge base."""
        try:
            path = Path(file_path)
            if not path.exists():
                return

            if path.suffix.lower() == ".pdf":
                try:
                    import pdfminer.high_level as pdfminer

                    text = pdfminer.extract_text(str(path))
                except ImportError:
                    logger.warning("pdfminer not installed; skip PDF ingestion")
                    return
            else:
                text = path.read_text(encoding="utf-8", errors="ignore")

            # Chunk into 500-char pieces
            chunks = [text[i : i + 500] for i in range(0, len(text), 400) if text[i : i + 500].strip()]
            docs = chunks
            metas = [
                {
                    "type": doc_type,
                    "source": path.name,
                    "date": datetime.now().strftime("%Y-%m-%d"),
                }
                for _ in chunks
            ]
            import uuid

            ids = [f"{doc_type}-{uuid.uuid4()}" for _ in chunks]
            self.add_documents(docs, metas, ids)
            logger.info("Ingested %d chunks from %s", len(chunks), path.name)
        except Exception as e:
            logger.error("File ingestion failed (%s): %s", file_path, e)

    async def ingest_reddit_sentiment(self):
        """Ingest hot posts from r/IndianStreetBets to gauge retail sentiment."""
        try:
            import requests
            from textblob import TextBlob

            headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AlgoTradingBot/1.0"}
            resp = requests.get(
                "https://www.reddit.com/r/IndianStreetBets/hot.json?limit=15",
                headers=headers,
                timeout=10,
            )
            if resp.status_code != 200:
                logger.warning("Reddit API returned status: %s", resp.status_code)
                return

            posts = resp.json().get("data", {}).get("children", [])
            docs, metas, ids = [], [], []

            for p in posts:
                data = p.get("data", {})
                title = data.get("title", "")
                selftext = data.get("selftext", "")
                text = f"{title}. {selftext}"[:500].strip()

                if len(text) < 20:
                    continue

                blob_sentiment = TextBlob(text).sentiment.polarity
                docs.append(text)
                metas.append(
                    {
                        "type": "social_sentiment",
                        "source": "reddit/IndianStreetBets",
                        "date": datetime.now().strftime("%Y-%m-%d"),
                        "sentiment": str(round(blob_sentiment, 3)),
                        "url": data.get("url", ""),
                        "score": data.get("score", 0),
                    }
                )
                ids.append(f"reddit-{data.get('id', hash(text))}")

            if docs:
                self.add_documents(docs, metas, ids)
                logger.info("Ingested %d Reddit posts for social sentiment", len(docs))

        except Exception as e:
            logger.error("Reddit sentiment ingestion failed: %s", e)

    async def refresh_daily(self):
        """Daily knowledge refresh called by scheduler at 8:45 AM."""
        logger.info("[KB] Starting daily knowledge base refresh...")
        await self.ingest_news(days=1)  # Last day general news
        for symbol in settings.watchlist_symbols[:5]:  # Top 5 symbols
            await self.ingest_news(symbol=symbol, days=2)
        await self.ingest_instruments()
        await self.ingest_reddit_sentiment()  # New: Social Sentiment
        logger.info("[OK] Daily KB refresh complete. Total docs: %d", self._collection.count())

    async def _seed_base_knowledge(self):
        """Seed knowledge base with trading fundamentals on first run."""
        base_docs = [
            "RSI below 30 indicates oversold condition — potential buy opportunity. "
            "RSI above 70 indicates overbought — consider profit booking or avoiding new longs.",
            "Moving Average Crossover: When 20-day EMA crosses above 50-day EMA it's a bullish signal. "
            "When 20-day EMA crosses below 50-day EMA it's bearish.",
            "MACD crossover: When MACD line crosses above signal line, it's bullish (buy signal). "
            "When MACD crosses below signal line, it's bearish (sell signal).",
            "Bollinger Bands: Price touching lower band + RSI oversold = strong buy signal. "
            "Price touching upper band + RSI overbought = profit booking zone.",
            "Intraday MIS orders must be squared off before 3:15 PM or Zerodha auto-squares at market price. "
            "Always set alerts for MIS positions.",
            "GTT (Good Till Triggered) orders persist until triggered. "
            "Use two-leg GTT (OCO) to set both stop loss and target simultaneously for delivery holdings.",
            "Position sizing: Risk 2% of total capital per trade. "
            "If capital is ₹1,00,000 and stop loss is ₹20/share, buy max 100 shares (₹2,000 risk / ₹20 = 100 qty).",
            "Zerodha bracket orders (BO) automatically place a target and stop loss with the entry order. "
            "Available for NSE equity intraday trading.",
            "Cover Order (CO) is an intraday order with mandatory stop loss — qualifies for higher margin. "
            "Ideal for high-confidence intraday trades.",
            "F&O symbol format: NIFTY24JULFUT for Nifty futures, INFY24JUL1000CE for Infy 1000 Call option. "
            "Exchange is NFO for all F&O instruments.",
            "Profit booking strategy: Book 50% when position is up 10%. "
            "Move stop loss to break-even. Let remaining 50% run with trailing stop.",
            "VIX above 20 means high market volatility. Reduce position size by 50% and prefer options buying. "
            "VIX below 15 means low volatility — good for theta strategies (selling options).",
            "Zerodha charges: Equity delivery = 0%. Intraday = 0.03% or ₹20 per order (whichever lower). "
            "F&O = ₹20 per order flat. Plus STT, exchange charges, GST.",
            "NSE trading hours: 9:15 AM to 3:30 PM (Monday to Friday). "
            "Pre-open session: 9:00 AM to 9:15 AM. AMO orders can be placed 24/7.",
            "Altman Z-score above 2.9 = financially healthy. Below 1.8 = distress. "
            "Use for fundamental filter before investing in delivery trades.",
        ]

        metas = [
            {
                "type": "trading_knowledge",
                "source": "base_rules",
                "date": datetime.now().strftime("%Y-%m-%d"),
            }
            for _ in base_docs
        ]
        import uuid

        ids = [f"base-{i}" for i in range(len(base_docs))]
        self.add_documents(base_docs, metas, ids)
        logger.info("Seeded %d base knowledge documents", len(base_docs))

    def get_stats(self) -> Dict:
        if not self._initialized:
            return {"status": "not_initialized"}
        return {
            "total_documents": self._collection.count(),
            "collection": self._collection.name,
            "path": settings.CHROMADB_PATH,
        }


# Singleton
knowledge_base = KnowledgeBase()
