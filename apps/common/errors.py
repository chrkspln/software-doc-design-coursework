from django.core.exceptions import ValidationError
from django.db import IntegrityError
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_handler


class Conflict(APIException):
    status_code = 409
    default_code = 'resource_conflict'
    default_detail = 'Операція суперечить поточному стану даних.'


def exception_handler(exc, context):
    if isinstance(exc, ValidationError):
        return Response({'code': 'validation_error', 'message': 'Перевірте введені дані.',
                         'fields': exc.message_dict if hasattr(exc, 'message_dict') else exc.messages}, status=400)
    if isinstance(exc, IntegrityError):
        return Response({'code': 'resource_conflict', 'message': 'Конфлікт ресурсу або порушення цілісності даних.', 'fields': {}}, status=409)
    response = drf_handler(exc, context)
    if response is not None:
        detail = response.data
        message = detail.get('detail', 'Перевірте дані та права доступу.') if isinstance(detail, dict) else 'Помилка запиту.'
        response.data = {'code': getattr(exc, 'default_code', 'request_error'), 'message': str(message), 'fields': detail}
    return response
