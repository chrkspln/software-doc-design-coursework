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


class VehicleSerializer(StrictModelSerializer):
    display_name = serializers.CharField(source='__str__', read_only=True)

    class Meta(StrictModelSerializer.Meta):
        model = Vehicle
        read_only_fields = StrictModelSerializer.Meta.read_only_fields + ['archived_at']

    def get_fields(self):
        fields = super().get_fields()
        if self.instance is not None:
            for name in ['odometer_km', 'activated_at']:
                fields[name].read_only = True
        return fields

    def validate_technical_condition(self, value):
        if value == 'IN_MAINTENANCE':
            raise serializers.ValidationError('Почніть ТО через відповідну операцію.')
        return value


class DriverSerializer(StrictModelSerializer):
    class Meta(StrictModelSerializer.Meta):
        model = Driver
        read_only_fields = StrictModelSerializer.Meta.read_only_fields + ['user']

    def validate_license_categories(self, value):
        if not isinstance(value, list) or any(v not in LICENSE_CATEGORIES for v in value):
            raise serializers.ValidationError('Вкажіть список категорій, наприклад ["B", "C"].')
        return value

    def validate_license_number(self, value):
        return value or None


class MedicalExamSerializer(StrictModelSerializer):
    class Meta(StrictModelSerializer.Meta):
        model = MedicalExam
