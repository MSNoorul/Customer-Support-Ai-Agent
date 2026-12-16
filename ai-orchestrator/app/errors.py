"""RFC 9457 problem+json errors with stable codes (docs/api-contracts.md §1.1, §2.1)."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class ProblemError(Exception):
    status = 500
    code = "INTERNAL"
    title = "Something went wrong"

    def __init__(self, title: str | None = None) -> None:
        super().__init__(title or self.title)
        if title:
            self.title = title


class Unauthenticated(ProblemError):
    status, code, title = 401, "UNAUTHENTICATED", "A valid access token is required"


class ForbiddenRole(ProblemError):
    status, code, title = 403, "FORBIDDEN_ROLE", "This endpoint is not available for your role"


class ConversationNotFound(ProblemError):
    status, code, title = 404, "CONVERSATION_NOT_FOUND", "Conversation not found"


class ConversationClosed(ProblemError):
    status, code, title = 409, "CONVERSATION_CLOSED", "This conversation is closed"


class RunInProgress(ProblemError):
    status, code, title = 409, "RUN_IN_PROGRESS", "A reply is already being prepared"


class ValidationFailed(ProblemError):
    status, code, title = 422, "VALIDATION_FAILED", "The request is not valid"


class IdempotencyKeyReused(ProblemError):
    status, code, title = (
        422,
        "IDEMPOTENCY_KEY_REUSED",
        "This key was already used for a different request",
    )


def problem_response(status: int, code: str, title: str) -> JSONResponse:
    headers = {"WWW-Authenticate": 'Bearer realm="ai-support"'} if status == 401 else None
    return JSONResponse(
        {"type": "about:blank", "title": title, "status": status, "code": code},
        status_code=status,
        media_type="application/problem+json",
        headers=headers,
    )


def install(app: FastAPI) -> None:
    async def on_problem(_: Request, exc: Exception) -> JSONResponse:
        assert isinstance(exc, ProblemError)  # noqa: S101 - registered for ProblemError only
        return problem_response(exc.status, exc.code, exc.title)

    async def on_validation(_: Request, exc: Exception) -> JSONResponse:
        # Field names only; never echo the rejected values (they may be message text).
        return problem_response(422, ValidationFailed.code, ValidationFailed.title)

    app.add_exception_handler(ProblemError, on_problem)
    app.add_exception_handler(RequestValidationError, on_validation)
