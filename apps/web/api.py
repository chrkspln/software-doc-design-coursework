from django.contrib.auth.models import User
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, viewsets, serializers
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.accounts.permissions import IsFleetManager, IsFleetMember, active_driver, is_manager
from apps.fleet.models import Vehicle
from apps.fleet.services import VehicleService
from apps.drivers.models import Driver, MedicalExam
from apps.drivers.services import DriverService, DriverAccountService
from apps.trips.models import Trip
from apps.trips.services import TripService, preflight
from apps.maintenance.models import MaintenancePlan, MaintenanceRecord
from apps.maintenance.services import MaintenanceService
from apps.compliance.models import InsurancePolicy, TechnicalInspection
from apps.compliance.services import ComplianceService
from apps.expenses.models import Expense
from apps.expenses.services import ExpenseService
from apps.reminders.models import Reminder, Notification
from apps.reports.reports import UtilizationReport, ExpenseReport, UsageReport
from apps.audit.models import AuditEntry
from .serializers import *


def validated(serializer_class, request):
    obj = serializer_class(data=request.data)
    obj.is_valid(raise_exception=True)
    return obj.validated_data


class ListViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsFleetManager]
    filter_fields = []
    search_fields = []

    def filter_queryset(self, queryset):
        for key in self.filter_fields:
            value = self.request.query_params.get(key)
            if value not in (None, ''):
                if key.endswith('_id'):
                    try: value = int(value)
                    except ValueError: raise serializers.ValidationError({key: 'Потрібен числовий ID.'})
                queryset = queryset.filter(**{key: value})
        query = self.request.query_params.get('search', '').strip()
        if query and self.search_fields:
            clauses = Q()
            for name in self.search_fields:
                clauses |= Q(**{name+'__icontains': query})
            queryset = queryset.filter(clauses)
        return queryset


class VehicleViewSet(ListViewSet):
    queryset = Vehicle.objects.all()
    serializer_class = VehicleSerializer
    search_fields = ['vin', 'registration_number', 'make', 'model']

    def create(self, request):
        obj = VehicleService.create(validated(self.serializer_class, request))
        return Response(self.serializer_class(obj).data, status=201)

    def partial_update(self, request, pk=None):
        self.get_object()
        serializer = self.serializer_class(self.get_object(), data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        return Response(self.serializer_class(VehicleService.update(pk, serializer.validated_data)).data)

    @action(detail=True, methods=['post'])
    def archive(self, request, pk=None):
        self.get_object()
        return Response(self.serializer_class(VehicleService.archive(pk)).data)


class DriverViewSet(ListViewSet):
    queryset = Driver.objects.all()
    serializer_class = DriverSerializer
    search_fields = ['full_name', 'license_number', 'phone']

    def create(self, request):
        obj = DriverService.create(validated(self.serializer_class, request))
        return Response(self.serializer_class(obj).data, status=201)

    def partial_update(self, request, pk=None):
        serializer = self.serializer_class(self.get_object(), data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        return Response(self.serializer_class(DriverService.update(pk, serializer.validated_data)).data)

    @action(detail=True, methods=['post'], url_path='link-account')
    def link_account(self, request, pk=None):
        self.get_object()
        if not request.user.is_superuser:
            raise PermissionDenied('Прив’язка облікового запису доступна адміністратору.')
        user_id = serializers.IntegerField(min_value=1).run_validation(request.data.get('user_id'))
        get_object_or_404(User, pk=user_id)
        return Response(self.serializer_class(DriverAccountService.link_account(pk, user_id)).data)


class MedicalExamViewSet(ListViewSet):
    queryset = MedicalExam.objects.all()
    serializer_class = MedicalExamSerializer
    filter_fields = ['driver_id']

    def create(self, request):
        return Response(self.serializer_class(DriverService.add_medical_exam(validated(self.serializer_class, request))).data, status=201)


class TripViewSet(ListViewSet):
    queryset = Trip.objects.select_related('vehicle', 'driver')
    serializer_class = TripSerializer
    filter_fields = ['vehicle_id', 'driver_id', 'status']
    search_fields = ['route_origin', 'route_destination', 'vehicle__registration_number', 'driver__full_name']

    def result(self, obj, status=200):
        data = self.serializer_class(obj).data
        checks = preflight(obj)
        data['warnings'] = checks['warnings'] + (checks['blockers'] if obj.status == 'PLANNED' else [])
        if obj.status == 'COMPLETED' and Trip.objects.filter(status='PLANNED', planned_start_at__lt=obj.actual_end_at,
                planned_end_at__gt=obj.actual_start_at).filter(Q(vehicle=obj.vehicle) | Q(driver=obj.driver)).exists():
            data['warnings'].append('Фактичний рейс зачепив інші плани. Перевірте та перенесіть відповідні призначення.')
        return Response(data, status=status)

    def create(self, request):
        return self.result(TripService.plan(validated(self.serializer_class, request), request.user), 201)

    def partial_update(self, request, pk=None):
        serializer = self.serializer_class(self.get_object(), data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        return self.result(TripService.replan(pk, serializer.validated_data, actor=request.user))

    @action(detail=True, methods=['get'])
    def preflight(self, request, pk=None):
        return Response(preflight(self.get_object()))

    @action(detail=True, methods=['post'])
    def start(self, request, pk=None):
        self.get_object()
        data = validated(StartSerializer, request)
        return self.result(TripService.start(pk, data.get('actual_start_at'), actor=request.user))

    @action(detail=True, methods=['post'])
    def complete(self, request, pk=None):
        self.get_object()
        data = validated(CompleteSerializer, request)
        return self.result(TripService.complete(pk, data['end_odometer_km'], data.get('actual_end_at'), actor=request.user))

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        self.get_object()
        return self.result(TripService.cancel(pk, validated(CancelSerializer, request)['cancellation_reason'], actor=request.user))


class MaintenanceViewSet(ListViewSet):
    queryset = MaintenancePlan.objects.select_related('vehicle')
    serializer_class = MaintenanceSerializer
    filter_fields = ['vehicle_id', 'status']

    def create(self, request):
        return Response(self.serializer_class(MaintenanceService.plan(validated(self.serializer_class, request), actor=request.user)).data, status=201)

    def partial_update(self, request, pk=None):
        obj = self.get_object()
        data = self.serializer_class(obj, data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        if 'vehicle' in data.validated_data:
            raise serializers.ValidationError('Автомобіль плану ТО не змінюється; створіть новий план.')
        return Response(self.serializer_class(MaintenanceService.update(pk, data.validated_data, actor=request.user)).data)

    @action(detail=True, methods=['post'])
    def start(self, request, pk=None):
        self.get_object()
        return Response(self.serializer_class(MaintenanceService.start(pk, actor=request.user)).data)

    @action(detail=True, methods=['post'])
    def complete(self, request, pk=None):
        self.get_object()
        return Response(self.serializer_class(MaintenanceService.complete(pk, validated(MaintenanceCompleteSerializer, request), request.user)).data)

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        self.get_object()
        return Response(self.serializer_class(MaintenanceService.cancel(pk, actor=request.user)).data)


class MaintenanceRecordViewSet(ListViewSet):
    queryset = MaintenanceRecord.objects.all()
    serializer_class = RecordSerializer
    filter_fields = ['plan_id']


class PolicyViewSet(ListViewSet):
    queryset = InsurancePolicy.objects.all()
    serializer_class = PolicySerializer
    filter_fields = ['vehicle_id']

    def create(self, request):
        data = validated(self.serializer_class, request)
        amount = data.pop('amount', None)
        return Response(self.serializer_class(ComplianceService.add_policy(data, request.user, amount)).data, status=201)


class InspectionViewSet(ListViewSet):
    queryset = TechnicalInspection.objects.all()
    serializer_class = InspectionSerializer
    filter_fields = ['vehicle_id']

    def create(self, request):
        return Response(self.serializer_class(ComplianceService.add_inspection(validated(self.serializer_class, request))).data, status=201)


class ExpenseViewSet(ListViewSet):
    queryset = Expense.objects.select_related('vehicle')
    serializer_class = ExpenseSerializer
    filter_fields = ['vehicle_id', 'category']

    def create(self, request):
        return Response(self.serializer_class(ExpenseService.record(validated(self.serializer_class, request), request.user)).data, status=201)


class ReminderViewSet(ListViewSet):
    queryset = Reminder.objects.filter(is_active=True)
    serializer_class = ReminderSerializer


class AuditEntryViewSet(ListViewSet):
    queryset = AuditEntry.objects.select_related('actor')
    serializer_class = AuditEntrySerializer
    filter_fields = ['entity_type', 'entity_id', 'event_name']


class NotificationViewSet(ListViewSet):
    permission_classes = [IsFleetMember]
    serializer_class = NotificationSerializer

    def get_queryset(self):
        return Notification.objects.filter(recipient=self.request.user).select_related('reminder')

    @action(detail=True, methods=['post'])
    def read(self, request, pk=None):
        obj = self.get_object()
        if obj.read_at is None:
            obj.read_at = timezone.now()
            obj.save(update_fields=['read_at'])
        return Response(self.serializer_class(obj).data)


class MyTripViewSet(ListViewSet):
    permission_classes = [IsFleetMember]
    serializer_class = DriverTripSerializer
    filter_fields = ['status']

    def get_queryset(self):
        driver = active_driver(self.request.user)
        return Trip.objects.filter(driver=driver).select_related('vehicle') if driver else Trip.objects.none()


class MeView(APIView):
    permission_classes = [IsFleetMember]

    def get(self, request):
        driver = active_driver(request.user)
        profile = None
        if driver:
            profile = {'id': driver.pk, 'full_name': driver.full_name, 'phone': driver.phone,
                'license_number': driver.license_number, 'license_categories': driver.license_categories,
                'license_issued_on': driver.license_issued_on, 'license_valid_until': driver.license_valid_until,
                'experience_started_on': driver.experience_started_on,
                'medical_exams': MedicalExamSerializer(driver.medical_exams.all(), many=True).data}
        return Response({'username': request.user.username, 'role': 'MANAGER' if is_manager(request.user) else 'DRIVER',
            'is_admin': request.user.is_superuser, 'driver': profile})


class DashboardView(APIView):
    permission_classes = [IsFleetManager]

    def get(self, request):
        today = timezone.localdate()
        return Response({'vehicles': Vehicle.objects.filter(archived_at__isnull=True).count(),
            'drivers': Driver.objects.filter(is_active=True).count(), 'active_trips': Trip.objects.filter(status='IN_PROGRESS').count(),
            'planned_trips': Trip.objects.filter(status='PLANNED').count(),
            'monthly_expenses': Expense.objects.filter(incurred_on__range=(today.replace(day=1),today)).aggregate(total=Sum('amount'))['total'] or '0.00',
            'active_reminders': Reminder.objects.filter(is_active=True).count(),
            'unread': Notification.objects.filter(recipient=request.user, read_at__isnull=True).count(),
            'latest_trips': TripSerializer(Trip.objects.select_related('vehicle','driver')[:5],many=True).data})


class ReportView(APIView):
    permission_classes = [IsFleetManager]

    def get(self, request, report_type):
        report = {'utilization': UtilizationReport, 'expenses': ExpenseReport, 'usage': UsageReport}.get(report_type)
        if report is None:
            from django.http import Http404
            raise Http404
        return Response(report().generate(request.query_params))
