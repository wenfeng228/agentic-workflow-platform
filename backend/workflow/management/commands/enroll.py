from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from workflow.models import Member, Tenant


class Command(BaseCommand):
    help = "Enroll an existing Django user without moving an existing membership."

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument("tenant")
        parser.add_argument("--review", action="store_true")
        parser.add_argument("--read-only", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        user = get_user_model().objects.filter(username=options["username"]).first()
        if not user or Member.objects.filter(user=user).exists():
            raise CommandError("User missing or already enrolled")
        tenant, _ = Tenant.objects.get_or_create(name=options["tenant"])
        Member.objects.create(
            user=user,
            tenant=tenant,
            can_edit=not options["read_only"],
            can_review=options["review"],
        )
