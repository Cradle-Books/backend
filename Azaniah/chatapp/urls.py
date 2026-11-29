from django.urls import path
from .views import (
    ConversationDetailView,
    ConversationsView,
    CreateConversationView,
    CurrentChatUserView,
    WebSocketTicketView,
)

urlpatterns = [
    path("me/", CurrentChatUserView.as_view(), name="chat-current-user"),
    path("conversations/", ConversationsView.as_view(), name="conversations"),
    path("create/", CreateConversationView.as_view(), name="create-conversation"),
    path(
        "conversations/<int:conversation_id>/messages/",
        ConversationDetailView.as_view(),
        name="conversation-detail",
    ),
    path("websocket-ticket/", WebSocketTicketView.as_view(), name="websocket-ticket"),
]
