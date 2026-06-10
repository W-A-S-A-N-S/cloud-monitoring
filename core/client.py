"""
OpenStack 연결을 한 곳에서 관리한다
openstack SDK를 사용하며 config.yaml의 인증 정보를 읽는다
"""
import openstack
from core.config import get as get_config

_conn = None


def get_connection() -> openstack.connection.Connection:
    """
    OpenStack 연결 객체를 반환한다 (싱글턴)
    연결 실패 시 예외를 그대로 올린다
    """
    global _conn
    if _conn is not None:
        return _conn

    cfg = get_config().get("openstack", {})

    _conn = openstack.connect(
        auth_url=cfg["auth_url"],
        project_name=cfg["project_name"],
        username=cfg.get("username"),
        password=cfg.get("password"),
        application_credential_id=cfg.get("application_credential_id"),
        application_credential_secret=cfg.get("application_credential_secret"),
        user_domain_name=cfg.get("user_domain_name", "Default"),
        project_domain_name=cfg.get("project_domain_name", "Default"),
    )
    return _conn