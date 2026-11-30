import hashlib
import json

from django.db import transaction

from .models import DepartmentRecord, GovernmentDepartment, InteroperabilityConsentLog, ServiceApplication, ServiceOffering

DEPARTMENT_FIELDS = {
    "CIVIL": {"identity_status", "date_of_birth", "age", "address", "residency_status"},
    "TAX": {"tax_year", "annual_income_inr", "income_band", "compliance_status"},
    "HEALTH": {"coverage_status", "scheme"},
    "WELFARE": {"benefit_status", "program"},
}


def canonical_data_hash(payload):
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def project_payload(*, source_code, requesting_code, payload):
    allowed_fields = DEPARTMENT_FIELDS.get(source_code, set())
    return {key: value for key, value in payload.items() if key in allowed_fields}


def exchange_citizen_data(*, citizen, source_department, requesting_department, purpose):
    record = DepartmentRecord.objects.filter(citizen=citizen, department=source_department).first()
    payload = project_payload(
        source_code=source_department.code,
        requesting_code=requesting_department.code,
        payload=record.json_payload if record else {},
    )
    InteroperabilityConsentLog.objects.create(
        citizen=citizen,
        source_dept=source_department,
        requesting_dept=requesting_department,
        purpose=purpose,
        consent_granted=True,
        data_hash=canonical_data_hash(payload) if record else "",
    )
    return record


@transaction.atomic
def submit_service_application(*, citizen, offering, consent_granted, details=None, document=None):
    source_departments = list(GovernmentDepartment.objects.filter(
        code__in=offering.required_source_codes,
        is_active=True,
    ).exclude(pk=offering.target_department_id))
    records = {
        record.department.code: record
        for record in DepartmentRecord.objects.filter(citizen=citizen, department__in=source_departments)
    }
    verified = len(records) == len(offering.required_source_codes) and all(
        record.verified_by_id for record in records.values()
    )
    application = ServiceApplication.objects.create(
        citizen=citizen,
        target_department=offering.target_department,
        service_offering=offering,
        service_name=offering.name,
        details=details or {},
        document=document,
        status=ServiceApplication.Status.AUTO_VERIFIED if verified else ServiceApplication.Status.PENDING,
    )
    for source in source_departments:
        record = records.get(source.code)
        payload = project_payload(
            source_code=source.code,
            requesting_code=offering.target_department.code,
            payload=record.json_payload if record else {},
        )
        InteroperabilityConsentLog.objects.create(
            citizen=citizen,
            source_dept=source,
            requesting_dept=offering.target_department,
            purpose=f"{offering.name} application {application.application_id}",
            consent_granted=consent_granted,
            data_hash=canonical_data_hash(payload) if consent_granted and record else "",
        )
    return application