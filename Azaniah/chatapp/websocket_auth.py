import hashlib
from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from django.contrib.auth.models import AnonymousUser
from django.db import transaction
from django.utils import timezone

from .models import WebSocketTicket


@database_sync_to_async
def authenticate_ticket(token):
    if not token or len(token) > 128:
        return AnonymousUser()

    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = timezone.now()
    with transaction.atomic():
        ticket = (
            WebSocketTicket.objects.select_for_update()
            .select_related("user")
            .filter(
                token_hash=token_hash,
                expires_at__gt=now,
                used_at__isnull=True,
            )
            .first()
        )
        if ticket is None:
            return AnonymousUser()

        consumed = WebSocketTicket.objects.filter(
            pk=ticket.pk,
            expires_at__gt=now,
            used_at__isnull=True,
        ).update(used_at=now)
        if consumed != 1:
            return AnonymousUser()

        user = ticket.user
        if not getattr(user, "is_active", True):
            return AnonymousUser()
        return user


class WebSocketTicketAuthMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        scope = dict(scope)
        try:
            query_string = scope.get("query_string", b"").decode("ascii")
        except UnicodeDecodeError:
            query_string = ""

        ticket = parse_qs(query_string).get("ticket", [""])[0]
        scope["user"] = await authenticate_ticket(ticket)
        return await self.app(scope, receive, send)
