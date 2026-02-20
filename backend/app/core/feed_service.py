"""
Feed Service — social feed, ranking, leaderboard.

Ranking formula:
    score = time_decay * (1 + likes) * author_pnl_score

Where:
- time_decay = 1 / (1 + hours_since_post / 24)  — halves after 24h
- likes = post.likes_count
- author_pnl_score = max(0.1, 1 + total_realized_pnl_pct / 100)
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

import structlog
from sqlalchemy import select, func, desc, and_, delete
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.models.social import Post, Comment, PostLike
from app.models.trade import Trade

logger = structlog.get_logger()


# ── Create post ───────────────────────────────────────────────────


async def create_post(
    session: AsyncSession,
    author: User,
    text: str,
) -> Post:
    """Create a new post."""
    text = text.strip()[:2000]  # Limit length

    post = Post(
        author_id=author.id,
        text=text,
    )
    session.add(post)
    await session.commit()
    await session.refresh(post)

    logger.info("Post created", post_id=post.id, author_id=author.id)
    return post


# ── Like / unlike ─────────────────────────────────────────────────


async def toggle_like(
    session: AsyncSession,
    user: User,
    post_id: int,
) -> tuple[bool, int]:
    """
    Toggle like on a post.

    Returns:
        (is_liked_now, new_likes_count)
    """
    # Check if already liked
    existing = await session.execute(
        select(PostLike).where(
            PostLike.post_id == post_id,
            PostLike.user_id == user.id,
        )
    )
    like = existing.scalar_one_or_none()

    post = await session.get(Post, post_id)
    if not post:
        return False, 0

    if like:
        # Unlike
        await session.delete(like)
        post.likes_count = max(0, (post.likes_count or 0) - 1)
        await session.commit()
        return False, post.likes_count
    else:
        # Like
        new_like = PostLike(post_id=post_id, user_id=user.id)
        session.add(new_like)
        post.likes_count = (post.likes_count or 0) + 1
        await session.commit()
        return True, post.likes_count


# ── Add comment ───────────────────────────────────────────────────


async def add_comment(
    session: AsyncSession,
    author: User,
    post_id: int,
    text: str,
) -> Comment | None:
    """Add a comment to a post."""
    post = await session.get(Post, post_id)
    if not post:
        return None

    text = text.strip()[:1000]

    comment = Comment(
        post_id=post_id,
        author_id=author.id,
        text=text,
    )
    session.add(comment)
    post.comments_count = (post.comments_count or 0) + 1
    await session.commit()
    await session.refresh(comment)

    return comment


# ── Author PnL score ──────────────────────────────────────────────


async def _get_author_pnl_score(session: AsyncSession, author_id: int) -> float:
    """
    Calculate PnL-based score for an author.

    Returns score >= 0.1 (profitable authors get > 1.0).
    """
    result = await session.execute(
        select(func.coalesce(func.sum(Trade.pnl_pct), 0)).where(
            Trade.user_id == author_id,
            Trade.action == "close",
            Trade.pnl_pct.isnot(None),
        )
    )
    total_pnl_pct = result.scalar() or 0
    return max(0.1, 1.0 + total_pnl_pct / 100.0)


# ── Feed with ranking ─────────────────────────────────────────────


async def get_feed(
    session: AsyncSession,
    limit: int = 20,
    offset: int = 0,
    viewer_id: int | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """
    Get ranked feed of posts.

    Posts are fetched, then sorted by score in Python
    (since the ranking formula involves cross-table data).

    Returns:
        (posts_list, total_count)
    """
    # Count
    total = (await session.execute(
        select(func.count()).select_from(Post)
    )).scalar() or 0

    if total == 0:
        return [], 0

    # Fetch recent posts (take more than needed for ranking, then slice)
    fetch_limit = min(total, max(limit + offset, 50))
    result = await session.execute(
        select(Post)
        .options(
            selectinload(Post.author),
            selectinload(Post.comments).selectinload(Comment.author),
            selectinload(Post.likes),
        )
        .order_by(desc(Post.created_at))
        .limit(fetch_limit)
    )
    posts = list(result.scalars().all())

    # Calculate PnL scores for all authors (cached)
    now = datetime.now(timezone.utc)
    author_scores: dict[int, float] = {}

    scored_posts = []
    for post in posts:
        author_id = post.author_id

        if author_id not in author_scores:
            author_scores[author_id] = await _get_author_pnl_score(session, author_id)

        # Time decay: halves every 24h
        created = post.created_at.replace(tzinfo=timezone.utc) if post.created_at.tzinfo is None else post.created_at
        hours_old = (now - created).total_seconds() / 3600
        time_decay = 1.0 / (1.0 + hours_old / 24.0)

        likes = max(1, (post.likes_count or 0) + 1)
        pnl_score = author_scores[author_id]

        score = time_decay * likes * pnl_score

        # Check if viewer liked this post
        viewer_liked = False
        if viewer_id and post.likes:
            viewer_liked = any(lk.user_id == viewer_id for lk in post.likes)

        scored_posts.append({
            "post": post,
            "score": score,
            "viewer_liked": viewer_liked,
        })

    # Sort by score descending
    scored_posts.sort(key=lambda x: x["score"], reverse=True)

    # Paginate
    page = scored_posts[offset:offset + limit]

    feed = []
    for item in page:
        post = item["post"]
        author = post.author

        # Recent comments (last 3)
        recent_comments = []
        for c in (post.comments or [])[-3:]:
            recent_comments.append({
                "id": c.id,
                "author_name": c.author.social_name if c.author else "?",
                "text": c.text,
                "created_at": c.created_at.isoformat() if c.created_at else "",
            })

        feed.append({
            "id": post.id,
            "author_id": author.id if author else 0,
            "author_name": author.social_name if author else "?",
            "text": post.text,
            "likes_count": post.likes_count or 0,
            "comments_count": post.comments_count or 0,
            "viewer_liked": item["viewer_liked"],
            "score": round(item["score"], 3),
            "recent_comments": recent_comments,
            "created_at": post.created_at.isoformat() if post.created_at else "",
        })

    return feed, total


# ── Leaderboard ───────────────────────────────────────────────────


async def get_leaderboard(
    session: AsyncSession,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """
    Get top traders by realized P&L.

    Returns list of {user_id, display_name, total_pnl_usd, total_pnl_pct, trades, win_rate}.
    """
    # Aggregate closed trades per user
    result = await session.execute(
        select(
            Trade.user_id,
            func.count(Trade.id).label("trades"),
            func.coalesce(func.sum(Trade.pnl), 0).label("total_pnl_usd"),
            func.coalesce(func.sum(Trade.pnl_pct), 0).label("total_pnl_pct"),
        )
        .where(Trade.action == "close", Trade.pnl.isnot(None))
        .group_by(Trade.user_id)
        .order_by(desc("total_pnl_usd"))
        .limit(limit)
    )
    rows = result.all()

    leaders = []
    for row in rows:
        # Get user info
        user = await session.get(User, row.user_id)
        if not user:
            continue

        # Calculate win rate
        wins_result = await session.execute(
            select(func.count()).select_from(Trade).where(
                Trade.user_id == row.user_id,
                Trade.action == "close",
                Trade.pnl > 0,
            )
        )
        wins = wins_result.scalar() or 0
        wr = (wins / row.trades * 100) if row.trades > 0 else 0

        leaders.append({
            "rank": len(leaders) + 1,
            "user_id": user.id,
            "display_name": user.social_name,
            "total_pnl_usd": round(float(row.total_pnl_usd), 2),
            "total_pnl_pct": round(float(row.total_pnl_pct), 2),
            "trades": row.trades,
            "win_rate": round(wr, 1),
        })

    return leaders
