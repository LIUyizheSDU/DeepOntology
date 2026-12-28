"""One build per folder: lock, progress for other processes, background runs."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import IO, Any

from .i18n import t
from .project import FAILED, CliError

LOCK, PROGRESS, LOG = "build.lock", "progress.json", "build.log"
#: Seconds a detached build gets to fail on something obvious, such as a bad configuration.
EARLY = 3.0
#: Without file locks, a build counts as running while its progress is this fresh, in seconds.
FRESH = 60


def lock(folder: Path) -> IO[str]:
    """Keep a second build out: it would pay for the same answers again."""
    folder.mkdir(parents=True, exist_ok=True)
    handle = (folder / LOCK).open("w", encoding="utf-8")
    try:
        import fcntl

        for wait in (0.1, 0.1, 0.2, None):
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                # Someone may only be looking, which takes a moment.
                if wait is None:
                    raise
                time.sleep(wait)
    except ImportError:
        pass  # Windows has no flock; the build still works, only unprotected.
    except OSError as error:
        handle.close()
        raise CliError(
            t("另一个构建正在使用 {0}", folder),
            t("用 deepontology status 看进度，或用 deepontology build --stop 停掉它"),
        ) from error
    # What an earlier build left must not be taken for this one.
    (folder / PROGRESS).unlink(missing_ok=True)
    return handle


def progress(folder: Path) -> dict[str, Any] | None:
    """Return what the latest build reported; its state is checked, not just read."""
    try:
        data = json.loads((folder / PROGRESS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    if data.get("state") == "running" and not _held(folder, data):
        # Killed, or the computer was switched off.
        data["state"] = "stopped"
    return data


def _held(folder: Path, data: dict[str, Any]) -> bool:
    try:
        import fcntl
    except ImportError:
        return time.time() - float(data.get("updated", 0)) < FRESH
    try:
        with (folder / LOCK).open(encoding="utf-8") as handle:
            fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except OSError:
        return False
    return False


def running(folder: Path) -> dict[str, Any] | None:
    """Return the progress of a build that is at work now."""
    data = progress(folder)
    return data if data and data["state"] == "running" else None


def detach(folder: Path, arguments: list[str]) -> dict[str, Any]:
    """Start a build that outlives this process; problems at the start are reported."""
    lock(folder).close()
    log = folder / LOG
    options: dict[str, Any] = {"start_new_session": True}
    if sys.platform == "win32":
        options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    with log.open("w", encoding="utf-8") as out:
        process = subprocess.Popen(
            [sys.executable, "-m", "deepontology", "build", *arguments],
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            **options,
        )
    end = time.monotonic() + EARLY
    while time.monotonic() < end:
        code = process.poll()
        if code:
            tail = log.read_text(encoding="utf-8").strip().splitlines()[-2:]
            raise CliError(t("构建没有启动：") + " ".join(tail), t("完整记录在 {0}", log), code)
        if code == 0:
            break
        time.sleep(0.1)
    return {"pid": process.pid, "log": str(log), "finished": process.poll() == 0}


def stop(folder: Path, patience: float = 30) -> bool:
    """End the running build; everything finished so far is kept."""
    data = running(folder)
    if data is None:
        return False
    os.kill(int(data["pid"]), signal.SIGTERM)
    end = time.monotonic() + patience
    while time.monotonic() < end:
        if running(folder) is None:
            return True
        time.sleep(0.2)
    raise CliError(t("构建还在收尾"), t("稍后用 deepontology status 查看"), FAILED)
