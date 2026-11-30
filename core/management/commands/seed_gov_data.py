from datetime import date

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from core.models import CitizenProfile, DepartmentRecord, GovernmentDepartment, InteroperabilityConsentLog, ServiceApplication, ServiceOffering
from core.services import canonical_data_hash, project_payload


class Command(BaseCommand):
    help = "Create synthetic GovConnect demo departments, accounts, records, applications, and consent audit rows."

    @transaction.atomic
    def handle(self, *args, **options):
        User = get_user_model()
        departments_data = [
            ("Identity & Civil Registry", "CIVIL", "civil-registry", "Verified identity, age, and registered residence."),
            ("Tax & Revenue", "TAX", "tax-revenue", "Income and tax compliance records."),
            ("Healthcare", "HEALTH", "healthcare", "Eligibility and healthcare subsidy services."),
            ("Social Welfare", "WELFARE", "social-welfare", "Social protection programs and benefits."),
        ]
        departments = {}
        for name, code, slug, description in departments_data:
            departments[code], _ = GovernmentDepartment.objects.update_or_create(code=code, defaults={"name": name, "api_endpoint_slug": slug, "description": description, "is_active": True})

        demo_people = [
            {"username": "demo_citizen", "first_name": "Asha", "last_name": "Rao", "national_id": "DEMO-CITIZEN-001", "email": "asha@example.test", "phone": "+91-90000-00001", "dob": date(1992, 4, 12), "address": "18 River Road, Bengaluru", "income": 240000},
            {"username": "demo_citizen_two", "first_name": "Imran", "last_name": "Khan", "national_id": "DEMO-CITIZEN-002", "email": "imran@example.test", "phone": "+91-90000-00002", "dob": date(1987, 9, 3), "address": "42 Market Street, Mysuru", "income": 510000},
        ]
        profiles = []
        for person in demo_people:
            user, created = User.objects.get_or_create(username=person["username"], defaults={"first_name": person["first_name"], "last_name": person["last_name"], "email": person["email"]})
            if created:
                user.set_password("GovConnectDemo2026!")
                user.save(update_fields=["password"])
            profile, _ = CitizenProfile.objects.update_or_create(user=user, defaults={"national_id": person["national_id"], "phone": person["phone"], "date_of_birth": person["dob"], "address": person["address"], "kyc_verified": True, "is_officer": False, "officer_department": None})
            profiles.append((person, profile))

        officer, created = User.objects.get_or_create(username="demo_officer", defaults={"first_name": "Mira", "last_name": "Sen", "email": "officer@example.test", "is_staff": True})
        if created:
            officer.set_password("GovConnectDemo2026!")
        officer.is_staff = True
        officer.save()
        CitizenProfile.objects.update_or_create(user=officer, defaults={"national_id": "DEMO-OFFICER-001", "phone": "+91-90000-00003", "date_of_birth": date(1983, 2, 18), "address": "Government Centre, Bengaluru", "kyc_verified": True, "is_officer": True, "officer_department": departments["HEALTH"]})
        offering, _ = ServiceOffering.objects.get_or_create(
            slug="healthcare-subsidy",
            defaults={
                "name": "Healthcare Subsidy",
                "target_department": departments["HEALTH"],
                "description": "Request a subsidy using verified identity, residence, and income records.",
                "required_source_codes": ["CIVIL", "TAX"],
                "created_by": officer,
            },
        )

        for person, profile in profiles:
            rows = {
                "CIVIL": ("identity_residence", {"identity_status": "verified", "date_of_birth": person["dob"].isoformat(), "age": (date.today() - person["dob"]).days // 365, "address": person["address"], "residency_status": "current"}),
                "TAX": ("income_assessment", {"tax_year": 2025, "annual_income_inr": person["income"], "income_band": "low" if person["income"] < 300000 else "standard", "compliance_status": "clear"}),
                "HEALTH": ("health_coverage", {"coverage_status": "active", "scheme": "National Health Support"}),
                "WELFARE": ("benefit_eligibility", {"benefit_status": "eligible", "program": "Household Support"}),
            }
            for code, (record_type, payload) in rows.items():
                DepartmentRecord.objects.update_or_create(citizen=profile, department=departments[code], record_type=record_type, defaults={"json_payload": payload, "verified_by": officer})

        first_profile = profiles[0][1]
        application = ServiceApplication.objects.filter(citizen=first_profile, service_name="Healthcare Subsidy").order_by("submitted_at").first()
        if application is None:
            application = ServiceApplication.objects.create(citizen=first_profile, service_offering=offering, service_name=offering.name, target_department=departments["HEALTH"], status=ServiceApplication.Status.PENDING)
        elif not application.service_offering_id:
            application.service_offering = offering
            application.save(update_fields=["service_offering"])
        second_profile = profiles[1][1]
        for source_code in ("CIVIL", "TAX"):
            record = DepartmentRecord.objects.get(citizen=second_profile, department=departments[source_code])
            shared_payload = project_payload(source_code=source_code, requesting_code="HEALTH", payload=record.json_payload)
            InteroperabilityConsentLog.objects.update_or_create(
                citizen=second_profile,
                source_dept=departments[source_code],
                requesting_dept=departments["HEALTH"],
                purpose="Demo consent: Healthcare Subsidy eligibility review",
                defaults={"consent_granted": True, "data_hash": canonical_data_hash(shared_payload)},
            )
        self.stdout.write(self.style.SUCCESS(f"Seeded {len(departments)} departments, {len(profiles)} citizens, one officer, and demo records. Application {application.application_id} is available in the officer queue."))