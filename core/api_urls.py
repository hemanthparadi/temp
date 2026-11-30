from django.urls import path

from .api_views import FederatedRecordView

urlpatterns = [
    path("federated/<str:dept_code>/<str:national_id>/", FederatedRecordView.as_view(), name="federated-record"),
]