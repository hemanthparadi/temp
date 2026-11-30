from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from core.models import (
    CitizenProfile,
    DepartmentRecord,
    GovernmentDepartment,
    InteroperabilityConsentLog,
    ServiceApplication,
    ServiceOffering,
    StoredDocument,
)


class Command(BaseCommand):
    help = "Remove all GovConnect demo data and demo accounts so the portal starts fresh."

    @transaction.atomic
    def handle(self, *args, **options):
        InteroperabilityConsentLog.objects.all().delete()
        ServiceApplication.objects.all().delete()
        StoredDocument.objects.all().delete()
        DepartmentRecord.objects.all().delete()
        ServiceOffering.objects.all().delete()
        CitizenProfile.objects.all().delete()
        GovernmentDepartment.objects.all().delete()

        User = get_user_model()
        removed_users = User.objects.filter(username__startswith="demo_").delete()[0]

        self.stdout.write(self.style.SUCCESS(
            f"Reset complete. Removed all GovConnect records and {removed_users} demo user-related rows."
        ))
