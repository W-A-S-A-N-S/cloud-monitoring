"""
checks/ceph_capacity.py

Ceph 클러스터 용량 점검 체크.
기존 레포 규약에 맞춰 run.py가 무인자로 호출하는 run_all()을 제공한다
(openstack_check.run_all 과 동일한 형태). Slack 전송은 core/alert.py(notify)가 담당.

탐지 항목
--------
1) 정적 임계   : config의 ceph_storage_warning_pct / ceph_storage_error_pct 기준
2) 예측(ETA)   : 증가율 추정으로 error 임계 도달까지 ETA가 짧으면 선제 알람
3) 폭주(runaway): 추세상 매우 짧은 시간 내 error 도달 예상 시 즉시 ERROR
                 (이번 사고의 23->93 TiB 무제한 급증을 임계 도달 전에 포착)
4) Quota 미설정 : CephFS 서브볼륨에 quota가 없으면 governance 위험으로 WARN
                 (사고 근본 원인 = 외부 테넌트 quota 부재)
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import List, Optional, Sequence

from core.result import CheckResult, Status
from core.ceph_client import (
    OsdUsage, PoolUsage, SubvolumeUsage,
    collect_osds, collect_pools, collect_subvolumes,
)
from core.forecast import Forecast, build_forecast
from core.state_store import SampleStore

# Status 비교용 순위(기존 Status가 IntEnum이 아니어도 동작하도록)
_RANK = {Status.OK: 0, Status.WARN: 1, Status.ERROR: 2}


@dataclass
class Thresholds:
    warn_pct: float = 50.0          # config: ceph_storage_warning_pct
    error_pct: float = 70.0         # config: ceph_storage_error_pct
    warn_eta_sec: float = 24 * 3600   # warn_pct까지 24h 내 예상 -> WARN
    error_eta_sec: float = 6 * 3600   # error_pct까지 6h 내 예상 -> ERROR
    runaway_eta_sec: float = 1 * 3600 # error_pct까지 1h 내 예상 -> ERROR(폭주)
    min_samples: int = 4
    min_span_sec: float = 20 * 60
    min_r2: float = 0.6
    # 기존 레포의 logs/ 관례에 맞춘 상대경로(쓰기 권한 문제 회피).
    state_path: str = "logs/ceph_samples.json"

    @classmethod
    def from_config(cls, config: Optional[dict]) -> "Thresholds":
        cfg = config or {}
        th = cfg.get("thresholds", {}) or {}
        cp = cfg.get("ceph", {}) or {}
        return cls(
            warn_pct=float(th.get("ceph_storage_warning_pct", 50.0)),
            error_pct=float(th.get("ceph_storage_error_pct", 70.0)),
            state_path=cp.get("state_path", cls.state_path),
        )


@dataclass
class Finding:
    entity: str
    status: Status
    message: str
    eta_sec: Optional[float] = None
    tags: List[str] = field(default_factory=list)


def _fmt_eta(sec: Optional[float]) -> str:
    if sec is None:
        return "-"
    if sec < 3600:
        return f"{sec / 60:.0f}분"
    if sec < 86400:
        return f"{sec / 3600:.1f}시간"
    return f"{sec / 86400:.1f}일"


def _trustworthy(fc: Optional[Forecast], th: Thresholds) -> bool:
    return bool(
        fc and fc.n_samples >= th.min_samples and fc.span_sec >= th.min_span_sec
        and fc.fit_quality >= th.min_r2 and fc.slope_per_sec > 0
    )


def _evaluate(entity, used_bytes, capacity_bytes, percent, samples, th) -> Optional[Finding]:
    fc = build_forecast(samples)

    # 정적 임계
    static = Status.OK
    if percent >= th.error_pct:
        static = Status.ERROR
    elif percent >= th.warn_pct:
        static = Status.WARN

    # 예측
    pred = Status.OK
    eta: Optional[float] = None
    note = ""
    if _trustworthy(fc, th) and capacity_bytes > 0:
        err_target = capacity_bytes * th.error_pct / 100.0
        warn_target = capacity_bytes * th.warn_pct / 100.0
        eta_err = fc.eta_seconds_to(err_target)      # type: ignore[union-attr]
        eta_warn = fc.eta_seconds_to(warn_target)    # type: ignore[union-attr]
        if eta_err is not None and eta_err <= th.runaway_eta_sec:
            pred, eta = Status.ERROR, eta_err
            note = f"폭주 추세: {th.error_pct:.0f}%까지 {_fmt_eta(eta_err)}"
        elif eta_err is not None and eta_err <= th.error_eta_sec:
            pred, eta = Status.ERROR, eta_err
            note = f"{th.error_pct:.0f}%까지 {_fmt_eta(eta_err)} 예상"
        elif eta_warn is not None and eta_warn <= th.warn_eta_sec:
            pred, eta = Status.WARN, eta_warn
            note = f"{th.warn_pct:.0f}%까지 {_fmt_eta(eta_warn)} 예상"

    status = static if _RANK[static] >= _RANK[pred] else pred
    if status == Status.OK:
        return None

    parts = [f"{percent:.1f}%"]
    if note:
        parts.append(note)
    tags = []
    if eta is not None and eta <= th.runaway_eta_sec and pred == Status.ERROR:
        tags.append("runaway")
    if note:
        tags.append("predicted")
    return Finding(entity, status, " / ".join(parts), eta_sec=eta, tags=tags)


def _collect_findings(osds, pools, subvolumes, store, th, now=None) -> List[Finding]:
    out: List[Finding] = []
    for o in osds:
        key = f"osd.{o.osd_id}"
        store.record(key, o.used_bytes, ts=now)
        f = _evaluate(key, o.used_bytes, o.capacity_bytes, o.percent, store.samples(key), th)
        if f:
            out.append(f)
    for p in pools:
        key = f"pool:{p.name}"
        store.record(key, p.used_bytes, ts=now)
        f = _evaluate(key, p.used_bytes, p.capacity_bytes, p.percent, store.samples(key), th)
        if f:
            out.append(f)
    for sv in subvolumes:
        key = f"subvol:{sv.name}"
        store.record(key, sv.used_bytes, ts=now)
        if not sv.has_quota:
            out.append(Finding(
                key, Status.WARN,
                f"quota 미설정(무제한) · 현재 {sv.used_bytes / 1024**4:.1f} TiB",
                tags=["no-quota", "governance"],
            ))
        else:
            f = _evaluate(key, sv.used_bytes, sv.quota_bytes or 0, sv.percent or 0.0,
                          store.samples(key), th)
            if f:
                out.append(f)
    store.flush()
    return out


def _to_results(findings: Sequence[Finding]) -> List[CheckResult]:
    if not findings:
        return [CheckResult(service="ceph-capacity", status=Status.OK,
                            message="모든 OSD/Pool/서브볼륨 정상")]
    results = []
    for f in findings:
        tag = f" [{','.join(f.tags)}]" if f.tags else ""
        results.append(CheckResult(service=f.entity, status=f.status,
                                   message=f"{f.message}{tag}"))
    results.sort(key=lambda r: _RANK[r.status], reverse=True)
    return results


def check(config: Optional[dict] = None,
          collectors: Optional[dict] = None,
          now: Optional[float] = None) -> List[CheckResult]:
    """Ceph 용량 점검 핵심 로직. CheckResult 리스트 반환.

    collectors: 테스트용 주입 (없으면 라이브 ceph CLI 수집).
        {"osds": fn, "pools": fn, "subvolumes": fn}
    """
    th = Thresholds.from_config(config)
    store = SampleStore(path=th.state_path)
    cp = (config or {}).get("ceph", {}) or {}

    c = collectors or {}
    osds = c["osds"]() if "osds" in c else collect_osds()
    pools = c["pools"]() if "pools" in c else collect_pools()

    # 서브볼륨: 주입이 있으면 사용, 없으면 config에 대상이 지정된 경우에만 라이브 수집.
    # (이전 버전 버그: 라이브 모드에서 항상 []라 quota 점검이 동작하지 않았음)
    if "subvolumes" in c:
        subvols: List[SubvolumeUsage] = c["subvolumes"]()
    elif cp.get("subvolume_volume"):
        subvols = collect_subvolumes(cp["subvolume_volume"], cp.get("subvolume_group"))
    else:
        subvols = []

    findings = _collect_findings(osds, pools, subvols, store, th, now=now)
    return _to_results(findings)


# ---- run.py가 호출하는 무인자 진입점 (openstack_check.run_all 과 동일 규약) ----

def _load_config(path: str = "config.yaml") -> dict:
    """config.yaml이 있으면 읽고, 없거나 실패하면 빈 dict(기본값 사용)."""
    try:
        import yaml  # requirements의 PyYAML
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
    except Exception:
        pass
    return {}


def run_all() -> List[CheckResult]:
    """run.py 레지스트리에서 무인자로 호출하는 진입점."""
    return check(_load_config())