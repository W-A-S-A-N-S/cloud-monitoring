"""
cloud-monitoring 실행 진입점
모든 체크를 순서대로 실행하고 결과를 알림으로 전송한다

사용법:
  python run.py                  # 전체 체크
  python run.py --check openstack  # 특정 체크만
"""
import argparse
import sys
from typing import List
from core.result import CheckResult
from core.alert import notify


def run_openstack() -> List[CheckResult]:
    from checks.openstack_check import run_all
    return run_all()


# 체크 항목 등록
# 새 체크 추가할 때 여기에만 추가하면 됨
CHECKS = {
    "openstack": run_openstack,
    # "ceph":       run_ceph,     # 추후 추가
    # "node":       run_node,     # 추후 추가
    # "ldap":       run_ldap,     # 추후 추가
}


def main():
    parser = argparse.ArgumentParser(description="KICloud Health Check")
    parser.add_argument(
        "--check",
        choices=list(CHECKS.keys()),
        help="특정 체크만 실행 (기본: 전체)",
    )
    args = parser.parse_args()

    results: List[CheckResult] = []

    targets = [args.check] if args.check else list(CHECKS.keys())
    for name in targets:
        try:
            results.extend(CHECKS[name]())
        except Exception as e:
            from core.result import CheckResult, Status
            results.append(CheckResult(
                service=name,
                status=Status.ERROR,
                message=f"체크 실행 중 예외 발생: {e}",
            ))

    notify(results)

    # error가 있으면 exit code 1 (cron/CI에서 감지 가능)
    from core.result import Status
    has_error = any(r.status == Status.ERROR for r in results)
    sys.exit(1 if has_error else 0)


if __name__ == "__main__":
    main()