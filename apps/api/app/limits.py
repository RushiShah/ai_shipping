"""Refuse an oversized request while it arrives, before anything parses or stores it."""

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.errors import error_response


class BodyLimit:
    def __init__(self, app: ASGIApp, path: str, max_bytes: int) -> None:
        self.app, self.path, self.max_bytes = app, path, max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"] != self.path:
            return await self.app(scope, receive, send)
        # Read it here, counting, and replay it: a missing or false length header cannot help.
        messages: list[Message] = []
        size, more = 0, True
        while more:
            message = await receive()
            messages.append(message)
            size += len(message.get("body", b""))
            more = message.get("more_body", False)
            if size > self.max_bytes:
                response = error_response(413, "file_too_large", "Files can be at most 10 MB")
                return await response(scope, receive, send)

        async def replay() -> Message:
            return messages.pop(0) if messages else await receive()

        await self.app(scope, replay, send)
