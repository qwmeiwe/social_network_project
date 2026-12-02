import json
import re
import threading
import time
from datetime import datetime, timedelta, timezone

import jwt
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from identity_service.identity_service.models import User

_login_rate_lock = threading.Lock()
_login_rate_events = {}


def api_error(status, code, message, details=None):
    return JsonResponse(
        {
            "error": {
                "code": code,
                "message": message,
                "details": details or [],
            }
        },
        status=status,
    )


def user_data(user):
    return {
        "id": str(user.id),
        "email": user.email,
        "nickname": user.nickname,
        "role": user.role,
        "clan_emoji": user.clan_emoji,
        "created_at": user.created_at.isoformat().replace("+00:00", "Z"),
    }


def read_json(request):
    if not request.content_type or request.content_type.split(";")[0] != "application/json":
        return None
    try:
        payload = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def issue_token(user):
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": str(user.id),
            "email": user.email,
            "nickname": user.nickname,
            "role": user.role,
            "clan_emoji": user.clan_emoji,
            "iat": now,
            "exp": now + timedelta(seconds=settings.JWT_ACCESS_TOKEN_SECONDS),
            "iss": settings.JWT_ISSUER,
        },
        settings.JWT_SECRET_KEY,
        algorithm="HS256",
    )


def bearer_claims(request):
    authorization = request.headers.get("Authorization", "")
    scheme, separator, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not separator or not token:
        return None, api_error(
            401, "UNAUTHORIZED", "Отсутствует или невалидный токен доступа"
        )
    try:
        claims = jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=["HS256"],
            issuer=settings.JWT_ISSUER,
            options={"require": ["sub", "role", "clan_emoji", "exp", "iss"]},
        )
    except jwt.InvalidTokenError:
        return None, api_error(
            401, "UNAUTHORIZED", "Отсутствует или невалидный токен доступа"
        )
    if claims.get("role") not in {User.Role.USER, User.Role.ADMIN}:
        return None, api_error(
            401, "UNAUTHORIZED", "Отсутствует или невалидный токен доступа"
        )
    return claims, None


def _login_rate_limited(request):
    now = time.monotonic()
    key = request.META.get("REMOTE_ADDR", "unknown")
    with _login_rate_lock:
        recent = [event for event in _login_rate_events.get(key, []) if now - event < 60]
        if len(recent) >= 10:
            _login_rate_events[key] = recent
            return True
        recent.append(now)
        _login_rate_events[key] = recent
        if len(_login_rate_events) > 10_000:
            _login_rate_events.clear()
    return False


def health_check(request):
    return JsonResponse({"status": "healthy", "service": "Identity Service"})


@csrf_exempt
def register(request):
    if request.method != "POST":
        return api_error(405, "METHOD_NOT_ALLOWED", "Метод не поддерживается")
    payload = read_json(request)
    if payload is None:
        return api_error(400, "VALIDATION_ERROR", "Ожидается корректный JSON-объект")
    email = payload.get("email")
    nickname = payload.get("nickname")
    password = payload.get("password")
    clan_emoji = payload.get("clan_emoji")
    details = []
    if not isinstance(email, str):
        details.append("email is required and must be valid")
    else:
        email = email.strip().lower()
        try:
            validate_email(email)
        except ValidationError:
            details.append("email is required and must be valid")
    if not isinstance(nickname, str):
        details.append("nickname is required")
    else:
        nickname = nickname.strip().lower()
        if not re.fullmatch(r"[a-z0-9_.-]{3,30}", nickname):
            details.append(
                "nickname must be 3-30 characters using lowercase letters, numbers, dot, dash or underscore"
            )
    if not isinstance(password, str) or not 8 <= len(password) <= 128:
        details.append("password must be between 8 and 128 characters")
    if (
        not isinstance(clan_emoji, str)
        or not clan_emoji.strip()
        or len(clan_emoji) > 10
    ):
        details.append("clan_emoji must be a non-empty string of at most 10 characters")
    if details:
        return api_error(400, "VALIDATION_ERROR", "Некорректные данные пользователя", details)
    clan_emoji = clan_emoji.strip()
    if clan_emoji == "👽":
        return api_error(
            400,
            "VALIDATION_ERROR",
            "Этот клан доступен только администраторам",
            ["clan_emoji is reserved"],
        )
    if User.objects.filter(email=email).exists():
        return api_error(400, "VALIDATION_ERROR", "Пользователь уже зарегистрирован", ["email already exists"])
    if User.objects.filter(nickname=nickname).exists():
        return api_error(400, "VALIDATION_ERROR", "Этот ник уже занят", ["nickname already exists"])

    user = User(
        email=email,
        nickname=nickname,
        clan_emoji=clan_emoji,
        role=User.Role.USER,
    )
    user.set_password(password)
    try:
        with transaction.atomic():
            user.save()
    except IntegrityError:
        return api_error(
            400,
            "VALIDATION_ERROR",
            "Email или ник уже используется",
            ["email or nickname already exists"],
        )
    return JsonResponse(
        {"user": user_data(user), "access_token": issue_token(user), "token_type": "Bearer"},
        status=201,
    )


@csrf_exempt
def login(request):
    if request.method != "POST":
        return api_error(405, "METHOD_NOT_ALLOWED", "Метод не поддерживается")
    if _login_rate_limited(request):
        return api_error(
            429,
            "RATE_LIMITED",
            "Слишком много попыток входа. Повторите позже.",
        )
    payload = read_json(request)
    if payload is None:
        return api_error(400, "VALIDATION_ERROR", "Ожидается корректный JSON-объект")
    email = payload.get("email")
    password = payload.get("password")
    if (
        not isinstance(email, str)
        or not isinstance(password, str)
        or not 1 <= len(password) <= 128
    ):
        return api_error(
            400,
            "VALIDATION_ERROR",
            "Некорректные данные входа",
            ["email and password are required; password must be at most 128 characters"],
        )
    user = User.objects.filter(email=email.strip().lower()).first()
    if user is None or not user.check_password(password):
        return api_error(401, "UNAUTHORIZED", "Неверный email или пароль")
    return JsonResponse(
        {"user": user_data(user), "access_token": issue_token(user), "token_type": "Bearer"}
    )


def current_user(request):
    claims, error = bearer_claims(request)
    if error:
        return error
    user = User.objects.filter(id=claims["sub"]).first()
    if user is None:
        return api_error(401, "UNAUTHORIZED", "Пользователь токена не найден")
    return JsonResponse({"user": user_data(user)})


def user_detail(request, user_id):
    claims, error = bearer_claims(request)
    if error:
        return error
    target = User.objects.filter(id=user_id).first()
    if target is None:
        return api_error(404, "NOT_FOUND", "Пользователь не найден")
    if claims["sub"] != str(target.id) and claims["role"] != User.Role.ADMIN:
        return api_error(
            403, "FORBIDDEN", "Недостаточно прав для выполнения операции"
        )
    return JsonResponse({"user": user_data(target)})


def public_profile(request, user_id):
    claims, error = bearer_claims(request)
    if error:
        return error
    target = User.objects.filter(id=user_id).first()
    if target is None:
        return api_error(404, "NOT_FOUND", "Пользователь не найден")
    return JsonResponse(
        {
            "profile": {
                "id": str(target.id),
                "nickname": target.nickname,
                "clan_emoji": target.clan_emoji,
            }
        }
    )


def admin_users(request):
    claims, error = bearer_claims(request)
    if error:
        return error
    if claims["role"] != User.Role.ADMIN:
        return api_error(
            403,
            "FORBIDDEN",
            "Недостаточно прав для выполнения операции",
            ["Требуются права администратора"],
        )
    users = User.objects.order_by("created_at")
    return JsonResponse({"data": [user_data(user) for user in users]})


def not_found(request, exception=None):
    return api_error(404, "NOT_FOUND", "Ресурс не найден")


def server_error(request):
    return api_error(500, "INTERNAL_ERROR", "Внутренняя ошибка сервера")
