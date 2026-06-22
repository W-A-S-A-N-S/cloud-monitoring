"""
core/forecast.py

용량 시계열에 대한 증가율 기반 예측(time-to-threshold) 유틸리티.

설계 의도
---------
정적 임계값(85/90/95%) 알람만으로는 "이미 위험한 상태"를 사후에 알릴 뿐이다.
이 모듈은 최근 샘플들의 *증가 속도*를 선형회귀로 추정해
"지금 속도면 목표 임계치까지 몇 초 남았는가"를 계산한다.
=> 임계치 도달 *이전에* 선제 알람을 발생시키는 것이 목적.

의존성: 표준 라이브러리만 사용(오프라인/제약 환경 대비, numpy 불필요).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple


@dataclass(frozen=True)
class Sample:
    """단일 관측치. ts는 epoch seconds, value는 사용량(bytes 권장)."""
    ts: float
    value: float


@dataclass(frozen=True)
class Forecast:
    """선형회귀 결과 및 예측치."""
    slope_per_sec: float          # 초당 증가량 (value 단위/sec)
    fit_quality: float            # 결정계수 R^2 (0~1, 신뢰도 판단용)
    n_samples: int                # 사용된 샘플 수
    span_sec: float               # 샘플이 걸친 시간 폭(sec)
    current_value: float          # 가장 최근 샘플 값

    def eta_seconds_to(self, target_value: float) -> Optional[float]:
        """현재 값에서 target_value에 도달하기까지 예상 초.

        - 증가 추세가 아니거나(기울기 <= 0) 이미 목표를 넘었으면 None.
        """
        if self.slope_per_sec <= 0:
            return None
        remaining = target_value - self.current_value
        if remaining <= 0:
            return 0.0
        return remaining / self.slope_per_sec


def _linear_regression(xs: Sequence[float], ys: Sequence[float]) -> Tuple[float, float, float]:
    """최소제곱 단순선형회귀. (slope, intercept, r_squared) 반환.

    큰 epoch 값으로 인한 부동소수 오차를 줄이기 위해 호출 측에서
    x를 첫 샘플 기준 상대초로 정규화해 전달하는 것을 권장한다.
    """
    n = len(xs)
    if n < 2:
        return 0.0, ys[-1] if ys else 0.0, 0.0

    mean_x = sum(xs) / n
    mean_y = sum(ys) / n

    sxx = sum((x - mean_x) ** 2 for x in xs)
    sxy = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))

    if sxx == 0:  # 모든 x가 동일 -> 기울기 정의 불가
        return 0.0, mean_y, 0.0

    slope = sxy / sxx
    intercept = mean_y - slope * mean_x

    # R^2
    ss_tot = sum((y - mean_y) ** 2 for y in ys)
    if ss_tot == 0:
        r2 = 1.0  # 변동이 없으면 완전 적합으로 간주
    else:
        ss_res = sum((y - (slope * x + intercept)) ** 2 for x, y in zip(xs, ys))
        r2 = max(0.0, 1.0 - ss_res / ss_tot)

    return slope, intercept, r2


def build_forecast(samples: Sequence[Sample]) -> Optional[Forecast]:
    """샘플 시계열로부터 Forecast 생성. 샘플이 부족하면 None."""
    if len(samples) < 2:
        return None

    ordered = sorted(samples, key=lambda s: s.ts)
    t0 = ordered[0].ts
    xs = [s.ts - t0 for s in ordered]   # 상대초로 정규화
    ys = [s.value for s in ordered]

    slope, _intercept, r2 = _linear_regression(xs, ys)
    span = xs[-1] - xs[0]

    return Forecast(
        slope_per_sec=slope,
        fit_quality=r2,
        n_samples=len(ordered),
        span_sec=span,
        current_value=ys[-1],
    )