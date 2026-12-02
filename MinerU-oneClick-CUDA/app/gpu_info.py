"""Read-only NVIDIA inventory and a real PyTorch CUDA workload."""
from __future__ import annotations

import argparse
import csv
import ctypes
import importlib.metadata as metadata
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from env_setup import APP, LOGS, MATRIX

MESSAGES = {
    "no_driver": "检测到 NVIDIA 硬件，NVIDIA 驱动不可用。请检查设备管理器和驱动。",
    "no_gpu": "未检测到 NVIDIA GPU。",
    "driver_incompatible": f"驱动不兼容。CUDA 12.x Windows 下限 {MATRIX['minimum_driver']}，建议使用 {MATRIX['recommended_driver']} 或更新版本。",
    "torch_missing": "当前环境未安装 PyTorch。使用 --repair 安装 CUDA wheel。",
    "torch_cpu": "当前是 CPU 版 PyTorch。请使用 --repair 准备锁定的 CUDA wheel。",
    "init_failed": "CUDA 初始化或运算失败。请查看 GPU 日志中的原始错误。",
    "dll_missing": "CUDA 或相关原生 DLL 缺失或冲突。请检查 VC++ 运行库及 GPU 日志中的 PATH、CUDA_PATH 和 wheel 版本。",
    "out_of_memory": "显存不足。尝试 basic 档、降低并发、释放显存或改用 CPU。",
    "devices_hidden": "CUDA_VISIBLE_DEVICES 隐藏了 CUDA 设备。请检查宿主变量或 settings.json。",
    "version_mismatch": "torch、torchvision 或 CUDA 构建与版本矩阵不匹配。请使用 --repair 准备锁定的 CUDA wheel。",
}


def version_tuple(value: str) -> tuple[int, ...]:
    return tuple(int(part) for part in value.split("."))


def issue(report: dict, code: str, detail: str = "") -> None:
    if not any(item["code"] == code and item["detail"] == detail for item in report["errors"]):
        report["errors"].append({"code": code, "message": MESSAGES[code], "detail": detail})


def classify(message: str) -> str:
    text = message.lower()
    if "out of memory" in text or "cuda_error_out_of_memory" in text:
        return "out_of_memory"
    if "driver" in text and any(s in text for s in ("too old", "insufficient", "unsupported", "mismatch")):
        return "driver_incompatible"
    if "found no nvidia driver" in text:
        return "no_driver"
    if any(s in text for s in ("winerror 126", "winerror 127", "winerror 1114", ".dll", "dll load failed")):
        return "dll_missing"
    return "init_failed"


def driver_api() -> dict:
    """System32 nvcuda remains usable on installations that omit nvidia-smi."""
    if os.name != "nt":
        return {}
    try:
        dll = ctypes.WinDLL(str(Path(os.environ["SystemRoot"]) / "System32" / "nvcuda.dll"))
    except OSError as exc:
        return {"dll": False, "detail": str(exc)}
    code = dll.cuInit(0)
    count = ctypes.c_int()
    api = ctypes.c_int()
    dll.cuDriverGetVersion(ctypes.byref(api))
    if code == 0:
        code = dll.cuDeviceGetCount(ctypes.byref(count))
    return {"dll": True, "result": code, "device_count": count.value, "api_version": api.value}


def nvidia_adapter_present() -> bool:
    if os.name != "nt":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Enum\PCI") as pci:
            for i in range(winreg.QueryInfoKey(pci)[0]):
                key = winreg.EnumKey(pci, i).upper()
                if key.startswith("VEN_10DE&"):
                    with winreg.OpenKey(pci, key) as device:
                        for j in range(winreg.QueryInfoKey(device)[0]):
                            with winreg.OpenKey(device, winreg.EnumKey(device, j)) as instance:
                                try:
                                    if winreg.QueryValueEx(instance, "ClassGUID")[0].lower() == "{4d36e968-e325-11ce-bfc1-08002be10318}":
                                        return True
                                except FileNotFoundError:
                                    continue
    except OSError:
        pass
    return False


def inventory(env: dict) -> dict:
    report = {
        "nvidia_smi": False, "driver_version": None, "gpu_count": 0, "gpus": [],
        "torch_version": None, "torchvision_version": None, "torch_cuda_build": None,
        "torch_cuda_is_available": None, "cuda_available": False, "device_count": 0,
        "devices": [], "errors": [],
        "environment": {key: env.get(key) for key in ("CUDA_VISIBLE_DEVICES", "CUDA_PATH", "CUDA_CACHE_PATH", "PATH")},
    }
    smi = shutil.which("nvidia-smi.exe", path=env.get("PATH")) if os.name == "nt" else shutil.which("nvidia-smi")
    report["nvidia_smi"] = bool(smi)
    if smi:
        for fields in ("index,name,driver_version,memory.total,memory.free,compute_cap",
                       "index,name,driver_version,memory.total,memory.free"):
            try:
                proc = subprocess.run(
                    [smi, f"--query-gpu={fields}", "--format=csv,noheader,nounits"],
                    env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=12,
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                report["nvidia_smi_error"] = str(exc)
                break
            if proc.returncode:
                report["nvidia_smi_error"] = (proc.stderr or proc.stdout).strip()
                continue
            for row in csv.reader(proc.stdout.splitlines(), skipinitialspace=True):
                if len(row) != len(fields.split(",")) or not row[0].isdigit():
                    continue
                index, name, driver, total, free, *capability = row
                report["gpus"].append({
                    "index": int(index), "name": name, "driver_version": driver,
                    "memory_mib": int(total) if total.isdigit() else None,
                    "free_mib": int(free) if free.isdigit() else None,
                    "capability": capability[0] if capability else None,
                })
            break
    report["gpu_count"] = len(report["gpus"])
    if report["gpus"]:
        driver = report["gpus"][0]["driver_version"]
        report["driver_version"] = driver
        if driver.replace(".", "").isdigit() and version_tuple(driver) < version_tuple(MATRIX["minimum_driver"]):
            issue(report, "driver_incompatible", driver)
    else:
        api = driver_api()
        report["driver_api"] = api
        report["gpu_count"] = api.get("device_count", 0)
        if not report["gpu_count"]:
            if not nvidia_adapter_present():
                issue(report, "no_gpu")
            elif not api.get("dll"):
                issue(report, "no_driver", api.get("detail", ""))
            elif api.get("result") in (35, 803, 804):
                issue(report, "driver_incompatible", str(api))
            elif api.get("result") != 100:
                issue(report, "init_failed", str(api))
            else:
                issue(report, "no_gpu", str(api))
    mask = env.get("CUDA_VISIBLE_DEVICES")
    if mask is not None and mask.strip() in ("", "-1"):
        issue(report, "devices_hidden", repr(mask))
    return report


def torch_probe() -> dict:
    report = {
        "torch_version": None, "torchvision_version": None, "torch_cuda_build": None,
        "torch_cuda_is_available": None, "cuda_available": False, "device_count": 0,
        "devices": [], "errors": [],
    }
    for name in ("torch", "torchvision"):
        try:
            report[f"{name}_version"] = metadata.version(name)
        except metadata.PackageNotFoundError:
            pass
    if report["torch_version"] is None:
        issue(report, "torch_missing")
        return report
    try:
        import torch

        report["torch_cuda_build"] = torch.version.cuda
        report["torch_cuda_is_available"] = torch.cuda.is_available()
        report["device_count"] = torch.cuda.device_count()
        if torch.version.cuda is None:
            issue(report, "torch_cpu")
            return report
        if report["torch_cuda_is_available"]:
            for index in range(report["device_count"]):
                target = f"cuda:{index}"
                properties = torch.cuda.get_device_properties(index)
                device = {"index": index, "name": properties.name,
                          "memory_mib": properties.total_memory // (1024 ** 2),
                          "capability": list(torch.cuda.get_device_capability(index)),
                          "tensor_ok": False}
                report["devices"].append(device)
                try:
                    tensor = torch.arange(4, dtype=torch.float32, device=target)
                    result = (tensor * tensor).sum().item()
                    torch.cuda.synchronize(index)
                    device["tensor_ok"] = result == 14
                    if not device["tensor_ok"]:
                        issue(report, "init_failed", f"{target}: expected 14, got {result}")
                except Exception as exc:
                    issue(report, classify(str(exc)), f"{target}: {exc}")
        else:
            mask = os.environ.get("CUDA_VISIBLE_DEVICES")
            if mask is not None:
                issue(report, "devices_hidden", f"torch sees zero devices with CUDA_VISIBLE_DEVICES={mask!r}")
            try:
                torch.cuda.init()
            except Exception as exc:
                issue(report, classify(str(exc)), str(exc))
    except Exception as exc:
        issue(report, classify(str(exc)), str(exc))
        return report
    try:
        import torchvision

        vision_cuda = torchvision.extension._check_cuda_version()
        major, minor = map(int, MATRIX["torch_cuda_build"].split("."))
        expected_vision = major * 1000 + minor * 10
        if vision_cuda != expected_vision:
            issue(report, "version_mismatch", f"torchvision CUDA={vision_cuda}, expected={expected_vision}")
    except Exception as exc:
        code = "dll_missing" if classify(str(exc)) == "dll_missing" else "version_mismatch"
        issue(report, code, str(exc))
    tag = MATRIX["wheel_tag"]
    if (report["torch_version"] != f"{MATRIX['torch']}+{tag}"
            or report["torchvision_version"] != f"{MATRIX['torchvision']}+{tag}"
            or report["torch_cuda_build"] != MATRIX["torch_cuda_build"]):
        issue(report, "version_mismatch")
    report["cuda_available"] = (
        bool(report["devices"]) and all(dev["tensor_ok"] for dev in report["devices"]) and not report["errors"]
    )
    return report


def check(env: dict, exe: Path | None = None, report: dict | None = None) -> dict:
    report = inventory(env) if report is None else report
    if exe and exe.is_file():
        try:
            proc = subprocess.run(
                [str(exe), "-B", str(APP / "gpu_info.py"), "--torch-worker"],
                env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
            )
            if proc.returncode:
                raise RuntimeError(f"torch probe exit {proc.returncode}: {proc.stderr}")
            result = json.loads(proc.stdout)
            report["errors"].extend(result.pop("errors"))
            report.update(result)
            if proc.stderr:
                report["torch_stderr"] = proc.stderr
            if report["cuda_available"]:
                report["errors"] = [e for e in report["errors"] if e["code"] not in {"init_failed", "no_gpu", "no_driver"}]
                report["cuda_available"] = not report["errors"]
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
            issue(report, classify(str(exc)), str(exc))
    else:
        issue(report, "torch_missing")
    with (LOGS / "gpu-check.jsonl").open("a", encoding="utf-8") as log:
        from datetime import datetime

        log.write(json.dumps({"time": datetime.now().astimezone().isoformat(), **report}, ensure_ascii=False) + "\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--torch-worker", action="store_true", required=True)
    parser.parse_args()
    print(json.dumps(torch_probe(), ensure_ascii=True))
