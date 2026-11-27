"""Windows x64 hardware detection used by the portable bootstrapper.

The detector deliberately treats CUDA as available only when an NVIDIA driver
can be queried.  A graphics adapter listed by Windows alone is not enough to
install the CUDA/PyTorch stack and would make CPU-only machines fail on first
start.  The result is persisted by the bootstrapper so subsequent launches use
the same dependency family without downloading it again.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class DeviceInfo:
    mode: str
    gpus: tuple[str, ...] = ()
    driver: str | None = None
    reason: str = ""

    @property
    def cuda(self) -> bool:
        return self.mode == "cuda"


def _nvidia_smi() -> tuple[tuple[str, ...], str | None]:
    executable = shutil.which("nvidia-smi")
    if not executable:
        return (), None
    try:
        proc = subprocess.run(
            [executable, "--query-gpu=name,driver_version", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return (), None
    if proc.returncode != 0:
        return (), None
    names: list[str] = []
    drivers: list[str] = []
    for line in (proc.stdout or "").splitlines():
        fields = [field.strip() for field in line.split(",", 1)]
        if fields and fields[0]:
            names.append(fields[0])
        if len(fields) == 2 and fields[1]:
            drivers.append(fields[1])
    return tuple(names), (drivers[0] if drivers else None)


def detect() -> DeviceInfo:
    """Return ``cuda`` or ``cpu`` using an explicit override when provided."""
    override = os.environ.get("MINERU_DEVICE_MODE", "").strip().lower()
    if override in {"cpu", "cuda"}:
        return DeviceInfo(override, reason="MINERU_DEVICE_MODE")
    gpus, driver = _nvidia_smi()
    if gpus:
        return DeviceInfo("cuda", gpus, driver, "nvidia-smi")
    return DeviceInfo("cpu", (), None, "未检测到可用 NVIDIA CUDA 驱动")


def marker_path(root: Path) -> Path:
    return root / "data" / ".device_mode"


def read_marker(root: Path) -> str | None:
    try:
        value = marker_path(root).read_text(encoding="utf-8").strip().lower()
    except OSError:
        return None
    return value if value in {"cpu", "cuda"} else None


def write_marker(root: Path, mode: str) -> None:
    if mode not in {"cpu", "cuda"}:
        return
    try:
        marker_path(root).parent.mkdir(parents=True, exist_ok=True)
        marker_path(root).write_text(mode + "\n", encoding="utf-8")
    except OSError:
        pass


def summary(info: DeviceInfo) -> str:
    if info.cuda:
        gpu_text = "; ".join(info.gpus) or "NVIDIA GPU"
        return f"CUDA（{gpu_text}，驱动 {info.driver or '未知'}）"
    return "CPU（未检测到可用 CUDA）"

