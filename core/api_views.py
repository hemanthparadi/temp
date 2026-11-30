from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import GovernmentDepartment, InteroperabilityConsentLog
from .serializers import DepartmentRecordSerializer
from .services import exchange_citizen_data, project_payload


class FederatedRecordView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, dept_code, national_id):
        profile = getattr(request.user, "citizen_profile", None)
        if not profile or profile.national_id != national_id:
            return Response({"detail": "You may only request your own records."}, status=status.HTTP_403_FORBIDDEN)
        purpose = str(request.data.get("purpose", "")).strip()
        requesting_code = str(request.data.get("requesting_department", "")).strip().upper()
        if not purpose or len(purpose) > 255:
            return Response({"detail": "A purpose of 1 to 255 characters is required."}, status=status.HTTP_400_BAD_REQUEST)
        source = get_object_or_404(GovernmentDepartment, code=dept_code.upper(), is_active=True)
        requesting = get_object_or_404(GovernmentDepartment, code=requesting_code, is_active=True)
        if source.pk == requesting.pk:
            return Response({"detail": "Source and requesting departments must differ."}, status=status.HTTP_400_BAD_REQUEST)
        if request.data.get("consent_granted") is not True:
            if request.data.get("consent_granted") is False:
                InteroperabilityConsentLog.objects.create(
                    citizen=profile,
                    source_dept=source,
                    requesting_dept=requesting,
                    purpose=purpose,
                    consent_granted=False,
                )
            return Response({"detail": "Explicit consent is required before data can be shared."}, status=status.HTTP_403_FORBIDDEN)
        record = exchange_citizen_data(citizen=profile, source_department=source, requesting_department=requesting, purpose=purpose)
        if not record:
            return Response({"detail": "No record is available from this department."}, status=status.HTTP_404_NOT_FOUND)
        serialized = DepartmentRecordSerializer(record).data
        serialized["json_payload"] = project_payload(
            source_code=source.code,
            requesting_code=requesting.code,
            payload=record.json_payload,
        )
        return Response(serialized)