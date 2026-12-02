from django.core.management.base import BaseCommand, CommandError

from identity_service.identity_service.models import User


class Command(BaseCommand):
    help = "Promote an existing user to admin and assign the alien clan emoji."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)

    def handle(self, *args, **options):
        email = options["email"].strip().lower()
        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist as error:
            raise CommandError(f"No user exists with email {email}") from error
        fields = []
        if user.role != User.Role.ADMIN:
            user.role = User.Role.ADMIN
            fields.append("role")
        if user.clan_emoji != "👽":
            user.clan_emoji = "👽"
            fields.append("clan_emoji")
        if fields:
            user.save(update_fields=fields)
        self.stdout.write(self.style.SUCCESS(f"{email} now has the admin role."))
