"""Typed errors. The boundary turns these into error envelopes.

Spec: spec/CONVENTIONS.md section 7. Error codes are SCREAMING_SNAKE_CASE and stable
-- an app matches on the code, never on the message.
"""
from __future__ import annotations


class LegoError(Exception):
    """A handled failure: the module ran, understood what went wrong, and is saying so."""

    def __init__(self, code: str, message: str, retryable: bool = False,
                 details: dict | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.details = details

    def to_dict(self) -> dict:
        payload = {
            "code": self.code,
            "message": self.message,
            "retryable": self.retryable,
        }
        if self.details:
            payload["details"] = self.details
        return payload


class UsageError(LegoError):
    """The caller broke the contract. Exits 2, not 1."""

    def __init__(self, code: str, message: str, details: dict | None = None):
        super().__init__(code, message, retryable=False, details=details)
