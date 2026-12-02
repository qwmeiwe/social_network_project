from content_service.validation import (
    can_delete_post,
    can_edit_post,
    validate_clan_emoji,
    validate_post_content,
)
from identity_service.identity_service.models import User


def test_post_content_accepts_exact_280_characters():
    assert validate_post_content("x" * 280) == []


def test_post_content_rejects_281_characters():
    assert validate_post_content("x" * 281)


def test_post_content_rejects_empty_or_whitespace():
    assert validate_post_content("")
    assert validate_post_content("   ")


def test_clan_emoji_accepts_emoji():
    assert validate_clan_emoji("🦊") == []


def test_clan_emoji_rejects_empty_and_overlong_values():
    assert validate_clan_emoji("")
    assert validate_clan_emoji("🦊" * 11)


def test_post_permissions_allow_admin_delete_but_not_editing_others_posts():
    assert can_edit_post("user-1", "user-1")
    assert not can_edit_post("admin-1", "user-1")
    assert can_delete_post("user-1", "user", "user-1")
    assert can_delete_post("admin-1", "admin", "user-1")
    assert not can_delete_post("user-2", "user", "user-1")


def test_user_password_is_hashed_and_checked():
    user = User(email="unit@example.com", clan_emoji="🚀")
    user.set_password("secure-password-123")

    assert user.password_hash != "secure-password-123"
    assert user.check_password("secure-password-123")
    assert not user.check_password("wrong-password")
