# backend/back/consumers.py
"""WebSocket consumer for realtime events (/ws/events/).

Auth: the JWT access token is passed at connection time as the `token`
query parameter (?token=<access>) — browsers cannot set custom headers on
the WebSocket handshake — and validated against SimpleJWT.
No token / invalid token / inactive user => connection refused (close 4401,
surfaced to WS clients as a 403 handshake rejection).

Group membership mirrors the REST RBAC:
- "all": every authenticated user (task lifecycle events)
- "admins": ADMIN role only (integrity alerts)
The role is computed server-side via the SAME back.roles._role_of used by
the DRF permissions — the client cannot claim a role.
"""
import logging

from channels.generic.websocket import AsyncJsonWebsocketConsumer
from rest_framework_simplejwt.tokens import AccessToken
from rest_framework_simplejwt.exceptions import TokenError

logger = logging.getLogger(__name__)


class EventsConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        try:
            user = await self._authenticate()
            if user is None:
                await self.close(code=4401)   # surfaces as HTTP 403 at handshake
                return

            self.user = user
            self.role = await self._role_of(user)

            self.groups = ["all"]
            if self.role == "ADMIN":
                self.groups.append("admins")

            for group in self.groups:
                await self.channel_layer.group_add(group, self.channel_name)

            await self.accept()
            logger.info("Realtime: %s (%s) connected, groups=%s",
                        user.username, self.role, self.groups)
        except Exception:
            # daphne turns unhandled connect() exceptions into a bare
            # HTTP 500 at handshake with no visible traceback — log loudly.
            logger.exception("Realtime: connect() failed")
            await self.close(code=1011)

    async def disconnect(self, close_code):
        for group in getattr(self, "groups", []):
            await self.channel_layer.group_discard(group, self.channel_name)

    # -- handlers -----------------------------------------------------------

    async def receive(self, text_data=None, bytes_data=None):
        # Read-only channel: clients listen, they do not talk.
        return

    async def realtime_event(self, event):
        """Handler for messages sent via back.realtime.emit_event()
        (`{"type": "realtime.event", ...}` maps to this method name)."""
        await self.send_json({
            "type": event["event_type"],
            "payload": event["payload"],
        })

    # -- auth helpers --------------------------------------------------------

    async def _authenticate(self):
        """Validate the JWT from the query string. Returns the user or None."""
        from urllib.parse import parse_qs

        raw_params = parse_qs(self.scope.get("query_string", b"").decode())
        token_raw = (raw_params.get("token") or [None])[0]
        if not token_raw:
            return None
        try:
            access = AccessToken(token_raw)
            user_id = access["user_id"]
        except (TokenError, KeyError):
            return None

        from django.contrib.auth.models import User
        from asgiref.sync import sync_to_async
        return await sync_to_async(
            User.objects.filter(id=user_id, is_active=True).first
        )()

    async def _role_of(self, user):
        from asgiref.sync import sync_to_async
        from back.roles import _role_of
        return await sync_to_async(_role_of)(user)
