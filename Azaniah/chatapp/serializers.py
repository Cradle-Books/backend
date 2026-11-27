from rest_framework import serializers
from .models import Conversation, Message

class ConversationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Conversation
        fields = ['id', 'participants', 'created_at']

class MessageSerializer(serializers.ModelSerializer):
    content = serializers.CharField(max_length = 2000, trim_whitespace = True)

    class Meta:
        model = Message
        fields = ['conversation', 'sender', 'content', 'created_at']
        read_only_fields = ['conversation', 'sender', 'created_at'] #so that they are not requested during data fetching from user and are instead read from the active session
