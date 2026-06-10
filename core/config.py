# core/config.py 내용
import yaml
from pathlib import Path

_DEFAULT_CONFIG_PATH = Path(__file__).parent.parent / "config.yaml"

def load(path=_DEFAULT_CONFIG_PATH):
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(
            f"설정 파일 없음: {path}\n"
            f"config.yaml.example을 복사해서 config.yaml을 만들어주세요."
        )
    with open(path) as f:
        return yaml.safe_load(f)

_config = None

def get():
    global _config
    if _config is None:
        _config = load()
    return _config