import json
import mimetypes

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.http import FileResponse, Http404, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import CitizenProfileForm, PortalAuthenticationForm, ServiceApplicationForm, ServiceOfferingForm
from .models import CitizenProfile, DepartmentRecord, GovernmentDepartment, ServiceApplication, ServiceOffering
from .services import submit_service_application


def home(request):
    context = {
        "department_count": GovernmentDepartment.objects.filter(is_active=True).count(),
        "application_count": ServiceApplication.objects.count(),
        "time_saved_minutes": 18,
        "departments": GovernmentDepartment.objects.filter(is_active=True),
    }
    return render(request, "core/home.html", context)


class PortalLoginView(LoginView):
    template_name = "core/login.html"
    authentication_form = PortalAuthenticationForm

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from django.contrib.auth import get_user_model

        context["debug"] = settings.DEBUG and get_user_model().objects.filter(username__startswith="demo_").exists()
        return context

    def post(self, request, *args, **kwargs):
        from django.contrib.auth import get_user_model

        has_demo_accounts = get_user_model().objects.filter(username__startswith="demo_").exists()
        if settings.DEBUG and has_demo_accounts and request.POST.get("demo_role") in {"citizen", "officer"}:
            username = "demo_citizen" if request.POST["demo_role"] == "citizen" else "demo_officer"
            user = authenticate(request, username=username, password="GovConnectDemo2026!")
            if user:
                login(request, user)
                return redirect("officer-dashboard" if user.citizen_profile.is_officer else "dashboard")
        return super().post(request, *args, **kwargs)


@login_required
def citizen_profile_setup(request):
    existing = getattr(request.user, "citizen_profile", None)
    if existing:
        return redirect("dashboard")
    form = CitizenProfileForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        profile = form.save(commit=False)
        profile.user = request.user
        profile.save()
        messages.success(request, "Citizen profile created. Your unified service desk is ready.")
        return redirect("dashboard")
    return render(request, "core/profile_setup.html", {"form": form})


@login_required
def dashboard(request):
    profile = getattr(request.user, "citizen_profile", None)
    if request.user.is_staff and profile and profile.is_officer:
        return redirect("officer-dashboard")
    if not profile:
        return redirect("citizen-profile-setup")
    records = profile.department_records.select_related("department", "verified_by")
    applications = profile.applications.select_related("target_department")[:6]
    audit_logs = profile.consent_logs.select_related("source_dept", "requesting_dept")[:8]
    return render(request, "core/dashboard.html", {"profile": profile, "records": records, "applications": applications, "audit_logs": audit_logs})


@login_required
def catalog(request):
    profile = getattr(request.user, "citizen_profile", None)
    if request.user.is_staff and profile and profile.is_officer:
        return redirect("officer-dashboard")
    if not profile:
        return redirect("citizen-profile-setup")
    services = list(ServiceOffering.objects.filter(is_active=True).select_related("target_department"))
    for service in services:
        service.source_departments = GovernmentDepartment.objects.filter(
            code__in=service.required_source_codes,
            is_active=True,
        )
        service.existing_application = (
            profile.applications
            .filter(target_department=service.target_department, service_name=service.name)
            .exclude(status=ServiceApplication.Status.REJECTED)
            .order_by("-submitted_at")
            .first()
        )
    return render(request, "core/catalog.html", {"services": services})


@login_required
def apply_service(request, service_slug="healthcare-subsidy"):
    profile = getattr(request.user, "citizen_profile", None)
    if not profile:
        return redirect("citizen-profile-setup")
    offering = get_object_or_404(ServiceOffering.objects.select_related("target_department"), slug=service_slug, is_active=True)
    existing_application = (
        profile.applications
        .filter(target_department=offering.target_department, service_name=offering.name)
        .exclude(status=ServiceApplication.Status.REJECTED)
        .order_by("-submitted_at")
        .first()
    )
    if existing_application:
        messages.info(request, f"You already have a {existing_application.get_status_display().lower()} application for {offering.name}.")
        return redirect("dashboard")
    sources = list(GovernmentDepartment.objects.filter(code__in=offering.required_source_codes, is_active=True).exclude(pk=offering.target_department_id))
    form = ServiceApplicationForm(request.POST or None, request.FILES or None)
    records = {
        record.department.code: record
        for record in profile.department_records.filter(department__in=sources).select_related("department", "verified_by")
    }
    if request.method == "POST" and form.is_valid():
        application = submit_service_application(
            citizen=profile,
            offering=offering,
            consent_granted=True,
            details={"additional_information": form.cleaned_data["additional_information"]},
            document=form.cleaned_data["document"],
        )
        messages.success(request, f"Application received. Reference: {application.application_id}")
        return redirect("dashboard")
    source_rows = [{"department": source, "record": records.get(source.code)} for source in sources]
    return render(request, "core/apply_dynamic.html", {
        "form": form,
        "profile": profile,
        "offering": offering,
        "source_rows": source_rows,
        "source_codes": [source.code for source in sources],
    })


@login_required
def create_service(request):
    profile = getattr(request.user, "citizen_profile", None)
    if not request.user.is_staff or not profile or not profile.is_officer or not profile.officer_department_id:
        return HttpResponseForbidden("Department officer access is required.")
    form = ServiceOfferingForm(request.POST or None, target_department=profile.officer_department)
    if request.method == "POST" and form.is_valid():
        offering = form.save(commit=False)
        offering.created_by = request.user
        offering.save()
        messages.success(request, f"{offering.name} is now available in the citizen service catalog.")
        return redirect("officer-dashboard")
    return render(request, "core/service_form.html", {"form": form, "department": profile.officer_department})


@login_required
def architecture(request):
    departments = list(GovernmentDepartment.objects.filter(is_active=True))
    latest = DepartmentRecord.objects.select_related("department").filter(citizen__user=request.user).order_by("-last_synced_at").first()
    payload = json.dumps(latest.json_payload, indent=2, default=str) if latest else "{}"
    latency = {dept.code: 34 + index * 13 for index, dept in enumerate(departments)}
    return render(request, "core/architecture.html", {"departments": departments, "payload": payload, "latency_ms": latency})


@login_required
def officer_dashboard(request):
    profile = getattr(request.user, "citizen_profile", None)
    if not request.user.is_staff or not profile or not profile.is_officer:
        return HttpResponseForbidden("Department officer access is required.")
    applications = ServiceApplication.objects.select_related("citizen__user", "target_department")
    if not request.user.is_superuser:
        applications = applications.filter(target_department=profile.officer_department)
    status_filter = request.GET.get("status", "")
    if status_filter in ServiceApplication.Status.values:
        applications = applications.filter(status=status_filter)
    query = request.GET.get("q", "").strip()
    if query:
        applications = applications.filter(citizen__national_id__icontains=query)
    return render(request, "core/officer_dynamic.html", {"applications": applications, "status_filter": status_filter, "query": query, "statuses": ServiceApplication.Status.choices})


@login_required
def application_document(request, application_id):
    application = get_object_or_404(ServiceApplication.objects.select_related("citizen", "target_department"), application_id=application_id)
    profile = getattr(request.user, "citizen_profile", None)
    is_owner = profile and application.citizen_id == profile.pk
    is_assigned_officer = bool(
        profile
        and profile.is_officer
        and (
            request.user.is_superuser
            or application.target_department_id == profile.officer_department_id
        )
    )
    if not (is_owner or is_assigned_officer):
        return HttpResponseForbidden("You cannot access this supporting document.")
    if not application.document:
        raise Http404("No supporting document is attached.")
    try:
        document = application.document.open("rb")
    except (FileNotFoundError, OSError):
        raise Http404("Supporting document is unavailable.")
    filename = application.document.name.rsplit("/", 1)[-1]
    content_type, _ = mimetypes.guess_type(filename)
    return FileResponse(
        document,
        as_attachment=False,
        filename=filename,
        content_type=content_type or "application/octet-stream",
    )


@login_required
@require_POST
def update_application(request, application_id):
    profile = getattr(request.user, "citizen_profile", None)
    if not request.user.is_staff or not profile or not profile.is_officer:
        return HttpResponseForbidden("Department officer access is required.")
    application = get_object_or_404(ServiceApplication.objects.select_related("target_department"), application_id=application_id)
    if not request.user.is_superuser and application.target_department_id != profile.officer_department_id:
        return HttpResponseForbidden("This application belongs to another department.")
    new_status = request.POST.get("status")
    if new_status not in {ServiceApplication.Status.APPROVED, ServiceApplication.Status.REJECTED}:
        messages.error(request, "Choose a valid decision.")
    else:
        application.status = new_status
        application.save(update_fields=["status", "updated_at"])
        messages.success(request, f"Application marked {application.get_status_display().lower()}.")
    return redirect("officer-dashboard")


@require_POST
def logout_view(request):
    logout(request)
    return redirect("home")