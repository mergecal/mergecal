import logging
import uuid
from contextvars import ContextVar

import sentry_sdk

request_context: ContextVar[dict | None] = ContextVar("request_context", default=None)


class RequestContextFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        context = request_context.get() or {}
        record.request_id = context.get("request_id")
        # Many calls pass user_id themselves; only fill it in when they don't.
        if not hasattr(record, "user_id"):
            record.user_id = context.get("user_id")
        return True


class RequestContextMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request_id = request.headers.get("X-Railway-Request-Id") or uuid.uuid4().hex
        # Reading request.user marks the session as accessed, which adds
        # "Vary: Cookie" to the response. Feed fetches carry no session cookie,
        # so checking the key first keeps their headers unchanged.
        user_id = request.user.pk if request.session.session_key else None
        token = request_context.set({"request_id": request_id, "user_id": user_id})
        sentry_sdk.set_tag("request_id", request_id)
        try:
            return self.get_response(request)
        finally:
            request_context.reset(token)
