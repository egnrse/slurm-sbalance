# config.py

import yaml

from dataclasses import dataclass, fields
from pathlib import Path
from yaml.scanner import ScannerError

from typing import Any, Dict, Optional

class ConfigError(Exception):
    pass

@dataclass(frozen=True)
class Config:
    begin_date: str # since when to count used time (format: MM/DD/YY)
    qos_assign: str # what qos are assigned to (supported: 'Account'/'User')

# default values
DEFAULT_CONFIG = Config(
    begin_date="12/31/19",
    qos_assign="Account",
)

def load(path: Optional[str]) -> Config:
    if not path:
        path = "/etc/sbalance/config.yaml"
    p = Path(path)

    data: Dict[str, Any] = {}
    try:
        if p.exists():
            with p.open("r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
    except ScannerError as e:
        if hasattr(e, 'problem_mark'):
            if e.context != None:
                text = str(e.problem_mark) + '\n  ' + str(e.problem) + ' ' + str(e.context)
            else:
                text = str(e.problem_mark) + '\n  ' + str(e.problem)
        else:
            text = str(e)
        raise ConfigError(
            f"invalid yaml config: '{path}'\n" + text
        )

    # test config
    valid_keys = {f.name for f in fields(Config)}
    unknown_keys = set(data.keys()) - valid_keys
    if unknown_keys:
        raise ConfigError(
            f"invalid config keys in '{path}':\n"
            f"  {', '.join(unknown_keys)}\n"
            f"allowed keys: {', '.join(valid_keys)}"
        )

    cfg = {**DEFAULT_CONFIG.__dict__, **data}
    return Config(**cfg)
