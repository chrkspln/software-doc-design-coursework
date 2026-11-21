from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.http import HttpResponseForbidden
from apps.accounts.permissions import is_manager, active_driver


@login_required
def index(request):
    if not is_manager(request.user) and not active_driver(request.user):
        return HttpResponseForbidden('Обліковий запис не має доступу до автопарку. Зверніться до адміністратора.')
    return render(request, 'app.html')
