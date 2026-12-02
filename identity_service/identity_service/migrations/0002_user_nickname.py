import re

from django.core.validators import MinLengthValidator, RegexValidator
from django.db import migrations, models


def populate_nicknames(apps, schema_editor):
    User = apps.get_model("identity_service", "User")
    used = set(
        User.objects.exclude(nickname__isnull=True)
        .exclude(nickname="")
        .values_list("nickname", flat=True)
    )
    for user in User.objects.filter(nickname__isnull=True).iterator():
        base = re.sub(r"[^a-z0-9_.-]", "", user.email.partition("@")[0].lower())[:24]
        base = base if len(base) >= 3 else f"user{str(user.pk).replace('-', '')[:8]}"
        nickname = base
        suffix = 2
        while nickname in used:
            tail = str(suffix)
            nickname = f"{base[:30 - len(tail)]}{tail}"
            suffix += 1
        used.add(nickname)
        User.objects.filter(pk=user.pk).update(nickname=nickname)


class Migration(migrations.Migration):
    dependencies = [("identity_service", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="user",
            name="nickname",
            field=models.CharField(max_length=30, null=True),
        ),
        migrations.RunPython(populate_nicknames, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="user",
            name="nickname",
            field=models.CharField(
                max_length=30,
                unique=True,
                validators=[
                    MinLengthValidator(3),
                    RegexValidator(
                        regex="^[a-z0-9_.-]+$",
                        message="Используй латиницу, цифры, точку, дефис или подчёркивание.",
                    ),
                ],
            ),
        ),
    ]
