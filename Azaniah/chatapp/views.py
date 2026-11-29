import hashlib
import secrets
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.views import APIView
from .models import Conversation, Message
from .models import WebSocketTicket
from .serializers import ConversationSerializer, MessageSerializer
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework_simplejwt.authentication import JWTAuthentication


class ConversationsView(APIView):
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        conversations = (
            request.user.conversations
            .prefetch_related("participants")
            .order_by("created_at")
        )
        serializer = ConversationSerializer(conversations, many=True)
        return Response(serializer.data)


class CreateConversationView(APIView):
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        participant_ids = request.data.get("participants")
        if not isinstance(participant_ids, list) or len(participant_ids) != 1:
            return Response(
                {"error": "Provide exactly one other participant."},
                status=400,
            )

        try:
            recipient = get_user_model().objects.get(pk=participant_ids[0])
        except (get_user_model().DoesNotExist, ValueError, TypeError):
            return Response({"error": "Participant not found."}, status=404)

        if recipient.pk == request.user.pk:
            return Response({"error": "You cannot start a conversation with yourself."}, status=400)

        conversation = Conversation.objects.create()
        conversation.participants.add(request.user, recipient)
        serializer = ConversationSerializer(conversation)
        return Response(serializer.data, status=201)


class ConversationDetailView(APIView):
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsAuthenticated]

    def get_conversation(self, request, conversation_id):
        return Conversation.objects.filter(
            id=conversation_id,
            participants=request.user,
        ).first()

    def get(self, request, conversation_id):
        conversation = self.get_conversation(request, conversation_id)
        if conversation is None:
            return Response({"error": "Conversation not found."}, status=404)

        messages = conversation.messages.all()
        serializer = MessageSerializer(messages, many=True)
        return Response(serializer.data)

    def post(self, request, conversation_id):
        conversation = self.get_conversation(request, conversation_id)
        if conversation is None:
            return Response({"error": "Conversation not found."}, status=404)

        serializer = MessageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        message = serializer.save(conversation=conversation, sender=request.user)
        return Response(MessageSerializer(message).data, status=201)


class WebSocketTicketView(APIView):
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsAuthenticated]
    ticket_lifetime = timedelta(seconds=60)

    def post(self, request):
        token = secrets.token_urlsafe(32)
        expires_at = timezone.now() + self.ticket_lifetime
        WebSocketTicket.objects.create(
            user=request.user,
            token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
            expires_at=expires_at,
        )
        return Response(
            {"ticket": token, "expires_in": int(self.ticket_lifetime.total_seconds())},
            status=201,
            headers={"Cache-Control": "no-store"},
        )


class CurrentChatUserView(APIView):
    authentication_classes = [JWTAuthentication] #validates the access token of the user and identifies them
    permission_classes = [IsAuthenticated] #only an authenticated user can be granted access(prevents unauthenticated requests)

    def get(self, request):
        return Response({
            "id": request.user.id, #request.user holds the user identified by the validated token
            "username": request.user.username,
        })
