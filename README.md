# cloud-monitoring

KICloud(OpenStack 기반 프라이빗 클라우드) 운영 모니터링 도구

## 배경

운영 중인 KICloud 환경에 모니터링 체계가 없어  
장애를 사용자 문의 후에 감지하는 문제가 있었다.  
회의 Action Item 기반으로 **Proactive Health Check** 시스템을 구축한다.

## 모니터링 항목

| 항목 | 설명 | 상태 |
|---|---|---|
| OpenStack 컴퓨트 서비스 | nova-compute down 감지 | ✅ 구현 |
| VM error 상태 감지 | ERROR 상태 VM 목록 | ✅ 구현 |
| Ceph 스토리지 사용률 | 50% 초과 시 경고 | 🔜 예정 |
| 물리노드 상태 | GMAT 메모리 등 | 🔜 예정 |
| LDAP 서비스 생존 | LDAP up/down | 🔜 예정 |

## 구조

```
cloud-monitoring/
  ├── core/
  │   ├── result.py    # 체크 결과 표준 형태 (CheckResult)
  │   ├── client.py    # OpenStack 연결
  │   ├── config.py    # 설정 파일 로더
  │   └── alert.py     # 알림 (콘솔/파일/Slack)
  ├── checks/
  │   ├── openstack_check.py
  │   ├── ceph_check.py       (예정)
  │   ├── node_check.py       (예정)
  │   └── ldap_check.py       (예정)
  └── run.py           # 실행 진입점
```

## 시작하기

```bash
# 1. 의존성 설치
pip install -r requirements.txt

# 2. 설정 파일 생성
cp config.yaml.example config.yaml
vi config.yaml  # 실제 값 입력

# 3. 실행
python run.py                    # 전체 체크
python run.py --check openstack  # OpenStack만
```

## 실행 결과 예시

```
==================================================
  Cloud Monitoring  2026-06-10 10:00:00
==================================================
  ✅ [nova-compute] 모든 서비스 정상 (9개)
  ⚠️ [vm-error-state] ERROR 상태 VM 2개: test-vm-01, test-vm-02
==================================================
```

## Cron 설정 (선택)

```bash
# 매 10분마다 체크
*/10 * * * * cd /path/to/cloud-monitoring && python run.py >> logs/cron.log 2>&1
```

## 알림 설정

`config.yaml`에 Slack Webhook URL을 입력하면  
warn/error 발생 시 Slack으로 자동 알림이 전송된다.

로그는 `logs/health.log`에 JSON 형태로 저장된다.