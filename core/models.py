import uuid

from django.conf import settings
from django.db import models
from django.utils.text import slugify
from django.utils import timezone

from .storage import DatabaseStorage


class GovernmentDepartment(models.Model):
    name = models.CharField(max_length=120)
    code = models.CharField(max_length=16, unique=True, db_index=True)
    api_endpoint_slug = models.SlugField(max_length=48, unique=True)
    description = models.TextField()
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.code})"


class CitizenProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="citizen_profile")
    national_id = models.CharField(max_length=32, unique=True, db_index=True)
    phone = models.CharField(max_length=24)
    date_of_birth = models.DateField()
    address = models.CharField(max_length=255)
    kyc_verified = models.BooleanField(default=False)
    is_officer = models.BooleanField(default=False)
    officer_department = models.ForeignKey(GovernmentDepartment, null=True, blank=True, on_delete=models.SET_NULL, related_name="officers")

    class Meta:
        indexes = [models.Index(fields=["is_officer", "kyc_verified"])]

    def __str__(self):
        return f"{self.user.get_full_name() or self.user.username} ({self.national_id})"


class DepartmentRecord(models.Model):
    citizen = models.ForeignKey(CitizenProfile, on_delete=models.CASCADE, related_name="department_records")
    department = models.ForeignKey(GovernmentDepartment, on_delete=models.PROTECT, related_name="records")
    record_type = models.CharField(max_length=64)
    json_payload = models.JSONField(default=dict)
    last_synced_at = models.DateTimeField(default=timezone.now, db_index=True)
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="verified_department_records")

    class Meta:
        ordering = ["department__name", "record_type"]
        constraints = [models.UniqueConstraint(fields=["citizen", "department", "record_type"], name="unique_citizen_dept_record_type")]
        indexes = [models.Index(fields=["department", "citizen"])]

    def __str__(self):
        return f"{self.record_type} for {self.citizen} at {self.department.code}"


class ServiceOffering(models.Model):
    name = models.CharField(max_length=160)
    slug = models.SlugField(max_length=180, unique=True)
    target_department = models.ForeignKey(GovernmentDepartment, on_delete=models.PROTECT, related_name="service_offerings")
    description = models.TextField()
    required_source_codes = models.JSONField(default=list)
    is_active = models.BooleanField(default=True, db_index=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="created_service_offerings")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.name)[:170] or "government-service"
            slug = base_slug
            suffix = 2
            while ServiceOffering.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base_slug[:170]}-{suffix}"
                suffix += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.target_department.code})"


class ServiceApplication(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending review"
        AUTO_VERIFIED = "auto_verified", "Auto-verified"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    application_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    citizen = models.ForeignKey(CitizenProfile, on_delete=models.PROTECT, related_name="applications")
    target_department = models.ForeignKey(GovernmentDepartment, on_delete=models.PROTECT, related_name="applications")
    service_offering = models.ForeignKey(ServiceOffering, null=True, blank=True, on_delete=models.PROTECT, related_name="applications")
    service_name = models.CharField(max_length=160)
    details = models.JSONField(default=dict, blank=True)
    document = models.FileField(upload_to="applications/%Y/%m/%d/", storage=DatabaseStorage(), blank=True, null=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    submitted_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-submitted_at"]
        indexes = [models.Index(fields=["target_department", "status", "submitted_at"])]
        constraints = [
            models.UniqueConstraint(
                fields=["citizen", "service_offering"],
                condition=~models.Q(status="rejected"),
                name="unique_active_application_per_service",
            ),
        ]

    def __str__(self):
        return f"{self.service_name} ({self.application_id})"


class InteroperabilityConsentLog(models.Model):
    citizen = models.ForeignKey(CitizenProfile, on_delete=models.PROTECT, related_name="consent_logs")
    source_dept = models.ForeignKey(GovernmentDepartment, on_delete=models.PROTECT, related_name="data_shares_out")
    requesting_dept = models.ForeignKey(GovernmentDepartment, on_delete=models.PROTECT, related_name="data_shares_in")
    purpose = models.CharField(max_length=255)
    consent_granted = models.BooleanField()
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)
    data_hash = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["-timestamp"]
        indexes = [models.Index(fields=["citizen", "timestamp"])]
        constraints = [models.CheckConstraint(condition=~models.Q(source_dept=models.F("requesting_dept")), name="consent_departments_must_differ")]

    def __str__(self):
        decision = "granted" if self.consent_granted else "denied"
        return f"{self.citizen.national_id}: {self.source_dept.code} -> {self.requesting_dept.code} ({decision})"


class StoredDocument(models.Model):
    """Binary storage table for uploaded application documents."""

    name = models.CharField(max_length=255, unique=True, db_index=True)
    content = models.BinaryField()
    content_type = models.CharField(max_length=120, default="application/octet-stream")
    size = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name