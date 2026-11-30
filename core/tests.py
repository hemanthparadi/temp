from datetime import date

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from rest_framework.test import APIClient

from .models import CitizenProfile, DepartmentRecord, GovernmentDepartment, InteroperabilityConsentLog, ServiceApplication, ServiceOffering, StoredDocument
from .services import canonical_data_hash


class GovConnectFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.civil = GovernmentDepartment.objects.create(name="Civil Registry", code="CIVIL", api_endpoint_slug="civil-registry", description="Identity records")
        cls.tax = GovernmentDepartment.objects.create(name="Tax & Revenue", code="TAX", api_endpoint_slug="tax-revenue", description="Income records")
        cls.health = GovernmentDepartment.objects.create(name="Healthcare", code="HEALTH", api_endpoint_slug="healthcare", description="Subsidies")
        cls.offering = ServiceOffering.objects.create(name="Healthcare Subsidy", slug="healthcare-subsidy", target_department=cls.health, description="Subsidy application", required_source_codes=["CIVIL", "TAX"])
        user = get_user_model().objects.create_user(username="citizen", password="test-password")
        cls.profile = CitizenProfile.objects.create(user=user, national_id="TEST-001", phone="5550100", date_of_birth=date(1990, 1, 1), address="Test address", kyc_verified=True)
        cls.record = DepartmentRecord.objects.create(citizen=cls.profile, department=cls.civil, record_type="identity", json_payload={"age": 34, "address": "Test address", "internal_note": "not for Healthcare"})

    def test_api_requires_authentication_and_explicit_consent(self):
        client = APIClient()
        path = reverse("federated-record", args=["CIVIL", self.profile.national_id])
        self.assertEqual(client.post(path, {"consent_granted": True, "requesting_department": "HEALTH", "purpose": "Eligibility"}, format="json").status_code, 403)
        client.force_authenticate(user=self.profile.user)
        response = client.post(path, {"consent_granted": False, "requesting_department": "HEALTH", "purpose": "Eligibility"}, format="json")
        self.assertEqual(response.status_code, 403)
        denied_log = InteroperabilityConsentLog.objects.get()
        self.assertFalse(denied_log.consent_granted)
        self.assertEqual(denied_log.data_hash, "")

    def test_api_returns_data_and_creates_hash_audit_after_consent(self):
        client = APIClient()
        client.force_authenticate(user=self.profile.user)
        path = reverse("federated-record", args=["CIVIL", self.profile.national_id])
        response = client.post(path, {"consent_granted": True, "requesting_department": "HEALTH", "purpose": "Eligibility"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["json_payload"], {"age": 34, "address": "Test address"})
        log = InteroperabilityConsentLog.objects.get()
        self.assertEqual(log.data_hash, canonical_data_hash(response.data["json_payload"]))

    def test_api_cannot_read_another_citizens_record(self):
        client = APIClient()
        client.force_authenticate(user=self.profile.user)
        response = client.post(reverse("federated-record", args=["CIVIL", "OTHER-ID"]), {"consent_granted": True, "requesting_department": "HEALTH", "purpose": "Eligibility"}, format="json")
        self.assertEqual(response.status_code, 403)

    def test_demo_seed_command_is_idempotent(self):
        call_command("seed_gov_data", verbosity=0)
        seeded_profile = CitizenProfile.objects.get(national_id="DEMO-CITIZEN-001")
        ServiceApplication.objects.create(citizen=seeded_profile, target_department=self.health, service_name="Healthcare Subsidy")
        call_command("seed_gov_data", verbosity=0)
        self.assertEqual(GovernmentDepartment.objects.count(), 4)
        self.assertEqual(seeded_profile.applications.count(), 2)
        self.assertTrue(get_user_model().objects.filter(username="demo_officer").exists())
        self.assertTrue(all(log.data_hash for log in InteroperabilityConsentLog.objects.filter(citizen_id__isnull=False)))

    def test_citizen_pages_and_consent_required_application(self):
        self.client.force_login(self.profile.user)
        for route in ("dashboard", "catalog", "apply-service", "architecture"):
            self.assertEqual(self.client.get(reverse(route)).status_code, 200)
        response = self.client.post(reverse("apply-service"), {"consent": "on"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.profile.applications.count(), 1)
        self.assertEqual(self.profile.applications.first().status, ServiceApplication.Status.PENDING)
        self.assertEqual(InteroperabilityConsentLog.objects.filter(citizen=self.profile).count(), 2)

    def test_database_service_is_listed_and_citizen_can_apply(self):
        offering = ServiceOffering.objects.create(
            name="Housing Support Grant",
            target_department=self.health,
            description="Request housing support using identity records.",
            required_source_codes=["CIVIL"],
        )
        self.client.force_login(self.profile.user)
        catalog_response = self.client.get(reverse("catalog"))
        self.assertContains(catalog_response, offering.name)
        response = self.client.get(reverse("apply-offering", args=[offering.slug]))
        self.assertContains(response, "Review shared records")
        response = self.client.post(reverse("apply-offering", args=[offering.slug]), {"consent": "on", "additional_information": "Accessible unit requested"})
        self.assertRedirects(response, reverse("dashboard"))
        application = ServiceApplication.objects.get(citizen=self.profile, service_offering=offering)
        self.assertEqual(application.details["additional_information"], "Accessible unit requested")
        self.assertEqual(InteroperabilityConsentLog.objects.filter(citizen=self.profile, requesting_dept=self.health).count(), 1)

    def test_citizen_cannot_reapply_for_active_service(self):
        self.client.force_login(self.profile.user)
        ServiceApplication.objects.create(
            citizen=self.profile,
            target_department=self.health,
            service_offering=self.offering,
            service_name=self.offering.name,
            status=ServiceApplication.Status.PENDING,
        )
        catalog_response = self.client.get(reverse("catalog"))
        self.assertContains(catalog_response, "Already requested")
        response = self.client.get(reverse("apply-offering", args=[self.offering.slug]))
        self.assertRedirects(response, reverse("dashboard"))

    @override_settings(DEBUG=True)
    def test_officer_can_create_catalog_service_for_assigned_department(self):
        call_command("seed_gov_data", verbosity=0)
        self.client.post(reverse("login"), {"demo_role": "officer"})
        response = self.client.post(reverse("create-service"), {
            "name": "Transit Fare Assistance",
            "description": "Request a reduced fare using verified identity and income.",
            "required_source_codes": ["CIVIL", "TAX"],
        })
        self.assertRedirects(response, reverse("officer-dashboard"))
        offering = ServiceOffering.objects.get(slug="transit-fare-assistance")
        self.assertEqual(offering.target_department.code, "HEALTH")
        self.assertEqual(offering.created_by.username, "demo_officer")

    def test_user_without_citizen_profile_is_sent_to_profile_setup(self):
        user = get_user_model().objects.create_user(username="new-citizen", password="test-password")
        self.client.force_login(user)
        self.assertRedirects(self.client.get(reverse("dashboard")), reverse("citizen-profile-setup"))
        self.assertRedirects(self.client.get(reverse("catalog")), reverse("citizen-profile-setup"))

    def test_application_document_is_uploaded_and_visible_to_owner(self):
        document = SimpleUploadedFile("support.pdf", b"%PDF-1.4 test document", content_type="application/pdf")
        application = ServiceApplication.objects.create(
            citizen=self.profile,
            target_department=self.health,
            service_offering=self.offering,
            service_name=self.offering.name,
            document=document,
        )
        self.assertTrue(StoredDocument.objects.filter(name=application.document.name).exists())
        self.client.force_login(self.profile.user)
        response = self.client.get(reverse("application-document", args=[application.application_id]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(response["Content-Disposition"].startswith("inline;"))
        self.assertEqual(b"".join(response.streaming_content), b"%PDF-1.4 test document")

    def test_application_document_rejects_invalid_extension(self):
        from .forms import ServiceApplicationForm

        form = ServiceApplicationForm(
            data={"consent": "on", "additional_information": "test"},
            files={"document": SimpleUploadedFile("script.exe", b"not-an-image", content_type="application/octet-stream")},
        )
        self.assertFalse(form.is_valid())
        self.assertIn("document", form.errors)

    def test_application_document_is_denied_to_unassigned_user(self):
        document = SimpleUploadedFile("support.jpg", b"fake-image", content_type="image/jpeg")
        application = ServiceApplication.objects.create(
            citizen=self.profile,
            target_department=self.health,
            service_offering=self.offering,
            service_name=self.offering.name,
            document=document,
        )
        other_user = get_user_model().objects.create_user(username="other-citizen", password="test-password")
        CitizenProfile.objects.create(user=other_user, national_id="TEST-002", phone="5550101", date_of_birth=date(1991, 1, 1), address="Other address")
        self.client.force_login(other_user)
        response = self.client.get(reverse("application-document", args=[application.application_id]))
        self.assertEqual(response.status_code, 403)

    def test_citizen_cannot_open_officer_queue(self):
        self.client.force_login(self.profile.user)
        self.assertEqual(self.client.get(reverse("officer-dashboard")).status_code, 403)
        self.assertEqual(self.client.get(reverse("create-service")).status_code, 403)

    @override_settings(DEBUG=True)
    def test_demo_login_shortcuts_are_visible_when_demo_accounts_exist(self):
        call_command("seed_gov_data", verbosity=0)
        response = self.client.get(reverse("login"))
        self.assertContains(response, "Citizen demo")
        self.assertContains(response, "Officer demo")

    @override_settings(DEBUG=True)
    def test_seeded_citizen_cannot_duplicate_existing_application(self):
        call_command("seed_gov_data", verbosity=0)
        response = self.client.post(reverse("login"), {"demo_role": "citizen"})
        self.assertRedirects(response, reverse("dashboard"))
        seeded_profile = CitizenProfile.objects.get(national_id="DEMO-CITIZEN-001")
        original_count = seeded_profile.applications.filter(service_name="Healthcare Subsidy").count()
        response = self.client.post(reverse("apply-service"), {"consent": "on"})
        self.assertRedirects(response, reverse("dashboard"))
        authenticated_user_id = self.client.session.get("_auth_user_id")
        self.assertIsNotNone(authenticated_user_id)
        self.assertEqual(seeded_profile.applications.filter(service_name="Healthcare Subsidy").count(), original_count)
        self.assertEqual(seeded_profile.applications.first().status, ServiceApplication.Status.PENDING)

    @override_settings(DEBUG=True)
    def test_assigned_officer_can_open_application_document(self):
        call_command("seed_gov_data", verbosity=0)
        application = self.profile.applications.create(
            target_department=self.health,
            service_offering=self.offering,
            service_name="Healthcare Subsidy",
            document=SimpleUploadedFile("support.png", b"fake-image", content_type="image/png"),
        )
        officer_profile = CitizenProfile.objects.get(national_id="DEMO-OFFICER-001")
        self.client.force_login(officer_profile.user)
        response = self.client.get(reverse("application-document", args=[application.application_id]))
        self.assertEqual(response.status_code, 200)

    @override_settings(DEBUG=True)
    def test_assigned_officer_can_decide_department_application(self):
        call_command("seed_gov_data", verbosity=0)
        application = self.profile.applications.create(target_department=self.health, service_name="Healthcare Subsidy", details={"additional_information": "Urgent review requested"})
        response = self.client.post(reverse("login"), {"demo_role": "officer"})
        self.assertRedirects(response, reverse("officer-dashboard"))
        self.assertContains(self.client.get(reverse("officer-dashboard")), "Urgent review requested")
        response = self.client.post(reverse("update-application", args=[application.application_id]), {"status": "approved"})
        self.assertRedirects(response, reverse("officer-dashboard"))
        application.refresh_from_db()
        self.assertEqual(application.status, "approved")

    def test_application_always_starts_pending_even_with_verified_records(self):
        call_command("seed_gov_data", verbosity=0)
        second_profile = CitizenProfile.objects.get(national_id="DEMO-CITIZEN-002")
        self.client.force_login(second_profile.user)
        response = self.client.post(reverse("apply-service"), {"consent": "on"})
        self.assertRedirects(response, reverse("dashboard"))
        application = second_profile.applications.get(service_name="Healthcare Subsidy")
        self.assertEqual(application.status, ServiceApplication.Status.PENDING)