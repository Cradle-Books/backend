from channels.generic.websocket import AsyncJsonWebsocketConsumer #websocket behavior that adds JSON encoding and decoding
from channels.db import database_sync_to_async
from django.contrib.auth.models import AnonymousUser

from .models import Conversation, Message
from .serializers import MessageSerializer, public_chat_username


@database_sync_to_async
def conversation_has_participant(conversation_id, user_id):
    return Conversation.objects.filter(
        id=conversation_id,
        participants__id=user_id,
    ).exists()


@database_sync_to_async
def save_chat_message(conversation_id, user_id, text):
    conversation = Conversation.objects.filter(
        id=conversation_id,
        participants__id=user_id,
    ).first()
    if conversation is None:
        return None

    message = Message.objects.create(
        conversation=conversation,
        sender_id=user_id,
        content=text,
    )
    return {
        "id": message.id,
        "conversation": conversation.id,
        "sender": user_id,
        "sender_username": public_chat_username(message.sender),
        "content": message.content,
        "created_at": message.created_at.isoformat(),
    }


class EchoConsumer(AsyncJsonWebsocketConsumer): #this class inherits from AsyncWebsocketConsumer, which is a base class provided by Django Channels for handling WebSocket connections asynchronously.
    async def connect(self):
        """channels calls connect() when a browser client attempts to establish a WebSocket connection with 
        the server. The method is asynchronous, allowing it to handle
        multiple connections concurrently without blocking the event loop."""
        await self.accept() #self refers to the instance of the EchoConsumer class. The accept() method is called to accept the WebSocket connection, allowing communication between the client and server.

    async def receive_json(self, content, **kwargs): #channels calls recerve() when a connected browser send a message
        if not isinstance(content, dict): 
            await self.send_json({
                "type": "error",
                "message": "Send a JSON object",
            })
            return

        if content.get("type") != "chat.message":
            await self.send_json({
                "type": "error",
                "message": "Unsupported message type",
            })
            return
        
        text = content.get("content")

        if not isinstance(text, str): #checks that the instance of the text is a string.
            await self.send_json({
                "type": "error",
                "message": "Message content must be a string",
            })
            return

        text = text.strip()

        if not text:
            await self.send_json({
                "type": "error",
                "message": "Message content cannot be empty",
            })
            return

        if len(text) > 1000:
            await self.send_json({
                "type": "error",
                "message": "Message content cannot exceed 1000 characters",
            })
            return

        await self.send_json({
            "type": "chat.message",
            "content": text,
        })

        """reason for this echoconsumer is to test the websocket connection.
        the exact messages sent by the client are echoed(resent) back to the client.
        just like texting with someone that sends exactly what you sent to them.
        this is useful for testing the websocket connection and ensuring that messages are being sent and received correctly."""


class ChatConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        user = self.scope.get("user", AnonymousUser())
        self.conversation_id = self.scope["url_route"]["kwargs"]["conversation_id"]

        if not user.is_authenticated:
            await self.close(code=4401)
            return

        if not await conversation_has_participant(self.conversation_id, user.id):
            await self.close(code=4403)
            return

        self.group_name = f"chat_conversation_{self.conversation_id}"
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        if hasattr(self, "group_name"):
            await self.channel_layer.group_discard(self.group_name, self.channel_name)

    async def receive_json(self, content, **kwargs):
        if not isinstance(content, dict) or content.get("type") != "chat.message":
            await self.send_json({
                "type": "error",
                "message": "Send a chat.message event.",
            })
            return

        serializer = MessageSerializer(data={"content": content.get("content")})
        if not serializer.is_valid():
            await self.send_json({
                "type": "error",
                "message": "Message content is invalid.",
                "errors": serializer.errors,
            })
            return

        user = self.scope["user"]
        message = await save_chat_message(
            self.conversation_id,
            user.id,
            serializer.validated_data["content"],
        )
        if message is None:
            await self.close(code=4403)
            return

        await self.channel_layer.group_send(
            self.group_name,
            {
                "type": "chat.message",
                "message": message,
            },
        )

    async def chat_message(self, event):
        await self.send_json({
            "type": "chat.message",
            **event["message"],
        })
