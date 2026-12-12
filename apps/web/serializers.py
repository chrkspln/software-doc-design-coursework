from decimal import Decimal
from rest_framework import serializers
from apps.fleet.models import Vehicle
from apps.drivers.models import Driver, MedicalExam, LICENSE_CATEGORIES
from apps.trips.models import Trip
from apps.maintenance.models import MaintenancePlan, MaintenanceRecord
from apps.compliance.models import InsurancePolicy, TechnicalInspection
from apps.expenses.models import Expense
from apps.reminders.models import Reminder, Notification
from apps.audit.models import AuditEntry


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


class TripSerializer(StrictModelSerializer):
    vehicle_name = serializers.CharField(source='vehicle.__str__', read_only=True)
    driver_name = serializers.CharField(source='driver.full_name', read_only=True)
    distance_km = serializers.ReadOnlyField()

    class Meta(StrictModelSerializer.Meta):
        model = Trip
        read_only_fields = StrictModelSerializer.Meta.read_only_fields + ['status', 'actual_start_at', 'actual_end_at', 'start_odometer_km', 'end_odometer_km', 'cancellation_reason']


class DriverTripSerializer(serializers.ModelSerializer):
    vehicle = serializers.CharField(source='vehicle.__str__')

    class Meta:
        model = Trip
        fields = ['id', 'vehicle', 'route_origin', 'route_destination', 'route_description', 'planned_start_at',
                  'planned_end_at', 'actual_start_at', 'actual_end_at', 'status', 'distance_km']


class MaintenanceSerializer(StrictModelSerializer):
    vehicle_name = serializers.CharField(source='vehicle.__str__', read_only=True)

    class Meta(StrictModelSerializer.Meta):
        model = MaintenancePlan
        read_only_fields = StrictModelSerializer.Meta.read_only_fields + ['status', 'started_at', 'completed_at']


class RecordSerializer(StrictModelSerializer):
    class Meta(StrictModelSerializer.Meta):
        model = MaintenanceRecord


class PolicySerializer(StrictModelSerializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"), required=False, write_only=True)

    class Meta(StrictModelSerializer.Meta):
        model = InsurancePolicy


class InspectionSerializer(StrictModelSerializer):
    class Meta(StrictModelSerializer.Meta):
        model = TechnicalInspection


class ExpenseSerializer(StrictModelSerializer):
    vehicle_name = serializers.CharField(source='vehicle.__str__', read_only=True)

    class Meta(StrictModelSerializer.Meta):
        model = Expense


class ReminderSerializer(serializers.ModelSerializer):
    class Meta:
        model = Reminder
        fields = '__all__'


class AuditEntrySerializer(serializers.ModelSerializer):
    actor_name = serializers.CharField(source='actor.username', read_only=True, default=None)

    class Meta:
        model = AuditEntry
        fields = ['id', 'event_id', 'event_name', 'entity_type', 'entity_id',
                  'actor_name', 'occurred_at', 'details']
        read_only_fields = fields


class NotificationSerializer(serializers.ModelSerializer):
    is_active = serializers.BooleanField(source='reminder.is_active', read_only=True)
    last_checked_at = serializers.DateTimeField(source='reminder.last_checked_at', read_only=True)

    class Meta:
        model = Notification
        fields = ['id', 'message', 'severity_snapshot', 'created_at', 'read_at', 'is_active', 'last_checked_at']


class StartSerializer(serializers.Serializer):
    actual_start_at = serializers.DateTimeField(required=False)


class CompleteSerializer(serializers.Serializer):
    actual_end_at = serializers.DateTimeField(required=False)
    end_odometer_km = serializers.IntegerField(min_value=0)


class CancelSerializer(serializers.Serializer):
    cancellation_reason = serializers.CharField(allow_blank=False)


class MaintenanceCompleteSerializer(serializers.Serializer):
    work_description = serializers.CharField()
    result_condition = serializers.ChoiceField(choices=['SERVICEABLE', 'NEEDS_REPAIR'])
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"), required=False)
