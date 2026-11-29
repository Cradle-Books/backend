from rest_framework import serializers
from Azaniah.authentication.models import Profile
from .models import Conversation, Message


def public_chat_username(user):
    profile = (
        Profile.objects.select_related("account")
        .filter(account__Email=user.email)
        .first()
    )
    if profile:
        return profile.Username.strip() or profile.account.Username.strip()
    if user.username and user.username.casefold() != (user.email or "").casefold():
        return user.username
    return "Reader"


class ConversationSerializer(serializers.ModelSerializer):
    participant_details = serializers.SerializerMethodField()

    class Meta:
        model = Conversation
        fields = ["id", "participants", "participant_details", "created_at"]

    def get_participant_details(self, conversation):
        return [
            {"id": user.pk, "username": public_chat_username(user)}
            for user in conversation.participants.all()
        ]

class MessageSerializer(serializers.ModelSerializer):
    sender_username = serializers.SerializerMethodField()
    content = serializers.CharField(max_length = 2000, trim_whitespace = True)

    class Meta:
        model = Message
        fields = ['id', 'conversation', 'sender', 'sender_username', 'content', 'created_at']
        read_only_fields = ['conversation', 'sender', 'created_at'] #so that they are not requested during data fetching from user and are instead read from the active session

    def get_sender_username(self, message):
        return public_chat_username(message.sender)
