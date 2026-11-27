from django.shortcuts import render
from rest_framework.views import APIView
from .models import Conversation, Message
from .serializers import ConversationSerializer, MessageSerializer
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework_simplejwt.authentication import JWTAuthentication

# Create your views here.
class ConversationsView(APIView):
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        conversation = request.user.conversations.all().order_by("created_at") #works because of the related name of the model
        serializer = ConversationSerializer(conversation, many = True)
        return Response(serializer.data)

class CreateConversationView(APIView):
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        participants = request.data.get("participants", []) #request for the participants that would make up the chat room
        if not participants:
            return Response({"error": "Participants are required."}, status=400)

        conversation = Conversation.objects.create()
        conversation.participants.set(participants)
        conversation.save()

        serializer = ConversationSerializer(conversation)
        return Response(serializer.data, status=201)
    
class ConversationDetailView(APIView):
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsAuthenticated]

    def get_conversation(self, request, conversation_id):
        conversation = Conversation.objects.filter(
            id = conversation_id,
            participants = request.user,
        ).first()

    def get(self, request, conversation_id):
        conversation = self.get_conversation(request, conversation_id)
        if conversation is None:
            return Response({"error": "Conversation not found"}, status = 404)

        messages = conversation.messages.all().order_by("created_at")

        serializer = MessageSerializer(messages, many = True)
        return Response(serializer.data, status = 200)

    def post(self, request):
        conversation = self.get_conversation(request, conversation_id)
        if conversation is None:
            return Response({"error": "Conversation not found"}, status = 404)

        serializer = MessageSerializer(data = request.data)
        serializer.is_valid(raise_exception = True)
        message = serializer.save( 
            #to add the non-requested data to the requested data
            conversation = conversation, 
            sender = request.user,
            )

        return Response(MessageSerializer(message).data, status = 201)

class CurrentChatUserView(APIView):
    authentication_classes = [JWTAuthentication] #validates the access token of the user and identifies them
    permission_classes = [IsAuthenticated] #only an authenticated user can be granted access(prevents unauthenticated requests)

    def get(self, request):
        return Response({
            "id": request.user.id, #request.user holds the user identified by the validated token
            "username": request.user.username,
        })

