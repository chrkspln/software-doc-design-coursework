from rest_framework.permissions import BasePermission


def is_manager(user):
    return user.is_authenticated and user.is_active and (
        user.is_superuser or user.groups.filter(name='MANAGER').exists()
    )


def active_driver(user):
    if not user.is_authenticated or not user.is_active or is_manager(user):
        return None
    if not user.groups.filter(name='DRIVER').exists():
        return None
    from apps.drivers.models import Driver
    return Driver.objects.filter(user=user, is_active=True).first()


class IsFleetManager(BasePermission):
    message = 'Ця операція доступна лише керівнику автопарку.'

    def has_permission(self, request, view):
        return is_manager(request.user)


class IsFleetMember(BasePermission):
    message = 'Обліковий запис не має доступу до автопарку.'

    def has_permission(self, request, view):
        return bool(is_manager(request.user) or active_driver(request.user))
