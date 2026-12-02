import json
from io import StringIO

import pytest
from django.core.management import call_command

from identity_service.identity_service.models import User
from identity_service.identity_service.views import issue_token
from tests.conftest import bearer, register_identity

pytestmark = pytest.mark.django_db


def create_content_post(client, token, author, clan="🦊", content="Hello"):
    return client.post(
        "/posts",
        json={"author_id": author, "clan_emoji": clan, "content": content},
        headers=bearer(token),
    )


def login(identity_client, email="user@example.com"):
    return identity_client.post(
        "/auth/login",
        data=json.dumps({"email": email, "password": "secure-password-123"}),
        content_type="application/json",
    )


def identity_json(response):
    return json.loads(response.content)


def test_health_and_empty_feed(api_clients):
    content, identity = api_clients
    assert content.get("/health").status_code == 200
    page = content.get("/")
    assert page.status_code == 200
    assert b"feed-list" in page.data
    assert b'class="auth-required"' in page.data
    assert content.get("/static/app.js").status_code == 200
    assert content.get("/static/styles.css").status_code == 200
    _, account = register_identity(identity)
    response = content.get("/posts", headers=bearer(account["access_token"]))
    assert response.status_code == 200
    assert response.json == {"page": 1, "limit": 10, "total": 0, "data": []}


def test_feed_rejects_invalid_pagination(api_clients):
    content, identity = api_clients
    _, account = register_identity(identity)
    response = content.get(
        "/posts?page=zero&limit=3", headers=bearer(account["access_token"])
    )
    assert response.status_code == 400
    assert response.json["error"]["code"] == "VALIDATION_ERROR"
    assert response.json["error"]["details"]


def test_identity_cors_for_frontend_and_my_posts_filter(api_clients):
    content, identity = api_clients
    _, account = register_identity(identity)
    token = account["access_token"]
    post = create_content_post(content, token, account["user"]["id"])
    response = content.get(
        f"/posts?author_id={account['user']['id']}",
        headers=bearer(token),
    )
    assert response.status_code == 200
    assert [item["id"] for item in response.json["data"]] == [post.json["id"]]

    preflight = identity.options(
        "/auth/login",
        HTTP_HOST="127.0.0.1:8000",
        headers={
            "Origin": "http://127.0.0.1:5000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert preflight.status_code == 204
    assert preflight["Access-Control-Allow-Origin"] == "http://127.0.0.1:5000"
    rejected = identity.options(
        "/auth/login",
        HTTP_HOST="127.0.0.1:8000",
        headers={
            "Origin": "http://evil.example:5000",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert "Access-Control-Allow-Origin" not in rejected


def test_registration_login_and_me_exclude_password_hash(api_clients):
    _, identity = api_clients
    created, registered = register_identity(identity, role="admin")
    assert created.status_code == 201
    assert registered["user"]["role"] == "user"
    assert registered["user"]["nickname"] == "user"
    assert "password_hash" not in registered["user"]
    assert "secure-password-123" not in created.content.decode()

    authenticated = login(identity)
    assert authenticated.status_code == 200
    token = identity_json(authenticated)["access_token"]
    current = identity.get("/auth/me", headers=bearer(token))
    assert current.status_code == 200
    assert identity_json(current)["user"]["email"] == "user@example.com"
    assert identity_json(current)["user"]["nickname"] == "user"
    public_profile = identity.get(
        f"/profiles/{registered['user']['id']}",
        headers=bearer(token),
        HTTP_HOST="127.0.0.1:8000",
    )
    assert public_profile.status_code == 200
    assert identity_json(public_profile)["profile"] == {
        "id": registered["user"]["id"],
        "nickname": "user",
        "clan_emoji": "🦊",
    }


def test_registration_validates_fields_and_duplicate_email(api_clients):
    _, identity = api_clients
    bad = identity.post(
        "/auth/register",
        data=json.dumps(
            {"email": "not-an-email", "password": "short", "clan_emoji": ""}
        ),
        content_type="application/json",
    )
    assert bad.status_code == 400
    assert identity_json(bad)["error"]["details"]
    assert register_identity(identity)[0].status_code == 201
    assert register_identity(identity)[0].status_code == 400
    nickname_taken = identity.post(
        "/auth/register",
        data=json.dumps(
            {
                "email": "different@example.com",
                "nickname": "user",
                "password": "secure-password-123",
                "clan_emoji": "🦊",
            }
        ),
        content_type="application/json",
    )
    assert nickname_taken.status_code == 400
    assert "nickname already exists" in identity_json(nickname_taken)["error"]["details"]
    invalid_nickname = identity.post(
        "/auth/register",
        data=json.dumps(
            {
                "email": "another@example.com",
                "nickname": "x!",
                "password": "secure-password-123",
                "clan_emoji": "🦊",
            }
        ),
        content_type="application/json",
    )
    assert invalid_nickname.status_code == 400
    alien_signup = identity.post(
        "/auth/register",
        data=json.dumps(
            {
                "email": "alien@example.com",
                "nickname": "alien",
                "password": "secure-password-123",
                "clan_emoji": "👽",
            }
        ),
        content_type="application/json",
    )
    assert alien_signup.status_code == 400
    assert "clan_emoji is reserved" in identity_json(alien_signup)["error"]["details"]


def test_login_rejects_invalid_credentials_and_missing_auth(api_clients):
    content, identity = api_clients
    register_identity(identity)
    bad_login = identity.post(
        "/auth/login",
        data=json.dumps({"email": "user@example.com", "password": "incorrect"}),
        content_type="application/json",
    )
    assert bad_login.status_code == 401
    assert content.post("/posts", json={}).status_code == 401
    assert identity.get("/auth/me").status_code == 401


def test_login_rate_limit_returns_json_429(api_clients):
    _, identity = api_clients
    responses = [
        identity.post(
            "/auth/login",
            data=json.dumps({"email": "unknown@example.com", "password": "wrong"}),
            content_type="application/json",
        )
        for _ in range(11)
    ]
    assert responses[-1].status_code == 429
    assert identity_json(responses[-1])["error"]["code"] == "RATE_LIMITED"


def test_post_create_validation_spoofing_and_missing_resource(api_clients):
    content, identity = api_clients
    _, account = register_identity(identity)
    token = account["access_token"]
    invalid = create_content_post(content, token, account["user"]["id"], content="x" * 281)
    assert invalid.status_code == 400
    assert invalid.json["error"]["code"] == "VALIDATION_ERROR"

    invalid_clan = create_content_post(
        content, token, account["user"]["id"], clan="🦊" * 11
    )
    assert invalid_clan.status_code == 400
    spoofed = create_content_post(content, token, "another-user")
    assert spoofed.status_code == 403
    assert content.get(
        "/posts/does-not-exist", headers=bearer(token)
    ).status_code == 404


def test_post_crud_enforces_ownership(api_clients):
    content, identity = api_clients
    _, first = register_identity(identity)
    _, second = register_identity(identity, email="second@example.com", clan="🐸")
    created = create_content_post(
        content, first["access_token"], first["user"]["id"]
    )
    assert created.status_code == 201
    post_id = created.json["id"]
    assert content.get(
        f"/posts/{post_id}", headers=bearer(first["access_token"])
    ).status_code == 200

    forbidden = content.put(
        f"/posts/{post_id}",
        json={"content": "not the owner"},
        headers=bearer(second["access_token"]),
    )
    assert forbidden.status_code == 403
    updated = content.patch(
        f"/posts/{post_id}",
        json={"content": "updated"},
        headers=bearer(first["access_token"]),
    )
    assert updated.status_code == 200
    assert updated.json["content"] == "updated"

    deleted = content.delete(
        f"/posts/{post_id}", headers=bearer(first["access_token"])
    )
    assert deleted.status_code == 204
    assert content.get(
        f"/posts/{post_id}", headers=bearer(first["access_token"])
    ).status_code == 404


def test_feed_filters_clan_and_paginates_chronologically(api_clients):
    content, identity = api_clients
    _, fox = register_identity(identity)
    _, frog = register_identity(identity, email="frog@example.com", clan="🐸")
    for index in range(3):
        assert create_content_post(
            content, fox["access_token"], fox["user"]["id"], content=f"fox-{index}"
        ).status_code == 201
    assert create_content_post(
        content, frog["access_token"], frog["user"]["id"], clan="🐸", content="frog"
    ).status_code == 201

    response = content.get(
        "/posts?page=1&limit=2&clan_emoji=%F0%9F%A6%8A",
        headers=bearer(fox["access_token"]),
    )
    assert response.status_code == 200
    assert response.json["total"] == 3
    assert len(response.json["data"]) == 2
    assert all(post["clan_emoji"] == "🦊" for post in response.json["data"])
    assert response.json["data"][0]["content"] == "fox-2"


def test_likes_bookmarks_comments_reposts_and_cascade(api_clients):
    content, identity = api_clients
    _, account = register_identity(identity)
    token = account["access_token"]
    post = create_content_post(content, token, account["user"]["id"]).json
    post_id = post["id"]
    assert content.post(
        f"/posts/{post_id}/comments", json={"content": "anonymous"}
    ).status_code == 401

    liked = content.post(f"/posts/{post_id}/likes", headers=bearer(token))
    assert liked.status_code == 200
    assert liked.json["likes_count"] == 1
    assert liked.json["liked_by_me"] is True
    assert content.post(f"/posts/{post_id}/likes", headers=bearer(token)).json[
        "likes_count"
    ] == 1

    bookmarked = content.post(f"/posts/{post_id}/bookmarks", headers=bearer(token))
    assert bookmarked.status_code == 200
    assert content.get("/bookmarks", headers=bearer(token)).json["total"] == 1
    feed_item = content.get("/posts", headers=bearer(token)).json["data"][0]
    assert feed_item["bookmarked_by_me"] is True

    comment = content.post(
        f"/posts/{post_id}/comments",
        json={"content": "A comment"},
        headers=bearer(token),
    )
    assert comment.status_code == 201
    comment_id = comment.json["id"]
    assert content.post(
        f"/comments/{comment_id}/likes", headers=bearer(token)
    ).json["likes_count"] == 1
    comments = content.get(
        f"/posts/{post_id}/comments", headers=bearer(token)
    ).json
    assert comments[0]["likes_count"] == 1
    assert comments[0]["liked_by_me"] is True

    repost = content.post(f"/posts/{post_id}/repost", headers=bearer(token))
    assert repost.status_code == 201
    assert repost.json["repost_of_id"] == post_id
    repost_id = repost.json["id"]

    assert content.delete(f"/posts/{post_id}", headers=bearer(token)).status_code == 204
    assert content.get(
        f"/posts/{repost_id}", headers=bearer(token)
    ).json["repost_of_id"] is None
    assert content.get("/bookmarks", headers=bearer(token)).json["total"] == 0
    assert content.get(
        f"/posts/{post_id}/comments", headers=bearer(token)
    ).status_code == 404


def test_admin_routes_and_cross_user_profile_access(api_clients):
    content, identity = api_clients
    _, user_data = register_identity(identity)
    _, admin_user_data = register_identity(
        identity, email="admin@example.com", clan="🦊"
    )
    call_command(
        "promote_user",
        email="admin@example.com",
        stdout=StringIO(),
    )
    account = User.objects.get(id=admin_user_data["user"]["id"])
    assert account.clan_emoji == "👽"
    admin_token = issue_token(account)

    forbidden = identity.get(
        "/admin/users", headers=bearer(user_data["access_token"])
    )
    assert forbidden.status_code == 403
    assert identity.get(
        f"/users/{account.id}", headers=bearer(user_data["access_token"])
    ).status_code == 403
    allowed = identity.get("/admin/users", headers=bearer(admin_token))
    assert allowed.status_code == 200
    assert len(identity_json(allowed)["data"]) == 2
    post = create_content_post(
        content, user_data["access_token"], user_data["user"]["id"]
    )
    cannot_edit = content.put(
        f"/posts/{post.json['id']}",
        json={"content": "admin cannot edit чужой post"},
        headers=bearer(admin_token),
    )
    assert cannot_edit.status_code == 403
    removed = content.delete(
        f"/posts/{post.json['id']}", headers=bearer(admin_token)
    )
    assert removed.status_code == 204


def test_viewing_posts_requires_authentication(api_clients):
    content, identity = api_clients
    _, account = register_identity(identity)
    post = create_content_post(
        content, account["access_token"], account["user"]["id"]
    )
    assert content.get("/posts").status_code == 401
    assert content.get(f"/posts/{post.json['id']}").status_code == 401
    assert content.get(f"/posts/{post.json['id']}/comments").status_code == 401
    assert content.get(
        "/posts", headers=bearer(account["access_token"])
    ).status_code == 200
    assert identity.get(
        f"/profiles/{account['user']['id']}"
    ).status_code == 401


def test_profile_lists_users_posts_and_reposts(api_clients):
    content, identity = api_clients
    _, author = register_identity(identity, email="profile-author@example.com")
    _, visitor = register_identity(identity, email="profile-visitor@example.com", clan="🐸")
    original = create_content_post(
        content, author["access_token"], author["user"]["id"], content="Original post"
    )
    repost = content.post(
        f"/posts/{original.json['id']}/repost",
        headers=bearer(visitor["access_token"]),
    )
    assert repost.status_code == 201

    profile = identity.get(
        f"/profiles/{author['user']['id']}",
        headers=bearer(visitor["access_token"]),
        HTTP_HOST="127.0.0.1:8000",
    )
    assert profile.status_code == 200
    posts = content.get(
        f"/posts?author_id={author['user']['id']}",
        headers=bearer(visitor["access_token"]),
    )
    assert [post["id"] for post in posts.json["data"]] == [original.json["id"]]
    visitor_posts = content.get(
        f"/posts?author_id={visitor['user']['id']}",
        headers=bearer(author["access_token"]),
    )
    assert [post["id"] for post in visitor_posts.json["data"]] == [repost.json["id"]]


def test_alien_clan_feed_is_visible_to_regular_users(api_clients):
    content, identity = api_clients
    _, admin = register_identity(identity, email="alien-admin@example.com")
    call_command("promote_user", email="alien-admin@example.com", stdout=StringIO())
    admin_user = User.objects.get(id=admin["user"]["id"])
    alien_token = issue_token(admin_user)
    _, member = register_identity(identity, email="member@example.com", clan="🐸")
    admin_post = create_content_post(
        content, alien_token, str(admin_user.id), clan="👽", content="Admin news"
    )
    response = content.get(
        "/posts?clan_emoji=%F0%9F%91%BD",
        headers=bearer(member["access_token"]),
    )
    assert response.status_code == 200
    assert [post["id"] for post in response.json["data"]] == [admin_post.json["id"]]


def test_invalid_token_and_json_errors_have_common_shape(api_clients):
    content, identity = api_clients
    invalid_token = content.post(
        "/posts",
        json={},
        headers={"Authorization": "Bearer invalid.token"},
    )
    assert invalid_token.status_code == 401
    assert set(invalid_token.json["error"]) == {"code", "message", "details"}
    assert content.get("/missing-route").status_code == 404
    assert identity.get("/missing-route").status_code == 404
    malformed = identity.post(
        "/auth/register", data="{", content_type="application/json"
    )
    assert malformed.status_code == 400
    assert set(identity_json(malformed)["error"]) == {"code", "message", "details"}
