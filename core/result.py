"""
체크 결과의 표준 형태 정의
모든 check 함수는 CheckResult 또는 CheckResult 리스트를 반환한다
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, Any
from enum import Enum


class Status(str, Enum):
    OK    = "ok"
    WARN  = "warn"
    ERROR = "error"


@dataclass
class CheckResult:
    service:   str               # 체크 대상 이름
    status:    Status            # ok / warn / error
    message:   str               # 사람이 읽을 수 있는 설명
    value:     Optional[Any] = None      # 수치 (있는 경우)
    threshold: Optional[Any] = None      # 임계치 (있는 경우)
    timestamp: str = field(
        default_factory=lambda: datetime.now().isoformat(timespec="seconds")
    )

    def is_ok(self) -> bool:
        return self.status == Status.OK

    def to_dict(self) -> dict:
        return {
            "service":   self.service,
            "status":    self.status.value,
            "message":   self.message,
            "value":     self.value,
            "threshold": self.threshold,
            "timestamp": self.timestamp,
        }

    def __str__(self) -> str:
        icon = {"ok": "✅", "warn": "⚠️", "error": "❌"}[self.status.value]
        val  = f" ({self.value})" if self.value is not None else ""
        return f"{icon} [{self.service}]{val} {self.message}"