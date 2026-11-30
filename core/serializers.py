from rest_framework import serializers

from .models import DepartmentRecord


class DepartmentRecordSerializer(serializers.ModelSerializer):
    department_code = serializers.CharField(source="department.code", read_only=True)
    department_name = serializers.CharField(source="department.name", read_only=True)
    last_synced_at = serializers.DateTimeField(read_only=True)

    class Meta:
        model = DepartmentRecord
        fields = ["department_code", "department_name", "record_type", "json_payload", "last_synced_at"]