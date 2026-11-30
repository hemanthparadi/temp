from django.contrib import admin

from .models import CitizenProfile, DepartmentRecord, GovernmentDepartment, InteroperabilityConsentLog, ServiceApplication, ServiceOffering


@admin.register(CitizenProfile)
class CitizenProfileAdmin(admin.ModelAdmin):
    list_display = ("national_id", "user", "kyc_verified", "is_officer", "officer_department")
    search_fields = ("national_id", "user__username", "user__email")
    list_filter = ("kyc_verified", "is_officer")


@admin.register(GovernmentDepartment)
class GovernmentDepartmentAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "is_active")
    search_fields = ("name", "code")
    list_filter = ("is_active",)


@admin.register(DepartmentRecord)
class DepartmentRecordAdmin(admin.ModelAdmin):
    list_display = ("citizen", "department", "record_type", "last_synced_at")
    list_filter = ("department", "record_type")
    search_fields = ("citizen__national_id",)


@admin.register(ServiceApplication)
class ServiceApplicationAdmin(admin.ModelAdmin):
    list_display = ("application_id", "service_name", "citizen", "target_department", "status", "submitted_at")
    list_filter = ("status", "target_department")
    search_fields = ("application_id", "citizen__national_id")
    readonly_fields = ("application_id", "submitted_at", "updated_at", "document")


@admin.register(ServiceOffering)
class ServiceOfferingAdmin(admin.ModelAdmin):
    list_display = ("name", "target_department", "is_active", "created_at")
    list_filter = ("target_department", "is_active")
    search_fields = ("name", "description")
    readonly_fields = ("slug", "created_at")


@admin.register(InteroperabilityConsentLog)
class InteroperabilityConsentLogAdmin(admin.ModelAdmin):
    list_display = ("citizen", "source_dept", "requesting_dept", "consent_granted", "timestamp")
    list_filter = ("source_dept", "requesting_dept", "consent_granted")
    search_fields = ("citizen__national_id", "purpose", "data_hash")
    readonly_fields = ("timestamp", "data_hash")

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False