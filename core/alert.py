"""
알림을 한 곳에서 관리한다
현재: 콘솔 출력 + 파일 로그
추후: Slack webhook 추가 예정
"""
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import List

from core.result import CheckResult, Status
from core.config import get as get_config

# 로거 설정
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("cloud-monitoring")


def notify(results: List[CheckResult]) -> None:
    """
    체크 결과를 받아서 알림을 보낸다
    - 항상: 콘솔 출력 + 파일 로그
    - warn/error가 있으면: Slack (설정된 경우)
    """
    _log_to_console(results)
    _log_to_file(results)

    issues = [r for r in results if r.status != Status.OK]
    if issues:
        _notify_slack(issues)


def _log_to_console(results: List[CheckResult]) -> None:
    print(f"\n{'='*50}")
    print(f"  Cloud Monitoring  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'='*50}")
    for r in results:
        print(f"  {r}")
    print(f"{'='*50}\n")


def _log_to_file(results: List[CheckResult]) -> None:
    cfg = get_config().get("log", {})
    log_path = Path(cfg.get("path", "logs/health.log"))
    log_path.parent.mkdir(parents=True, exist_ok=True)

    with open(log_path, "a") as f:
        for r in results:
            f.write(json.dumps(r.to_dict(), ensure_ascii=False) + "\n")


def _notify_slack(issues: List[CheckResult]) -> None:
    cfg = get_config().get("slack", {})
    webhook_url = cfg.get("webhook_url")
    if not webhook_url:
        return  # Slack 미설정 시 스킵

    try:
        import urllib.request
        lines = [str(r) for r in issues]
        text = f"*KICloud Health Check 이상 감지*\n" + "\n".join(lines)
        payload = json.dumps({"text": text}).encode()
        req = urllib.request.Request(
            webhook_url,
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        urllib.request.urlopen(req, timeout=5)
        logger.info(f"Slack 알림 전송: {len(issues)}건")
    except Exception as e:
        logger.warning(f"Slack 알림 실패: {e}")