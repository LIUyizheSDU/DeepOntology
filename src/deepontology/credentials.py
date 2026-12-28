"""API keys of the user: from the environment, or saved once outside every workspace."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from .i18n import t

HOME_VARIABLE = "DEEPONTOLOGY_HOME"
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,60}")


def config_home() -> Path:
    """Return the folder for settings of this user."""
    own = os.environ.get(HOME_VARIABLE)
    if own:
        return Path(own).expanduser()
    base = os.environ.get("XDG_CONFIG_HOME")
    return (Path(base) if base else Path.home() / ".config") / "deepontology"


def key_file() -> Path:
    """Return the file that holds the saved keys."""
    return config_home() / "credentials.json"


def key_name(name: str) -> str:
    """Turn "deepseek" into DEEPSEEK_API_KEY; full names stay as they are."""
    name = name.strip()
    # A key given by mistake must not be accepted, stored as a name or repeated.
    if not _NAME.fullmatch(name) or (len(name) > 24 and "_" not in name):
        raise ValueError(t("这里要填名称，例如 deepseek 或 DEEPSEEK_API_KEY，不是密钥本身"))
    return name if name.isupper() or "_" in name else f"{name.upper()}_API_KEY"


def saved_keys() -> dict[str, str]:
    """Read all saved keys."""
    try:
        data = json.loads(key_file().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as error:
        raise ValueError(t("无法读取 {0}：{1}", key_file(), type(error).__name__)) from error
    return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}


def _write(keys: dict[str, str]) -> None:
    path = key_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    part.unlink(missing_ok=True)
    # Created unreadable for others, not changed afterwards.
    handle = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(handle, "w", encoding="utf-8") as stream:
        json.dump(keys, stream, indent=2)
    os.replace(part, path)


def save_key(name: str, value: str) -> None:
    """Save a key for this user."""
    value = value.strip()
    if not value or len(value.split()) != 1:
        raise ValueError(t("密钥为空，或含有空格和换行"))
    _write({**saved_keys(), name: value})


def remove_key(name: str) -> bool:
    """Forget a saved key; return whether there was one."""
    keys = saved_keys()
    if keys.pop(name, None) is None:
        return False
    _write(keys)
    return True


def find_key(name: str) -> str:
    """Return a key; the environment comes first, so that scripts can override."""
    return os.environ.get(name, "").strip() or saved_keys().get(name, "")


def key_source(name: str) -> str:
    """Tell where a key comes from: env, saved or nothing."""
    if os.environ.get(name, "").strip():
        return "env"
    return "saved" if saved_keys().get(name) else ""
