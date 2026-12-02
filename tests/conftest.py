import json

import pytest
from django.conf import settings as django_settings
from django.test import Client

from content_service.app import create_app
from content_service.app import _rate_events, _rate_lock
from content_service.database import db
from identity_service.identity_service.views import _login_rate_events, _login_rate_lock


@pytest.fixture
def api_clients():
    with _rate_lock:
        _rate_events.clear()
    with _login_rate_lock:
        _login_rate_events.clear()
    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite://",
            "JWT_SECRET_KEY": django_settings.JWT_SECRET_KEY,
        }
    )
    with app.app_context():
        db.drop_all()
        db.create_all()
    with app.test_client() as content_client:
        yield content_client, Client()
    with app.app_context():
        db.session.remove()
        db.drop_all()


def register_identity(identity_client, email="user@example.com", clan="🦊", role=None):
    payload = {
        "email": email,
        "nickname": email.split("@", 1)[0].lower().replace(".", "_"),
        "password": "secure-password-123",
        "clan_emoji": clan,
    }
    if role is not None:
        payload["role"] = role
    response = identity_client.post(
        "/auth/register",
        data=json.dumps(payload),
        content_type="application/json",
    )
    return response, json.loads(response.content)


def bearer(token):
    return {"Authorization": f"Bearer {token}"}
