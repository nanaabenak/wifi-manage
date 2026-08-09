"""Test result records for verification artifacts."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


PASS = "PASS"
FAIL = "FAIL"
BLOCKED = "BLOCKED"
SKIP = "SKIP"


@dataclass
class TestResult:
    id: str
    name: str
    endpoint: str
    request: Any
    sanitized_response: Any
    http_status: Any
    actual_behavior: str
    expected_behavior: str
    result: str
    limitations: str
    notes: str = ""
    extras: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def blocked(
    id_: str,
    name: str,
    *,
    reason: str,
    endpoint: str = "n/a",
    expected: str = "",
    limitations: str = "",
) -> TestResult:
    return TestResult(
        id=id_,
        name=name,
        endpoint=endpoint,
        request=None,
        sanitized_response=None,
        http_status=None,
        actual_behavior=reason,
        expected_behavior=expected or "Live Ruijie API behavior matching documentation",
        result=BLOCKED,
        limitations=limitations or reason,
    )
