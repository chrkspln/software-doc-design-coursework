from django.conf import settings
from django.db import models
from apps.common.models import Timestamped

LICENSE_CATEGORIES = ['A1', 'A', 'B1', 'B', 'C1', 'C', 'D1', 'D', 'BE', 'C1E', 'CE', 'D1E', 'DE', 'T']


class Driver(Timestamped):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='driver_profile', null=True, blank=True)
    full_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=30, blank=True)
    license_number = models.CharField(max_length=40, unique=True, null=True, blank=True)
    license_categories = models.JSONField(default=list, blank=True)
    license_issued_on = models.DateField(null=True, blank=True)
    license_valid_until = models.DateField(null=True, blank=True)
    experience_started_on = models.DateField()
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['full_name']
        constraints = [models.CheckConstraint(condition=models.Q(license_valid_until__isnull=True) | models.Q(license_issued_on__isnull=True) | models.Q(license_valid_until__gte=models.F('license_issued_on')), name='driver_license_dates')]

    def __str__(self):
        return self.full_name


class MedicalExam(Timestamped):
    driver = models.ForeignKey(Driver, on_delete=models.PROTECT, related_name='medical_exams')
    examined_on = models.DateField()
    valid_until = models.DateField()
    result = models.CharField(max_length=8, choices=[('FIT', 'Придатний'), ('UNFIT', 'Непридатний')])
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ['-examined_on', '-id']
        constraints = [models.CheckConstraint(condition=models.Q(valid_until__gte=models.F('examined_on')), name='medical_exam_dates')]
