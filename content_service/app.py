import os
import threading
import time
from functools import wraps
from pathlib import Path
from uuid import uuid4

import jwt
from dotenv import load_dotenv
from flask import Flask, current_app, g, jsonify, render_template, request
from sqlalchemy import event
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.exceptions import HTTPException

from content_service.database import (
    BookmarkModel,
    CommentLikeModel,
    CommentModel,
    LikeModel,
    PostModel,
    database_uri,
    db,
)
from content_service.repository import (
    PostRepository,
    serialize_comment_list,
    serialize_post,
    user_bookmarks,
    user_has_bookmark,
    user_has_comment_like,
    user_has_like,
)
from content_service.validation import (
    can_delete_post,
    can_edit_post,
    validate_clan_emoji,
    validate_post_content,
)

load_dotenv()

JWT_ISSUER = "social-network-identity"
_rate_lock = threading.Lock()
_rate_events = {}


def create_app(test_config=None):
    frontend_dir = Path(__file__).resolve().parent.parent / "frontend"
    app = Flask(
        __name__,
        template_folder=str(frontend_dir / "templates"),
        static_folder=str(frontend_dir / "static"),
        static_url_path="/static",
    )
    app.config.from_mapping(
        SQLALCHEMY_DATABASE_URI=database_uri(),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        JWT_SECRET_KEY=os.getenv(
            "JWT_SECRET_KEY", "local-development-only-secret-change-me"
        ),
        JWT_ISSUER=JWT_ISSUER,
        MAX_CONTENT_LENGTH=1024 * 1024,
    )
    if test_config:
        app.config.update(test_config)
    if os.getenv("APP_ENV") == "production":
        jwt_secret = app.config["JWT_SECRET_KEY"]
        if (
            len(jwt_secret) < 32
            or jwt_secret.startswith("replace-with-")
            or jwt_secret == "local-development-only-secret-change-me"
        ):
            raise RuntimeError(
                "Set a strong JWT_SECRET_KEY of at least 32 characters in production"
            )

    db.init_app(app)

    if str(app.config["SQLALCHEMY_DATABASE_URI"]).startswith("sqlite"):
        with app.app_context():
            @event.listens_for(db.engine, "connect")
            def enable_sqlite_foreign_keys(connection, _record):
                cursor = connection.cursor()
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.close()

    def error_response(status, code, message, details=None):
        return (
            jsonify(
                {
                    "error": {
                        "code": code,
                        "message": message,
                        "details": details or [],
                    }
                }
            ),
            status,
        )

    def body_json():
        if not request.is_json:
            return None
        data = request.get_json(silent=True)
        return data if isinstance(data, dict) else None

    def parse_pagination():
        try:
            page = int(request.args.get("page", "1"))
            limit = int(request.args.get("limit", "10"))
        except ValueError:
            return None, None, ["page and limit must be integers"]
        if page < 1:
            return None, None, ["page must be at least 1"]
        if not 1 <= limit <= 100:
            return None, None, ["limit must be between 1 and 100"]
        return page, limit, []

    def authenticate_request():
        authorization = request.headers.get("Authorization", "")
        scheme, separator, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not separator or not token:
            return error_response(
                401, "UNAUTHORIZED", "Отсутствует или невалидный токен доступа"
            )
        try:
            claims = jwt.decode(
                token,
                current_app.config["JWT_SECRET_KEY"],
                algorithms=["HS256"],
                issuer=current_app.config["JWT_ISSUER"],
                options={"require": ["sub", "role", "clan_emoji", "exp", "iss"]},
            )
        except jwt.InvalidTokenError:
            return error_response(
                401, "UNAUTHORIZED", "Отсутствует или невалидный токен доступа"
            )
        if claims.get("role") not in {"user", "admin"} or not claims.get("sub"):
            return error_response(
                401, "UNAUTHORIZED", "Отсутствует или невалидный токен доступа"
            )
        g.current_user = claims
        return None

    def authenticated(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            auth_error = authenticate_request()
            if auth_error:
                return auth_error
            return view(*args, **kwargs)

        return wrapped

    def rate_limited(limit_key, maximum, window):
        def decorate(view):
            @wraps(view)
            def wrapped(*args, **kwargs):
                now = time.monotonic()
                key = (limit_key, request.remote_addr or "unknown")
                with _rate_lock:
                    recent = [
                        event
                        for event in _rate_events.get(key, [])
                        if now - event < window
                    ]
                    if len(recent) >= maximum:
                        _rate_events[key] = recent
                        return error_response(
                            429,
                            "RATE_LIMITED",
                            "Слишком много запросов. Повторите позже.",
                        )
                    recent.append(now)
                    _rate_events[key] = recent
                    if len(_rate_events) > 10_000:
                        _rate_events.clear()
                return view(*args, **kwargs)

            return wrapped

        return decorate

    def get_post_or_error(post_id):
        post = PostRepository.get_by_id(post_id)
        if post is None:
            return None, error_response(404, "NOT_FOUND", "Пост не найден")
        return post, None

    def optional_user_id():
        authorization = request.headers.get("Authorization", "")
        scheme, separator, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not separator or not token:
            return None
        try:
            claims = jwt.decode(
                token,
                current_app.config["JWT_SECRET_KEY"],
                algorithms=["HS256"],
                issuer=current_app.config["JWT_ISSUER"],
                options={"require": ["sub", "role", "clan_emoji", "exp", "iss"]},
            )
        except jwt.InvalidTokenError:
            return None
        if claims.get("role") not in {"user", "admin"}:
            return None
        return claims.get("sub")

    def require_post_editor(post):
        if can_edit_post(g.current_user["sub"], post.author_id):
            return None
        return error_response(
            403, "FORBIDDEN", "Недостаточно прав для выполнения операции"
        )

    def require_post_deleter(post):
        if can_delete_post(
            g.current_user["sub"], g.current_user["role"], post.author_id
        ):
            return None
        return error_response(
            403, "FORBIDDEN", "Недостаточно прав для выполнения операции"
        )

    @app.errorhandler(HTTPException)
    def handle_http_error(error):
        code = "NOT_FOUND" if error.code == 404 else "HTTP_ERROR"
        message = "Ресурс не найден" if error.code == 404 else error.description
        return error_response(error.code or 500, code, message)

    @app.errorhandler(SQLAlchemyError)
    def handle_database_error(error):
        db.session.rollback()
        app.logger.exception("Database operation failed: %s", error)
        return error_response(500, "INTERNAL_ERROR", "Ошибка базы данных")

    @app.get("/health")
    def health_check():
        return jsonify({"status": "healthy", "service": "Content Service"}), 200

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/posts")
    @authenticated
    def get_posts():
        page, limit, details = parse_pagination()
        if details:
            return error_response(400, "VALIDATION_ERROR", "Некорректные параметры", details)
        clan_filter = request.args.get("clan_emoji")
        clan_errors = validate_clan_emoji(clan_filter) if clan_filter is not None else []
        if clan_errors:
            return error_response(
                400,
                "VALIDATION_ERROR",
                "Некорректный фильтр клана",
                clan_errors,
            )
        author_id = request.args.get("author_id")
        query = PostModel.query
        if clan_filter:
            query = query.filter_by(clan_emoji=clan_filter)
        if author_id:
            query = query.filter_by(author_id=author_id)
        total = query.count()
        posts = (
            query.order_by(PostModel.created_at.desc(), PostModel.id.desc())
            .offset((page - 1) * limit)
            .limit(limit)
            .all()
        )
        user_id = g.current_user["sub"]
        return jsonify(
            {
                "page": page,
                "limit": limit,
                "total": total,
                "data": [serialize_post(post, user_id) for post in posts],
            }
        ), 200

    @app.post("/posts")
    @authenticated
    @rate_limited(
        "create-post",
        maximum=20,
        window=60,
    )
    def create_post():
        data = body_json()
        if data is None:
            return error_response(
                400, "VALIDATION_ERROR", "Ожидается корректный JSON-объект"
            )
        details = []
        author_id = data.get("author_id")
        clan_emoji = data.get("clan_emoji")
        content = data.get("content")
        if not isinstance(author_id, str) or not author_id.strip() or len(author_id) > 50:
            details.append("author_id is required and must be at most 50 characters")
        details.extend(validate_clan_emoji(clan_emoji))
        details.extend(validate_post_content(content))
        repost_of_id = data.get("repost_of_id")
        if repost_of_id is not None and (
            not isinstance(repost_of_id, str) or not repost_of_id.strip()
        ):
            details.append("repost_of_id must be a non-empty post ID or null")
        if details:
            return error_response(400, "VALIDATION_ERROR", "Некорректные данные поста", details)
        if author_id != g.current_user["sub"] or clan_emoji != g.current_user["clan_emoji"]:
            return error_response(
                403,
                "FORBIDDEN",
                "Нельзя публиковать от имени другого пользователя или клана",
            )
        if repost_of_id is not None and PostRepository.get_by_id(repost_of_id) is None:
            return error_response(404, "NOT_FOUND", "Исходный пост не найден")

        post = PostRepository.create(
            {
                "id": str(uuid4()),
                "author_id": author_id,
                "clan_emoji": clan_emoji,
                "content": content,
                "repost_of_id": repost_of_id,
            }
        )
        return jsonify(serialize_post(post, g.current_user["sub"])), 201

    @app.get("/posts/<post_id>")
    @authenticated
    def get_post(post_id):
        post, error = get_post_or_error(post_id)
        return error if error else (jsonify(serialize_post(post, g.current_user["sub"])), 200)

    @app.route("/posts/<post_id>", methods=["PUT", "PATCH"])
    @authenticated
    def update_post(post_id):
        post, error = get_post_or_error(post_id)
        if error:
            return error
        permission_error = require_post_editor(post)
        if permission_error:
            return permission_error
        data = body_json()
        if data is None:
            return error_response(
                400, "VALIDATION_ERROR", "Ожидается корректный JSON-объект"
            )
        details = validate_post_content(data.get("content"))
        if details:
            return error_response(400, "VALIDATION_ERROR", "Некорректный текст поста", details)
        post.content = data["content"]
        db.session.commit()
        return jsonify(serialize_post(post, g.current_user["sub"])), 200

    @app.delete("/posts/<post_id>")
    @authenticated
    def delete_post(post_id):
        post, error = get_post_or_error(post_id)
        if error:
            return error
        permission_error = require_post_deleter(post)
        if permission_error:
            return permission_error
        PostRepository.delete(post)
        return "", 204

    @app.route("/posts/<post_id>/likes", methods=["POST", "DELETE"])
    @authenticated
    def post_like(post_id):
        post, error = get_post_or_error(post_id)
        if error:
            return error
        user_id = g.current_user["sub"]
        existing = user_has_like(post_id, user_id)
        if request.method == "POST":
            if existing is None:
                db.session.add(
                    LikeModel(
                        post_id=post_id,
                        user_id=user_id,
                        clan_emoji=g.current_user["clan_emoji"],
                    )
                )
                db.session.commit()
            return jsonify(serialize_post(post, user_id)), 200
        if existing is not None:
            db.session.delete(existing)
            db.session.commit()
        return "", 204

    @app.route("/posts/<post_id>/bookmarks", methods=["POST", "DELETE"])
    @authenticated
    def post_bookmark(post_id):
        _, error = get_post_or_error(post_id)
        if error:
            return error
        user_id = g.current_user["sub"]
        existing = user_has_bookmark(post_id, user_id)
        if request.method == "POST":
            if existing is None:
                db.session.add(BookmarkModel(post_id=post_id, user_id=user_id))
                db.session.commit()
            return jsonify({"bookmarked": True, "post_id": post_id}), 200
        if existing is not None:
            db.session.delete(existing)
            db.session.commit()
        return "", 204

    @app.get("/bookmarks")
    @authenticated
    def get_bookmarks():
        page, limit, details = parse_pagination()
        if details:
            return error_response(400, "VALIDATION_ERROR", "Некорректные параметры", details)
        posts, total = user_bookmarks(g.current_user["sub"], page, limit)
        return jsonify(
            {
                "page": page,
                "limit": limit,
                "total": total,
                "data": [
                    serialize_post(post, g.current_user["sub"]) for post in posts
                ],
            }
        ), 200

    @app.route("/posts/<post_id>/comments", methods=["GET", "POST"])
    @authenticated
    def post_comments(post_id):
        post, error = get_post_or_error(post_id)
        if error:
            return error
        if request.method == "GET":
            comments = (
                CommentModel.query.filter_by(post_id=post.id)
                .order_by(CommentModel.likes_count.desc(), CommentModel.created_at.asc())
                .all()
            )
            return jsonify(serialize_comment_list(comments, g.current_user["sub"])), 200
        return create_comment(post)

    def create_comment(post):
        data = body_json()
        if data is None:
            return error_response(400, "VALIDATION_ERROR", "Ожидается корректный JSON-объект")
        content = data.get("content")
        details = []
        if not isinstance(content, str) or not content.strip():
            details.append("comment content must be a non-empty string")
        elif len(content) > 2000:
            details.append("comment content must not exceed 2000 characters")
        if details:
            return error_response(400, "VALIDATION_ERROR", "Некорректный комментарий", details)
        comment = CommentModel(
            post_id=post.id,
            author_id=g.current_user["sub"],
            content=content,
        )
        db.session.add(comment)
        db.session.commit()
        return jsonify(
            {
                "id": comment.id,
                "post_id": comment.post_id,
                "author_id": comment.author_id,
                "content": comment.content,
                "likes_count": comment.likes_count,
                "liked_by_me": True,
                "created_at": comment.created_at.isoformat() + "Z",
            }
        ), 201

    @app.route("/comments/<comment_id>/likes", methods=["POST", "DELETE"])
    @authenticated
    def comment_like(comment_id):
        comment = db.session.get(CommentModel, comment_id)
        if comment is None:
            return error_response(404, "NOT_FOUND", "Комментарий не найден")
        user_id = g.current_user["sub"]
        existing = user_has_comment_like(comment_id, user_id)
        if request.method == "POST":
            if existing is None:
                db.session.add(CommentLikeModel(comment_id=comment_id, user_id=user_id))
                comment.likes_count += 1
                db.session.commit()
            return jsonify(
                {
                    "id": comment.id,
                    "likes_count": comment.likes_count,
                }
            ), 200
        if existing is not None:
            db.session.delete(existing)
            comment.likes_count = max(0, comment.likes_count - 1)
            db.session.commit()
        return "", 204

    @app.post("/posts/<post_id>/repost")
    @authenticated
    def repost_post(post_id):
        original, error = get_post_or_error(post_id)
        if error:
            return error
        repost = PostRepository.create(
            {
                "author_id": g.current_user["sub"],
                "clan_emoji": g.current_user["clan_emoji"],
                "content": original.content,
                "repost_of_id": original.id,
            }
        )
        return jsonify(serialize_post(repost, g.current_user["sub"])), 201

    @app.cli.command("init-db")
    def init_db_command():
        db.create_all()
        print("Content database initialized.")

    return app


app = create_app()


if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(
        host=os.getenv("HOST", "0.0.0.0"),
        debug=os.getenv("APP_ENV") != "production",
        port=5000,
    )
