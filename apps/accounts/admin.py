from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import UserChangeForm
from django.contrib.auth.models import User


class FleetUserChangeForm(UserChangeForm):
    def clean(self):
        data = super().clean()
        groups = data.get('groups')
        names = set(groups.values_list('name', flat=True)) if groups is not None else set()
        if 'DRIVER' in names and ('MANAGER' in names or data.get('is_staff') or data.get('is_superuser')):
            raise forms.ValidationError('Кабінет водія потребує окремого облікового запису без ролі керівника та адміністративних прав.')
        return data


admin.site.unregister(User)


@admin.register(User)
class FleetUserAdmin(UserAdmin):
    form = FleetUserChangeForm


admin.site.site_header = 'Адміністрування автопарку'
admin.site.site_title = 'Автопарк'
admin.site.index_title = 'Облікові записи та права доступу'
