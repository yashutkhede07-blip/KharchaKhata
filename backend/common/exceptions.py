import logging
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler

logger = logging.getLogger(__name__)


def api_exception_handler(exc, context):
    """Centralized DRF exception handler ensuring consistent JSON error envelopes."""
    response = exception_handler(exc, context)

    if response is None:
        view = context.get('view')
        logger.exception("Unhandled API exception in %s", view.__class__.__name__ if view else 'unknown')
        return Response(
            {'error': 'An unexpected server error occurred.', 'code': 'server_error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    if isinstance(response.data, dict) and 'detail' in response.data:
        if 'error' not in response.data:
            response.data['error'] = str(response.data['detail'])
        if 'code' not in response.data:
            detail_code = getattr(response.data['detail'], 'code', None)
            if detail_code:
                response.data['code'] = str(detail_code)

    return response
