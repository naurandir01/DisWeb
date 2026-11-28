"""
ASGI config for back project.

Channels the WebSocket routes (/ws/events/) and mounts the classic Django
ASGI application for everything else (REST API remains served by gunicorn
in WSGI mode; this module is used by the dedicated ASGI server that hosts
the realtime consumers).
"""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'back.settings')

django_asgi_app = get_asgi_application()

from channels.routing import ProtocolTypeRouter, URLRouter
from django.urls import path

from back.consumers import EventsConsumer

application = ProtocolTypeRouter({
    "http": django_asgi_app,
    # NOTE: no AuthMiddlewareStack — auth is ENTIRELY JWT-based here, done
    # inside EventsConsumer.connect() from the ?token= query parameter.
    # AuthMiddlewareStack would 403 anonymous WebSocket handshakes before
    # the consumer ever sees them.
    "websocket": URLRouter([
        path("ws/events/", EventsConsumer.as_asgi()),
    ]),
})
