"""
OpenStack 서비스 상태 체크
- 컴퓨트 서비스 (nova-compute) 생존 확인
- VM error 상태 감지
"""
from typing import List
from core.result import CheckResult, Status
from core.client import get_connection


def check_compute_services() -> CheckResult:
    """
    nova-compute 서비스가 모두 살아있는지 확인
    down 상태인 서비스가 있으면 error
    """
    try:
        conn = get_connection()
        services = list(conn.compute.services())

        nova_compute = [s for s in services if s.binary == "nova-compute"]
        down = [s for s in nova_compute if s.state == "down"]
        disabled = [s for s in nova_compute if s.status == "disabled"]

        total = len(nova_compute)
        down_hosts = [s.host for s in down]
        disabled_hosts = [s.host for s in disabled]

        if down:
            return CheckResult(
                service="nova-compute",
                status=Status.ERROR,
                message=f"{len(down)}/{total} 서비스 DOWN: {', '.join(down_hosts)}",
                value={"total": total, "down": len(down), "disabled": len(disabled)},
            )
        if disabled:
            return CheckResult(
                service="nova-compute",
                status=Status.WARN,
                message=f"{len(disabled)}/{total} 서비스 disabled: {', '.join(disabled_hosts)}",
                value={"total": total, "down": 0, "disabled": len(disabled)},
            )
        return CheckResult(
            service="nova-compute",
            status=Status.OK,
            message=f"모든 서비스 정상 ({total}개)",
            value={"total": total, "down": 0, "disabled": 0},
        )

    except Exception as e:
        return CheckResult(
            service="nova-compute",
            status=Status.ERROR,
            message=f"조회 실패: {e}",
        )


def check_error_vms() -> CheckResult:
    """
    ERROR 상태인 VM을 감지
    하나라도 있으면 warn
    """
    try:
        conn = get_connection()
        error_servers = list(conn.compute.servers(
            all_projects=True,
            status="ERROR"
        ))

        if not error_servers:
            return CheckResult(
                service="vm-error-state",
                status=Status.OK,
                message="ERROR 상태 VM 없음",
                value=0,
            )

        names = [s.name for s in error_servers[:5]]  # 최대 5개만 표시
        more = f" 외 {len(error_servers)-5}개" if len(error_servers) > 5 else ""

        return CheckResult(
            service="vm-error-state",
            status=Status.WARN,
            message=f"ERROR 상태 VM {len(error_servers)}개: {', '.join(names)}{more}",
            value=len(error_servers),
        )

    except Exception as e:
        return CheckResult(
            service="vm-error-state",
            status=Status.ERROR,
            message=f"조회 실패: {e}",
        )


def run_all() -> List[CheckResult]:
    return [
        check_compute_services(),
        check_error_vms(),
    ]