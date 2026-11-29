import hashlib
import secrets
from datetime import timedelta
from urllib.parse import urlencode

from asgiref.sync import async_to_sync
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from Azaniah.asgi import application
from .models import Conversation, Message, WebSocketTicket

User = get_user_model()


class ConversationMessageApiTests(APITestCase):
    def setUp(self):
        self.sender = User.objects.create_user(
            username="http-sender",
            password="test-password",
        )
        self.recipient = User.objects.create_user(
            username="http-recipient",
            password="test-password",
        )
        self.outsider = User.objects.create_user(
            username="http-outsider",
            password="test-password",
        )
        self.conversation = Conversation.objects.create()
        self.conversation.participants.add(self.sender, self.recipient)
        self.url = reverse(
            "conversation-detail",
            kwargs={"conversation_id": self.conversation.id},
        )

    def test_participant_can_post_then_read_message_history(self):
        self.client.force_authenticate(user=self.sender)

        post_response = self.client.post(
            self.url,
            {"content": "  Saved over HTTP.  "},
            format="json",
        )
        self.assertEqual(post_response.status_code, 201)
        self.assertEqual(post_response.data["sender"], self.sender.id)
        self.assertEqual(post_response.data["sender_username"], self.sender.username)
        self.assertEqual(post_response.data["content"], "Saved over HTTP.")

        get_response = self.client.get(self.url)
        self.assertEqual(get_response.status_code, 200)
        self.assertEqual(len(get_response.data), 1)
        self.assertEqual(get_response.data[0]["content"], "Saved over HTTP.")
        self.assertEqual(get_response.data[0]["id"], post_response.data["id"])

    def test_conversation_list_includes_public_participant_names(self):
        self.client.force_authenticate(user=self.sender)

        response = self.client.get(reverse("conversations"))

        self.assertEqual(response.status_code, 200)
        conversation_data = response.data[0]
        self.assertEqual(conversation_data["participants"], [self.sender.id, self.recipient.id])
        self.assertEqual(
            conversation_data["participant_details"],
            [
                {"id": self.sender.id, "username": self.sender.username},
                {"id": self.recipient.id, "username": self.recipient.username},
            ],
        )

    def test_nonparticipant_cannot_read_or_send_messages(self):
        self.client.force_authenticate(user=self.outsider)

        get_response = self.client.get(self.url)
        post_response = self.client.post(
            self.url,
            {"content": "This must not be stored."},
            format="json",
        )

        self.assertEqual(get_response.status_code, 404)
        self.assertEqual(post_response.status_code, 404)
        self.assertEqual(Message.objects.count(), 0)


class WebSocketTicketApiTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="chat-reader",
            password="test-password",
        )
        self.client.force_authenticate(user=self.user)

    def test_authenticated_user_receives_short_lived_ticket(self):
        response = self.client.post(reverse("websocket-ticket"))

        self.assertEqual(response.status_code, 201)
        ticket = response.data["ticket"]
        ticket_record = WebSocketTicket.objects.get(user=self.user)
        self.assertEqual(
            ticket_record.token_hash,
            hashlib.sha256(ticket.encode("utf-8")).hexdigest(),
        )
        self.assertNotEqual(ticket_record.token_hash, ticket)
        self.assertGreater(ticket_record.expires_at, timezone.now())
        self.assertLessEqual(
            ticket_record.expires_at,
            timezone.now() + timedelta(seconds=61),
        )

    def test_ticket_endpoint_requires_authentication(self):
        self.client.force_authenticate(user=None)

        response = self.client.post(reverse("websocket-ticket"))

        self.assertEqual(response.status_code, 401)
        self.assertEqual(WebSocketTicket.objects.count(), 0)


class ChatWebSocketTests(TransactionTestCase):
    def setUp(self):
        self.sender = User.objects.create_user(
            username="sender",
            password="test-password",
        )
        self.recipient = User.objects.create_user(
            username="recipient",
            password="test-password",
        )
        self.outsider = User.objects.create_user(
            username="outsider",
            password="test-password",
        )
        self.conversation = Conversation.objects.create()
        self.conversation.participants.add(self.sender, self.recipient)

    def make_ticket(self, user):
        token = secrets.token_urlsafe(32)
        WebSocketTicket.objects.create(
            user=user,
            token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
            expires_at=timezone.now() + timedelta(seconds=60),
        )
        return token

    def communicator(self, user, ticket):
        query = urlencode({"ticket": ticket})
        path = f"/ws/chat/{self.conversation.id}/?{query}"
        headers = [(b"origin", b"http://localhost")]
        return WebsocketCommunicator(application, path, headers=headers)

    def test_participants_receive_the_saved_message(self):
        sender_ticket = self.make_ticket(self.sender)
        recipient_ticket = self.make_ticket(self.recipient)

        async def exercise():
            sender_socket = self.communicator(self.sender, sender_ticket)
            recipient_socket = self.communicator(self.recipient, recipient_ticket)

            sender_connected, _ = await sender_socket.connect()
            recipient_connected, _ = await recipient_socket.connect()
            self.assertTrue(sender_connected)
            self.assertTrue(recipient_connected)

            await sender_socket.send_json_to({
                "type": "chat.message",
                "content": "  Hello from the socket!  ",
                "sender": self.outsider.id,
            })

            sender_event = await sender_socket.receive_json_from()
            recipient_event = await recipient_socket.receive_json_from()
            self.assertEqual(sender_event, recipient_event)
            self.assertEqual(sender_event["type"], "chat.message")
            self.assertEqual(sender_event["content"], "Hello from the socket!")
            self.assertEqual(sender_event["sender"], self.sender.id)
            self.assertEqual(sender_event["sender_username"], self.sender.username)

            await sender_socket.disconnect()
            await recipient_socket.disconnect()
            return sender_event

        event = async_to_sync(exercise)()
        message = Message.objects.get(conversation=self.conversation)
        self.assertEqual(event["id"], message.id)
        self.assertEqual(message.sender, self.sender)
        self.assertEqual(message.content, "Hello from the socket!")

    def test_nonparticipant_cannot_connect(self):
        ticket = self.make_ticket(self.outsider)

        async def exercise():
            socket = self.communicator(self.outsider, ticket)
            connected, close_code = await socket.connect()
            self.assertFalse(connected)
            self.assertEqual(close_code, 4403)

        async_to_sync(exercise)()

    def test_ticket_can_only_be_used_once(self):
        ticket = self.make_ticket(self.sender)

        async def exercise():
            first_socket = self.communicator(self.sender, ticket)
            first_connected, _ = await first_socket.connect()
            self.assertTrue(first_connected)
            await first_socket.disconnect()

            second_socket = self.communicator(self.sender, ticket)
            second_connected, close_code = await second_socket.connect()
            self.assertFalse(second_connected)
            self.assertEqual(close_code, 4401)

        async_to_sync(exercise)()

    def test_invalid_message_is_not_saved(self):
        ticket = self.make_ticket(self.sender)

        async def exercise():
            socket = self.communicator(self.sender, ticket)
            connected, _ = await socket.connect()
            self.assertTrue(connected)

            await socket.send_json_to({
                "type": "chat.message",
                "content": "   ",
            })
            response = await socket.receive_json_from()
            self.assertEqual(response["type"], "error")
            await socket.disconnect()

        async_to_sync(exercise)()
        self.assertEqual(Message.objects.count(), 0)
