"""Social models — posts, comments, likes."""

from datetime import datetime

from sqlalchemy import (
    String, Integer, ForeignKey, DateTime, Text, func, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class Post(Base):
    """
    User post in the social feed.

    Ranked by: time_decay * likes * author_pnl_score
    """

    __tablename__ = "posts"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    author_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    likes_count: Mapped[int] = mapped_column(Integer, default=0)
    comments_count: Mapped[int] = mapped_column(Integer, default=0)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )

    # Relationships
    author: Mapped["User"] = relationship(foreign_keys=[author_id])  # noqa: F821
    comments: Mapped[list["Comment"]] = relationship(
        back_populates="post", lazy="selectin",
        order_by="Comment.created_at",
    )
    likes: Mapped[list["PostLike"]] = relationship(
        back_populates="post", lazy="selectin",
    )

    def __repr__(self) -> str:
        return f"<Post id={self.id} author={self.author_id} likes={self.likes_count}>"


class Comment(Base):
    """Comment on a post."""

    __tablename__ = "comments"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    post_id: Mapped[int] = mapped_column(
        ForeignKey("posts.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    author_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )

    # Relationships
    post: Mapped["Post"] = relationship(back_populates="comments")
    author: Mapped["User"] = relationship(foreign_keys=[author_id])  # noqa: F821

    def __repr__(self) -> str:
        return f"<Comment id={self.id} post={self.post_id} author={self.author_id}>"


class PostLike(Base):
    """Like on a post (one per user per post)."""

    __tablename__ = "post_likes"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    post_id: Mapped[int] = mapped_column(
        ForeignKey("posts.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )

    # One like per user per post
    __table_args__ = (
        UniqueConstraint("post_id", "user_id", name="uq_post_like"),
    )

    # Relationships
    post: Mapped["Post"] = relationship(back_populates="likes")
    user: Mapped["User"] = relationship(foreign_keys=[user_id])  # noqa: F821

    def __repr__(self) -> str:
        return f"<PostLike post={self.post_id} user={self.user_id}>"
