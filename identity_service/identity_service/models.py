import uuid

from django.contrib.auth.hashers import check_password, make_password
from django.core.validators import MaxLengthValidator, MinLengthValidator, RegexValidator
from django.db import models


class User(models.Model):
    class Role(models.TextChoices):
        USER = "user", "User"
        ADMIN = "admin", "Admin"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True, null=False)
    nickname = models.CharField(
        max_length=30,
        unique=True,
        validators=[
            MinLengthValidator(3),
            RegexValidator(
                regex=r"^[a-z0-9_.-]+$",
                message="Используй латиницу, цифры, точку, дефис или подчёркивание.",
            ),
        ],
    )
    password_hash = models.CharField(max_length=128, null=False)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.USER)
    clan_emoji = models.CharField(
        max_length=10,
        null=False,
        validators=[MinLengthValidator(1), MaxLengthValidator(10)],
    )
    created_at = models.DateTimeField(auto_now_add=True, null=False)

    def set_password(self, raw_password):
        self.password_hash = make_password(raw_password)

    def check_password(self, raw_password):
        return check_password(raw_password, self.password_hash)

    def __str__(self):
        return f"{self.nickname} ({self.role})"
