from decimal import Decimal
from rest_framework import serializers
from apps.fleet.models import Vehicle
from apps.drivers.models import Driver, MedicalExam, LICENSE_CATEGORIES
from apps.trips.models import Trip
from apps.maintenance.models import MaintenancePlan, MaintenanceRecord
from apps.compliance.models import InsurancePolicy, TechnicalInspection
from apps.expenses.models import Expense
from apps.reminders.models import Reminder, Notification


class StrictModelSerializer(serializers.ModelSerializer):
    def to_internal_value(self, data):
        forbidden = set(data) - {k for k,v in self.fields.items() if not v.read_only}
        if forbidden:
            raise serializers.ValidationError({k: 'Поле не змінюється цією операцією.' for k in forbidden})
        return super().to_internal_value(data)

    class Meta:
        fields = '__all__'
        read_only_fields = ['id', 'created_at', 'updated_at', 'created_by']
        validators = []
