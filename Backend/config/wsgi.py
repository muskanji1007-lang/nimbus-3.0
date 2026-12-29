"""
WSGI config for config project.

It exposes the WSGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/6.1/howto/deployment/wsgi/
"""

import json
import logging
import os
from uuid import UUID

from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

application = get_wsgi_application()


def _request_id_from_environ(environ):
    candidate = environ.get("HTTP_X_REQUEST_ID", "")
    try:
        parsed = UUID(candidate)
    except (AttributeError, TypeError, ValueError):
        return "missing_or_invalid"
    if str(parsed) != candidate.lower():
        return "missing_or_invalid"
    return str(parsed)


def _log_wsgi_request(environ):
    logging.getLogger("apps.registrations").info(
        json.dumps(
            {
                "event": "wsgi.request_received",
                "request_id": _request_id_from_environ(environ),
                "method": environ.get("REQUEST_METHOD", "unknown"),
            },
            separators=(",", ":"),
        )
    )


_django_application = application


def application(environ, start_response):
    # This runs before Django middleware and view dispatch, so its presence
    # establishes that the WSGI process accepted the request.
    _log_wsgi_request(environ)
    return _django_application(environ, start_response)
