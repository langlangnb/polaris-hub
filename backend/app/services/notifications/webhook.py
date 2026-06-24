import httpx

from app.core.config import settings
from app.services.notifications.base import NotificationProvider


class WebhookNotificationProvider(NotificationProvider):
    async def send(self, payload: dict) -> bool:
        webhook_url = payload.get("webhook_url")
        if not webhook_url:
            return False
        async with httpx.AsyncClient(timeout=settings.webhook_timeout_seconds) as client:
            response = await client.post(webhook_url, json=payload)
            response.raise_for_status()
        return True


webhook_notification_provider = WebhookNotificationProvider()
