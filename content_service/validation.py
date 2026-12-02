def validate_post_content(content):
    if not isinstance(content, str) or not content.strip():
        return ["content must be a non-empty string"]
    if len(content) > 280:
        return ["content must not exceed 280 characters"]
    return []


def validate_clan_emoji(clan_emoji):
    if (
        not isinstance(clan_emoji, str)
        or not clan_emoji.strip()
        or len(clan_emoji) > 10
    ):
        return ["clan_emoji must be a non-empty string of at most 10 characters"]
    return []


def can_edit_post(user_id, author_id):
    return user_id == author_id


def can_delete_post(user_id, role, author_id):
    return user_id == author_id or role == "admin"
