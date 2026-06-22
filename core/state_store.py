"""
core/state_store.py

엔티티별(OSD/Pool/Subvolume) 사용량 시계열을 파일에 영속화하는 경량 저장소.

cron으로 주기 실행되는 환경을 가정한다. 매 실행마다 현재 샘플을 append하고,
지정 윈도(기본 24h)보다 오래된 샘플은 prune한다.
예측(forecast)이 직전 실행 이력을 활용할 수 있게 하는 것이 목적이다.

외부 의존성 없음(JSON 파일). 동시 실행이 잦다면 향후 SQLite/Redis로 교체 가능.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from typing import Dict, List

from .forecast import Sample


class SampleStore:
    def __init__(self, path: str, window_sec: float = 24 * 3600):
        self.path = path
        self.window_sec = window_sec
        self._data: Dict[str, List[List[float]]] = {}
        self._load()

    def _load(self) -> None:
        if not os.path.exists(self.path):
            self._data = {}
            return
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                self._data = json.load(f)
        except (json.JSONDecodeError, OSError):
            # 손상 시 빈 상태로 시작(알람 자체를 막지 않도록 방어적으로 처리)
            self._data = {}

    def record(self, key: str, value: float, ts: float | None = None) -> None:
        ts = time.time() if ts is None else ts
        series = self._data.setdefault(key, [])
        series.append([ts, value])
        cutoff = ts - self.window_sec
        self._data[key] = [pair for pair in series if pair[0] >= cutoff]

    def samples(self, key: str) -> List[Sample]:
        return [Sample(ts=p[0], value=p[1]) for p in self._data.get(key, [])]

    def flush(self) -> None:
        """원자적 쓰기(임시파일 -> rename)로 중간 손상 방지."""
        directory = os.path.dirname(os.path.abspath(self.path)) or "."
        os.makedirs(directory, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self._data, f, ensure_ascii=False)
            os.replace(tmp, self.path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)