"""
Social API endpoints — posts, feed, likes, comments, leaderboard.

POST /api/posts — create a post
GET  /api/feed — ranked feed
POST /api/posts/{id}/like — toggle like
POST /api/posts/{id}/comments — add comment
GET  /api/leaderboard — top traders
"""

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.db.session import async_session_factory
from app.models.user import User
from app.core.feed_service import (
    create_post, toggle_like, add_comment, get_feed, get_leaderboard,
)

from sqlalchemy import select

router = APIRouter(prefix="/api", tags=["social"])


# ── Schemas ───────────────────────────────────────────────────────


class CreatePostRequest(BaseModel):
    user_id: int = Field(gt=0)
    text: str = Field(min_length=1, max_length=2000)


class CreatePostResponse(BaseModel):
    id: int
    text: str
    created_at: str


class LikeResponse(BaseModel):
    is_liked: bool
    likes_count: int


class AddCommentRequest(BaseModel):
    user_id: int = Field(gt=0)
    text: str = Field(min_length=1, max_length=1000)


class CommentResponse(BaseModel):
    id: int
    author_name: str
    text: str
    created_at: str


class FeedItem(BaseModel):
    id: int
    author_id: int
    author_name: str
    text: str
    likes_count: int
    comments_count: int
    viewer_liked: bool
    score: float
    recent_comments: list[CommentResponse]
    created_at: str


class FeedResponse(BaseModel):
    posts: list[FeedItem]
    total: int
    limit: int
    offset: int


class LeaderboardEntry(BaseModel):
    rank: int
    user_id: int
    display_name: str
    total_pnl_usd: float
    total_pnl_pct: float
    trades: int
    win_rate: float


# ── Endpoints ─────────────────────────────────────────────────────


@router.post("/posts", response_model=CreatePostResponse)
async def api_create_post(req: CreatePostRequest):
    """Create a new post."""
    if not req.text.strip():
        raise HTTPException(status_code=400, detail="Text cannot be empty")

    async with async_session_factory() as session:
        user = await session.get(User, req.user_id)
        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        post = await create_post(session, user, req.text)

        return CreatePostResponse(
            id=post.id,
            text=post.text,
            created_at=post.created_at.isoformat() if post.created_at else "",
        )


@router.get("/feed", response_model=FeedResponse)
async def api_feed(
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    viewer_id: int | None = Query(default=None),
):
    """Get ranked feed of posts."""
    async with async_session_factory() as session:
        feed, total = await get_feed(session, limit, offset, viewer_id)

        return FeedResponse(
            posts=[
                FeedItem(
                    id=p["id"],
                    author_id=p["author_id"],
                    author_name=p["author_name"],
                    text=p["text"],
                    likes_count=p["likes_count"],
                    comments_count=p["comments_count"],
                    viewer_liked=p["viewer_liked"],
                    score=p["score"],
                    recent_comments=[
                        CommentResponse(
                            id=c["id"],
                            author_name=c["author_name"],
                            text=c["text"],
                            created_at=c["created_at"],
                        )
                        for c in p["recent_comments"]
                    ],
                    created_at=p["created_at"],
                )
                for p in feed
            ],
            total=total,
            limit=limit,
            offset=offset,
        )


@router.post("/posts/{post_id}/like", response_model=LikeResponse)
async def api_toggle_like(post_id: int, user_id: int = Query(...)):
    """Toggle like on a post."""
    async with async_session_factory() as session:
        user = await session.get(User, user_id)
        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        is_liked, count = await toggle_like(session, user, post_id)
        return LikeResponse(is_liked=is_liked, likes_count=count)


@router.post("/posts/{post_id}/comments", response_model=CommentResponse)
async def api_add_comment(post_id: int, req: AddCommentRequest):
    """Add a comment to a post."""
    if not req.text.strip():
        raise HTTPException(status_code=400, detail="Text cannot be empty")

    async with async_session_factory() as session:
        user = await session.get(User, req.user_id)
        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        comment = await add_comment(session, user, post_id, req.text)
        if not comment:
            raise HTTPException(status_code=404, detail="Post not found")

        return CommentResponse(
            id=comment.id,
            author_name=user.social_name,
            text=comment.text,
            created_at=comment.created_at.isoformat() if comment.created_at else "",
        )


@router.get("/leaderboard", response_model=list[LeaderboardEntry])
async def api_leaderboard(limit: int = Query(default=10, ge=1, le=50)):
    """Get top traders leaderboard."""
    async with async_session_factory() as session:
        leaders = await get_leaderboard(session, limit)
        return [LeaderboardEntry(**l) for l in leaders]
