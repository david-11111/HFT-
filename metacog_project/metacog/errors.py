from __future__ import annotations


class MetacogError(Exception):
    """Base exception for this package."""


class ValidationError(MetacogError):
    """Raised when an input or an internal structure violates constraints."""


class BudgetExceededError(MetacogError):
    """Raised when a context/time/memory budget would be exceeded."""


class ProtocolError(MetacogError):
    """Raised when protocol validation fails."""


class StorageError(MetacogError):
    """Raised when persistence fails or is unsafe."""

