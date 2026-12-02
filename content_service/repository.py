from sqlalchemy import func

from content_service.database import (
    BookmarkModel,
    CommentLikeModel,
    CommentModel,
    LikeModel,
    PostModel,
    db,
)


class PostRepository:
    @staticmethod
    def get_all(clan_emoji=None, page=1, limit=10):
        query = PostModel.query
        if clan_emoji:
            query = query.filter_by(clan_emoji=clan_emoji)
        total = query.count()
        posts = (
            query.order_by(PostModel.created_at.desc(), PostModel.id.desc())
            .offset((page - 1) * limit)
            .limit(limit)
            .all()
        )
        return posts, total

    @staticmethod
    def get_by_id(post_id):
        return db.session.get(PostModel, post_id)

    @staticmethod
    def create(post_data):
        post = PostModel(**post_data)
        db.session.add(post)
        db.session.commit()
        return post

    @staticmethod
    def delete(post):
        PostModel.query.filter_by(repost_of_id=post.id).update(
            {PostModel.repost_of_id: None},
            synchronize_session=False,
        )
        db.session.delete(post)
        db.session.commit()


def top_comment(post_id):
    return (
        CommentModel.query.filter_by(post_id=post_id)
        .order_by(CommentModel.likes_count.desc(), CommentModel.created_at.asc())
        .first()
    )


def comment_likes_count(comment_id):
    return db.session.query(func.count(CommentLikeModel.id)).filter_by(
        comment_id=comment_id
    ).scalar()


def serialize_comment(comment, user_id=None):
    return {
        "id": comment.id,
        "post_id": comment.post_id,
        "author_id": comment.author_id,
        "content": comment.content,
        "likes_count": comment.likes_count,
        "liked_by_me": bool(
            user_id
            and CommentLikeModel.query.filter_by(
                comment_id=comment.id, user_id=user_id
            ).first()
        ),
        "created_at": comment.created_at.isoformat() + "Z",
    }


def serialize_post(post, user_id=None):
    top = top_comment(post.id)
    return {
        "id": post.id,
        "author_id": post.author_id,
        "clan_emoji": post.clan_emoji,
        "content": post.content,
        "repost_of_id": post.repost_of_id,
        "created_at": post.created_at.isoformat() + "Z",
        "likes_count": len(post.likes),
        "comments_count": CommentModel.query.filter_by(post_id=post.id).count(),
        "bookmarks_count": len(post.bookmarks),
        "reposts_count": PostModel.query.filter_by(repost_of_id=post.id).count(),
        "liked_by_clans": sorted({like.clan_emoji for like in post.likes}),
        "liked_by_me": bool(
            user_id
            and LikeModel.query.filter_by(post_id=post.id, user_id=user_id).first()
        ),
        "bookmarked_by_me": bool(
            user_id
            and BookmarkModel.query.filter_by(post_id=post.id, user_id=user_id).first()
        ),
        "top_comment": serialize_comment(top, user_id) if top else None,
    }


def serialize_comment_list(comments, user_id=None):
    return [serialize_comment(comment, user_id) for comment in comments]


def user_bookmarks(user_id, page, limit):
    query = (
        PostModel.query.join(BookmarkModel)
        .filter(BookmarkModel.user_id == user_id)
        .order_by(BookmarkModel.created_at.desc())
    )
    return query.offset((page - 1) * limit).limit(limit).all(), query.count()


def user_has_comment_like(comment_id, user_id):
    return CommentLikeModel.query.filter_by(
        comment_id=comment_id, user_id=user_id
    ).first()


def user_has_like(post_id, user_id):
    return LikeModel.query.filter_by(post_id=post_id, user_id=user_id).first()


def user_has_bookmark(post_id, user_id):
    return BookmarkModel.query.filter_by(post_id=post_id, user_id=user_id).first()
