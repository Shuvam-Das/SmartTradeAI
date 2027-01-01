"""
Trade Journal routes — annotate trades with notes, tags, screenshots.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import text

from backend.app.db.models import AsyncSessionLocal
from backend.app.routes.auth_routes import get_current_user

router = APIRouter()


class JournalEntry(BaseModel):
    trade_id: Optional[str] = None  # link to trades table
    symbol: str
    date: str  # YYYY-MM-DD
    side: str = "BUY"
    entry_price: float = 0.0
    exit_price: Optional[float] = 0.0
    quantity: int = 1
    pnl: Optional[float] = 0.0
    notes: Optional[str] = ""
    tags: Optional[str] = ""  # comma-separated
    lesson: Optional[str] = ""
    mood: Optional[str] = "NEUTRAL"  # CONFIDENT / NEUTRAL / FEARFUL / GREEDY
    rating: Optional[int] = 3  # 1-5 stars


@router.post("/")
async def create_journal_entry(entry: JournalEntry, user=Depends(get_current_user)):
    """Create a new trade journal entry."""
    entry_id = str(uuid.uuid4())
    async with AsyncSessionLocal() as db:
        await db.execute(
            text(
                """
            INSERT INTO trade_journal
            (id, trade_id, symbol, date, side, entry_price, exit_price,
             quantity, pnl, notes, tags, lesson, mood, rating, user_id, created_at)
            VALUES
            (:id, :trade_id, :symbol, :date, :side, :entry_price, :exit_price,
             :quantity, :pnl, :notes, :tags, :lesson, :mood, :rating, :user_id, CURRENT_TIMESTAMP)
        """
            ),
            {
                "id": entry_id,
                "trade_id": entry.trade_id,
                "symbol": entry.symbol,
                "date": entry.date,
                "side": entry.side,
                "entry_price": entry.entry_price,
                "exit_price": entry.exit_price,
                "quantity": entry.quantity,
                "pnl": entry.pnl,
                "notes": entry.notes,
                "tags": entry.tags,
                "lesson": entry.lesson,
                "mood": entry.mood,
                "rating": entry.rating,
                "user_id": user.id,
            },
        )
        await db.commit()
    return {"created": entry_id, **entry.model_dump()}


@router.get("/")
async def list_journal(
    limit: int = 50,
    symbol: Optional[str] = None,
    tag: Optional[str] = None,
    user=Depends(get_current_user),
):
    """List journal entries with optional symbol/tag filter."""
    async with AsyncSessionLocal() as db:
        query = "SELECT * FROM trade_journal WHERE user_id=:uid"
        params = {"uid": user.id}
        if symbol:
            query += " AND symbol=:sym"
            params["sym"] = symbol.upper()
        if tag:
            query += " AND tags LIKE :tag"
            params["tag"] = f"%{tag}%"
        query += " ORDER BY date DESC, created_at DESC LIMIT :lim"
        params["lim"] = limit
        result = await db.execute(text(query), params)
        rows = result.mappings().all()
        return {"entries": [dict(r) for r in rows], "count": len(rows)}


@router.get("/stats")
async def journal_stats(user=Depends(get_current_user)):
    """Aggregate stats: mood distribution, avg rating, tag breakdown."""
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            text(
                """
            SELECT
                COUNT(*) as total_entries,
                COUNT(CASE WHEN pnl > 0 THEN 1 END) as winning,
                COUNT(CASE WHEN pnl <= 0 THEN 1 END) as losing,
                AVG(rating) as avg_rating,
                SUM(pnl) as total_pnl,
                AVG(CASE WHEN pnl > 0 THEN pnl END) as avg_win,
                AVG(CASE WHEN pnl < 0 THEN pnl END) as avg_loss
            FROM trade_journal WHERE user_id=:uid
        """
            ),
            {"uid": user.id},
        )
        stats = dict(result.mappings().first() or {})

        # Tag breakdown
        result2 = await db.execute(
            text("SELECT tags FROM trade_journal WHERE user_id=:uid AND tags != ''"),
            {"uid": user.id},
        )
        all_tags = [row[0] for row in result2.fetchall()]
        tag_counts = {}
        for tags_str in all_tags:
            for t in tags_str.split(","):
                t = t.strip()
                if t:
                    tag_counts[t] = tag_counts.get(t, 0) + 1

        # Mood breakdown
        result3 = await db.execute(
            text("SELECT mood, COUNT(*) as cnt FROM trade_journal WHERE user_id=:uid GROUP BY mood"),
            {"uid": user.id},
        )
        moods = {r[0]: r[1] for r in result3.fetchall()}

        return {**stats, "tag_counts": tag_counts, "mood_distribution": moods}


@router.put("/{entry_id}")
async def update_journal_entry(entry_id: str, entry: JournalEntry, user=Depends(get_current_user)):
    async with AsyncSessionLocal() as db:
        await db.execute(
            text(
                """
            UPDATE trade_journal
            SET notes=:notes, tags=:tags, lesson=:lesson,
                mood=:mood, rating=:rating, pnl=:pnl
            WHERE id=:id AND user_id=:uid
        """
            ),
            {
                "notes": entry.notes,
                "tags": entry.tags,
                "lesson": entry.lesson,
                "mood": entry.mood,
                "rating": entry.rating,
                "pnl": entry.pnl,
                "id": entry_id,
                "uid": user.id,
            },
        )
        await db.commit()
    return {"updated": entry_id}


@router.delete("/{entry_id}")
async def delete_journal_entry(entry_id: str, user=Depends(get_current_user)):
    async with AsyncSessionLocal() as db:
        await db.execute(
            text("DELETE FROM trade_journal WHERE id=:id AND user_id=:uid"),
            {"id": entry_id, "uid": user.id},
        )
        await db.commit()
    return {"deleted": entry_id}


async def ensure_journal_table():
    """Create trade_journal table if it does not exist."""
    async with AsyncSessionLocal() as db:
        await db.execute(
            text(
                """
            CREATE TABLE IF NOT EXISTS trade_journal (
                id TEXT PRIMARY KEY,
                trade_id TEXT,
                symbol TEXT NOT NULL,
                date TEXT NOT NULL,
                side TEXT DEFAULT 'BUY',
                entry_price REAL DEFAULT 0,
                exit_price REAL DEFAULT 0,
                quantity INTEGER DEFAULT 1,
                pnl REAL DEFAULT 0,
                notes TEXT,
                tags TEXT,
                lesson TEXT,
                mood TEXT DEFAULT 'NEUTRAL',
                rating INTEGER DEFAULT 3,
                user_id TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """
            )
        )
        await db.commit()
