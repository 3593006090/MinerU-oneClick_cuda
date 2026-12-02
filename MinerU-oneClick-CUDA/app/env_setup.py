"""Package paths and process-local environment."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
LOGS = DATA / "logs"
MODELS = DATA / "models"
OUTPUT = ROOT / "output"
RUNTIME = ROOT / "runtime"
PYTHON = RUNTIME / "python" / "python.exe"
APP = ROOT / "app"
MATRIX = json.loads((ROOT / "cuda-matrix.json").read_text(encoding="utf-8-sig"))
SETTINGS = ROOT / "settings.json"
MODES = ("auto", "cuda", "cpu")
TIERS = ("flash", "basic", "standard", "advanced")


def save_json(path: Path, values: dict) -> None:
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        staging = Path(stream.name)
        json.dump(values, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    try:
        staging.replace(path)
    finally:
        staging.unlink(missing_ok=True)


def settings() -> dict:
    values = json.loads(SETTINGS.read_text(encoding="utf-8-sig"))
    if values.get("device") not in MODES or values.get("tier") not in TIERS:
        raise ValueError("settings.json 的 device 或 tier 无效。")
    if values.get("cuda_visible_devices") is not None and not isinstance(values["cuda_visible_devices"], str):
        raise ValueError("cuda_visible_devices 必须是字符串或 null。")
    if not isinstance(values.get("full", False), bool):
        raise ValueError("full 必须是布尔值。")
    return values


def build_env(values: dict | None = None, profile: str | None = None, exe: Path | None = None) -> dict[str, str]:
    env = os.environ.copy()
    for key in list(env):
        if key.upper().startswith(("PYTHON", "PIP_", "MINERU_MODEL_", "MINERU_LLAMA_CPP_")):
            env.pop(key)
    env.pop('MINERU_CONFIG', None)
    paths = {
        "MINERU_HOME": DATA,
        "TEMP": DATA / "temp", "TMP": DATA / "temp",
        "APPDATA": DATA / "appdata", "LOCALAPPDATA": DATA / "localappdata",
        "TORCH_HOME": DATA / "torch-cache", "CUDA_CACHE_PATH": DATA / "cuda-cache",
        "TRITON_CACHE_DIR": DATA / "triton-cache", "HF_HOME": DATA / "hf-cache",
        "HF_HUB_CACHE": DATA / "hf-cache" / "hub", "MODELSCOPE_CACHE": DATA / "ms-cache",
        "GRADIO_TEMP_DIR": DATA / "gradio", "PIP_CACHE_DIR": DATA / "pip-cache",
        "XDG_CACHE_HOME": DATA / "cache", "MINERU_MODEL_BASE_DIR": MODELS,
    }
    for key, path in paths.items():
        path.mkdir(parents=True, exist_ok=True)
    for path in (LOGS, OUTPUT, DATA / "LocalLow"):
        path.mkdir(parents=True, exist_ok=True)
    env.update({key: str(path) for key, path in paths.items()})
    env.update(
        PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONNOUSERSITE="1",
        PYTHONDONTWRITEBYTECODE="1", PIP_CONFIG_FILE=os.devnull, PIP_DISABLE_PIP_VERSION_CHECK="1",
        GRADIO_ANALYTICS_ENABLED="False", HF_HUB_DISABLE_TELEMETRY="1",
        MODELSCOPE_TELEMETRY="off", DO_NOT_TRACK="1", MINERU_MODEL_SOURCE="local", MINERU_LANG="zh",
    )
    prefixes = [APP / "bin", (exe or PYTHON).parent]
    env["PATH"] = os.pathsep.join([*(str(path) for path in prefixes), env.get("PATH", "")])
    if values and values.get("cuda_visible_devices") is not None:
        env["CUDA_VISIBLE_DEVICES"] = values["cuda_visible_devices"]
    if profile:
        cpu = profile == "cpu"
        env.update(
            MINERU_DEVICE_MODE="cpu" if cpu else "cuda",
            MINERU_MODEL_SMALL_BACKEND="onnx" if cpu else "torch",
            MINERU_MODEL_ONNX_DEVICE="cpu",
            MINERU_MODEL_VLM_ENGINE="lmdeploy" if profile == "cuda-full" else "llama-cpp",
        )
        if cpu:
            env["MINERU_LLAMA_CPP_BACKEND"] = "cpu"
    return env


def run_logged(args: list[str], env: dict, logfile: Path, *, quiet: bool = False,
               cwd: Path | None = None) -> int:
    with logfile.open("a", encoding="utf-8") as log:
        log.write(f"\n> {args!r}\n")
        log.flush()
        if quiet:
            return subprocess.call(args, env=env, cwd=cwd or ROOT, stdout=log, stderr=subprocess.STDOUT)
        with subprocess.Popen(
            args, env=env, cwd=cwd or ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            encoding="utf-8", errors="replace", bufsize=1,
        ) as process:
            try:
                for line in process.stdout:
                    log.write(line)
                    log.flush()
                    print(line, end="", flush=True)
                return process.wait()
            except KeyboardInterrupt:
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.terminate()
                return 130


def utf8_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
