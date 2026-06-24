class NotificationProvider:
    async def send(self, payload: dict) -> bool:
        raise NotImplementedError
