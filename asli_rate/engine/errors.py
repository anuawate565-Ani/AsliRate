"""Typed pure errors raised by the deterministic financial engine (§10.0)."""

from __future__ import annotations

from asli_rate.domain.enums import UnsupportedCode


class UnsupportedStructure(ValueError):
    """Loan structure or solver-domain condition outside MVP support (§5.2)."""

    def __init__(self, reason_code: UnsupportedCode, path: str = "", message: str = "") -> None:
        self.reason_code = reason_code
        self.path = path
        self.message = message or reason_code.value
        super().__init__(self.message)


class ScheduleError(RuntimeError):
    """Internal schedule or flat-rate solver failure (maps to HTTP 500)."""

    def __init__(self, code: str, message: str = "") -> None:
        self.code = code
        super().__init__(message or code)


class IrrError(RuntimeError):
    """IRR solver failure (§10.3)."""

    def __init__(self, code: str, message: str = "") -> None:
        self.code = code
        super().__init__(message or code)
