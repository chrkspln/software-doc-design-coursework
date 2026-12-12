from django.contrib import admin
from django.contrib.auth import views as auth
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from apps.web import api, views

router = DefaultRouter()
for prefix, view, name in [
    ('vehicles',api.VehicleViewSet,'vehicle'), ('drivers',api.DriverViewSet,'driver'),
    ('medical-exams',api.MedicalExamViewSet,'medical'), ('trips',api.TripViewSet,'trip'),
    ('maintenance-plans',api.MaintenanceViewSet,'maintenance'), ('maintenance-records',api.MaintenanceRecordViewSet,'record'),
    ('insurance-policies',api.PolicyViewSet,'policy'), ('technical-inspections',api.InspectionViewSet,'inspection'),
    ('expenses',api.ExpenseViewSet,'expense'), ('reminders',api.ReminderViewSet,'reminder'),
    ('notifications',api.NotificationViewSet,'notification'), ('my/trips',api.MyTripViewSet,'my-trip'),
    ('audit-entries',api.AuditEntryViewSet,'audit-entry'),
]:
    router.register(prefix,view,basename=name)

urlpatterns = [
    path('admin/',admin.site.urls), path('login/',auth.LoginView.as_view(template_name='registration/login.html'),name='login'),
    path('logout/',auth.LogoutView.as_view(),name='logout'), path('',views.index,name='index'),
    path('api/v1/me/',api.MeView.as_view()), path('api/v1/dashboard/',api.DashboardView.as_view()),
    path('api/v1/reports/<str:report_type>/',api.ReportView.as_view()), path('api/v1/',include(router.urls)),
]
