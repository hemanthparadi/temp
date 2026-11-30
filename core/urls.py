from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("login/", views.PortalLoginView.as_view(), name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("profile/setup/", views.citizen_profile_setup, name="citizen-profile-setup"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("services/", views.catalog, name="catalog"),
    path("services/healthcare-subsidy/apply/", views.apply_service, name="apply-service"),
    path("services/<slug:service_slug>/apply/", views.apply_service, name="apply-offering"),
    path("officer/services/new/", views.create_service, name="create-service"),
    path("architecture/", views.architecture, name="architecture"),
    path("officer/", views.officer_dashboard, name="officer-dashboard"),
    path("officer/applications/<uuid:application_id>/", views.update_application, name="update-application"),
    path("applications/<uuid:application_id>/document/", views.application_document, name="application-document"),
]