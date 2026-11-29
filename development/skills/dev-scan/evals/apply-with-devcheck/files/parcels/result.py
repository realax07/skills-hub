from dataclasses import dataclass
from typing import Any, Optional


@dataclass
class Result:
    ok: bool
    value: Any = None
    error: Optional[str] = None


def ok(value=None) -> Result:
    return Result(True, value)


def fail(error: str) -> Result:
    return Result(False, error=error)
