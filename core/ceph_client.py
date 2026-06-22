"""
core/ceph_client.py

`ceph` CLI의 JSON 출력을 정규화된 데이터클래스로 변환하는 수집기.

주의(검증된 사실 범위)
---------------------
ceph df / osd df / fs subvolume info의 JSON 필드명은 Ceph 버전에 따라
세부 차이가 있다. 따라서 본 모듈은 .get() 기반의 *방어적 파싱*을 사용하고,
핵심 값(used/capacity/percent)은 가능한 경우 직접 계산해 보정한다.
운영 클러스터에 적용 전 `ceph df --format json` 실제 출력으로 필드명을 확인할 것.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from typing import List, Optional


# ---- 정규화 모델 -----------------------------------------------------------

@dataclass
class OsdUsage:
    osd_id: int
    used_bytes: float
    capacity_bytes: float

    @property
    def percent(self) -> float:
        if self.capacity_bytes <= 0:
            return 0.0
        return self.used_bytes / self.capacity_bytes * 100.0


@dataclass
class PoolUsage:
    name: str
    used_bytes: float
    capacity_bytes: float          # used + max_avail 근사

    @property
    def percent(self) -> float:
        if self.capacity_bytes <= 0:
            return 0.0
        return self.used_bytes / self.capacity_bytes * 100.0


@dataclass
class SubvolumeUsage:
    name: str
    group: Optional[str]
    used_bytes: float
    quota_bytes: Optional[float]   # None 이면 quota 미설정(= 무제한)

    @property
    def has_quota(self) -> bool:
        return self.quota_bytes is not None and self.quota_bytes > 0

    @property
    def percent(self) -> Optional[float]:
        if not self.has_quota:
            return None
        return self.used_bytes / self.quota_bytes * 100.0  # type: ignore[operator]


# ---- CLI 래퍼 --------------------------------------------------------------

def _run_ceph_json(args: List[str], binary: str = "ceph") -> dict:
    """`ceph <args> --format json` 실행 후 dict 반환."""
    cmd = [binary, *args, "--format", "json"]
    out = subprocess.check_output(cmd, text=True, stderr=subprocess.STDOUT)
    return json.loads(out)


# ---- 파서(주입 가능: 테스트에서 raw dict를 직접 넣을 수 있음) ---------------

def parse_osd_df(raw: dict) -> List[OsdUsage]:
    result: List[OsdUsage] = []
    for node in raw.get("nodes", []):
        if node.get("id") is None or "kb" not in node:
            continue  # host/root 요약 행 건너뜀
        cap = float(node.get("kb", 0)) * 1024
        used = float(node.get("kb_used", 0)) * 1024
        result.append(OsdUsage(osd_id=int(node["id"]), used_bytes=used, capacity_bytes=cap))
    return result


def parse_df_pools(raw: dict) -> List[PoolUsage]:
    result: List[PoolUsage] = []
    for pool in raw.get("pools", []):
        stats = pool.get("stats", {})
        used = float(stats.get("bytes_used", stats.get("stored", 0)) or 0)
        max_avail = float(stats.get("max_avail", 0) or 0)
        result.append(PoolUsage(
            name=pool.get("name", str(pool.get("id", "?"))),
            used_bytes=used,
            capacity_bytes=used + max_avail,
        ))
    return result


def parse_subvolume_info(name: str, group: Optional[str], raw: dict) -> SubvolumeUsage:
    used = float(raw.get("bytes_used", 0) or 0)
    quota_raw = raw.get("bytes_quota", None)
    # "infinite" 또는 0/None 이면 quota 미설정으로 처리
    if quota_raw in (None, "infinite", 0, "0"):
        quota: Optional[float] = None
    else:
        try:
            quota = float(quota_raw)
            if quota <= 0:
                quota = None
        except (TypeError, ValueError):
            quota = None
    return SubvolumeUsage(name=name, group=group, used_bytes=used, quota_bytes=quota)


# ---- 라이브 수집 진입점 -----------------------------------------------------

def collect_osds(binary: str = "ceph") -> List[OsdUsage]:
    return parse_osd_df(_run_ceph_json(["osd", "df"], binary))


def collect_pools(binary: str = "ceph") -> List[PoolUsage]:
    return parse_df_pools(_run_ceph_json(["df"], binary))


def collect_subvolumes(volume: str, group: Optional[str] = None,
                       binary: str = "ceph") -> List[SubvolumeUsage]:
    """지정 볼륨(+group)의 모든 서브볼륨 사용량/quota 수집."""
    list_args = ["fs", "subvolume", "ls", volume]
    if group:
        list_args.append(group)
    names = [e.get("name") for e in _run_ceph_json(list_args, binary) if e.get("name")]

    result: List[SubvolumeUsage] = []
    for sv in names:
        info_args = ["fs", "subvolume", "info", volume, sv]
        if group:
            info_args.append(group)
        info = _run_ceph_json(info_args, binary)
        result.append(parse_subvolume_info(sv, group, info))
    return result