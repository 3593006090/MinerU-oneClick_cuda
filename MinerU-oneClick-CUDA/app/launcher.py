"""Interactive portable launcher plus automation and drag-and-drop entry point."""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import socket
import subprocess
import sys
import time
import traceback
from pathlib import Path

import bootstrap
import env_setup as env
import gpu_info
import pkg_info
from uikit import out


def tier_for_path(tier: str) -> str:
    if len(str(env.ROOT)) >= 100:
        out(f"包路径较长，建议移到较短的目录以减少原生库和 Windows 路径限制。{env.ROOT}")
    if tier in ("standard", "advanced") and not str(env.ROOT).isascii():
        out(f"包路径含非 ASCII 字符，原生 VLM 可能无法打开模型文件。当前改用 basic，请将包移至较短的英文路径以启用 {tier}。")
        return "basic"
    return tier


def diagnostic(values: dict, mode: str, tier: str) -> int:
    version = pkg_info.target_version()
    cuda = "cuda-full" if values.get("full") else "cuda"
    exe = pkg_info.profile_python(cuda, version)
    report = gpu_info.check(env.build_env(values, cuda, exe), exe)
    profile = cuda if mode == "cuda" or (mode == "auto" and report["cuda_available"]) else "cpu"
    runtime = pkg_info.profile_python(profile, version)
    model_ready = runtime.is_file() and pkg_info.model_step(runtime, profile, tier, values)
    deps_ready = runtime.is_file() and bootstrap.validate(runtime, env.build_env(values, profile, runtime), profile)
    backend_ready = deps_ready and (profile == "cpu" or report["cuda_available"])
    banner(mode, profile if backend_ready else None, report, model_ready)
    out(json.dumps(report, indent=2, ensure_ascii=False))
    if mode == "cuda" and not report["cuda_available"]:
        return 3
    return 0 if deps_ready and model_ready else 1


def banner(mode: str, profile: str | None, report: dict | None, ready: bool | None) -> None:
    if report is None:
        report = gpu_info.inventory(env.build_env())
    devices = report["gpus"] or report["devices"]
    names = ", ".join(f"{d['name']} / {d['memory_mib'] or '?'} MiB" for d in devices)
    backend = {
        "cuda": "Torch / CUDA 小模型，VLM 档使用 llama.cpp",
        "cuda-full": "Torch / CUDA 小模型，VLM 档使用 LMDeploy",
        "cpu": "ONNX / CPU 小模型，VLM 档使用 llama.cpp CPU",
    }
    cuda = "可用" if report["cuda_available"] else ("未运行 Torch 自检" if report["torch_cuda_is_available"] is None else "不可用")
    model_state = {True: "完整", False: "缺失或校验失败", None: "未检查"}
    out(f"\nMinerU CUDA Portable {pkg_info.target_version()}")
    out(f"设备模式 {mode}    GPU {names or '未识别'}    驱动 {report['driver_version'] or '未知'}")
    out(f"PyTorch {report['torch_version'] or '未检测'}    Torch CUDA {report['torch_cuda_build'] or '无'}    CUDA {cuda}")
    out(f"实际运行后端 {backend.get(profile, '未就绪')}    模型 {model_state[ready]}")
    out(f"CUDA_VISIBLE_DEVICES {report['environment']['CUDA_VISIBLE_DEVICES']!r}")


def show_ready(mode: str, values: dict, tier: str, **options):
    profile, exe, report, ready = bootstrap.prepare(mode, tier, values, **options)
    banner(mode, profile, report, ready)
    return profile, exe


def invoke(exe: Path, profile: str, values: dict, args: list[str]) -> int:
    log = env.LOGS / f"mineru-{time.time_ns()}.log"
    code = env.run_logged(pkg_info.cli_args(exe, *args), env.build_env(values, profile, exe), log, cwd=Path.cwd())
    if code not in (0, 130):
        with log.open(encoding="utf-8") as stream:
            from collections import deque

            tail = "".join(deque(stream, maxlen=60))
        reason = gpu_info.classify(tail)
        if reason != "init_failed":
            out(gpu_info.MESSAGES[reason])
        out(f"命令退出码 {code}。日志 {log}")
    return code


def parse_paths(paths: list[str], mode: str, values: dict, tier: str, output: Path, fmt: str) -> int:
    if not paths:
        raise ValueError("请提供至少一个输入文件或目录。")
    sources = [Path(path).expanduser().resolve(strict=True) for path in paths]
    profile, exe = show_ready(mode, values, tier)
    return invoke(exe, profile, values, ["mineru-kit", "parse", *map(str, sources),
                                        "-o", str(output), "--tier", tier, "-f", fmt])


def choose_port() -> int:
    for port in range(7860, 7920):
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                sock.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError("本机 7860–7919 端口已占用。")


def webui(mode: str, values: dict, tier: str, port: int | None) -> int:
    profile, exe = show_ready(mode, values, tier)
    port = port or choose_port()
    out(f"在浏览器打开 http://127.0.0.1:{port}，按 Ctrl+C 停止 WebUI。", flush=True)
    return invoke(exe, profile, values, ["mineru-kit", "webui", "--server-name", "127.0.0.1",
                                        "--server-port", str(port), "--tier", tier,
                                        "--output-dir", str(env.OUTPUT)])


def run_command(args: list[str], mode: str, values: dict, default: str) -> int:
    if not args or args[0] not in pkg_info.COMMANDS:
        raise ValueError("请在 --run 后使用一个已登记的 MinerU 命令。")
    name, *rest = args
    operation = rest[0] if name in ("mineru", "mineru-kit") and rest else ""
    tier_flag = next((i for i, arg in enumerate(rest) if arg == "--tier" or arg.startswith("--tier=")), None)
    tier = default
    if tier_flag is not None:
        arg = rest[tier_flag]
        candidate = arg.partition("=")[2] if "=" in arg else next(iter(rest[tier_flag + 1:]), "")
        if candidate in env.TIERS:
            tier = tier_for_path(candidate)
            if tier != candidate:
                if "=" in arg:
                    rest[tier_flag] = f"--tier={tier}"
                else:
                    rest[tier_flag + 1] = tier
    uses_tier = operation in ("parse", "webui", "api-server") or name in ("mineru-webui", "mineru-api")
    need_models = uses_tier and not any(a in ("--help", "-h") for a in rest)
    if need_models and tier_flag is None:
        rest += ["--tier", tier]
    if need_models and any(a == "--api-url" or a.startswith("--api-url=") for a in rest):
        need_models = False
    profile, exe = show_ready(mode, values, tier, need_models=need_models)
    return invoke(exe, profile, values, [name, *rest])


def ask(prompt: str, default: str = "") -> str:
    try:
        return input(prompt).strip() or default
    except EOFError:
        return default


def record_error(exc: BaseException) -> None:
    env.LOGS.mkdir(parents=True, exist_ok=True)
    with (env.LOGS / "launcher-errors.log").open("a", encoding="utf-8") as log:
        traceback.print_exception(exc, file=log)
    out(f"[错误] {exc}。日志目录 {env.LOGS}", file=sys.stderr)


def interactive(mode: str, values: dict, tier: str) -> int:
    try:
        show_ready(mode, values, tier)
    except (RuntimeError, OSError, ValueError) as exc:
        record_error(exc)
        if mode == "cuda":
            return 3
    while True:
        out(f"\n设备模式 {mode}，档位 {tier}")
        out("[1] 启动 WebUI\n[2] 解析文件\n[3] 打开 MinerU 命令行\n[4] CUDA / 环境自检\n"
            "[5] 检查并补齐依赖、模型和 CUDA\n[6] 切换 auto / cuda / cpu 模式\n[7] 升级 MinerU\n[0] 退出")
        choice = ask("请选择 ", "0")
        try:
            match choice:
                case "0":
                    return 0
                case "1":
                    webui(mode, values, tier, None)
                case "2":
                    paths = []
                    while path := ask("输入或拖入一个路径，直接回车开始解析 "):
                        paths.append(path.strip('"'))
                    if paths:
                        fmt = ask("输出格式 markdown / zip / middle_json ", "markdown")
                        if fmt not in ("markdown", "zip", "middle_json"):
                            raise ValueError("输出格式无效。")
                        parse_paths(paths, mode, values, tier, env.OUTPUT, fmt)
                case "3":
                    child = env.build_env(values)
                    child["MINERU_PORTABLE_DEVICE"] = mode
                    out("可用命令 " + ", ".join(pkg_info.COMMANDS) + "。输入 exit 返回。")
                    subprocess.call([str(Path(os.environ["SystemRoot"]) / "System32" / "cmd.exe"), "/d", "/k"],
                                    env=child, cwd=env.ROOT)
                case "4":
                    out("正在检查 CUDA、依赖和模型，请稍候…", flush=True)
                    try:
                        code = diagnostic(values, mode, tier)
                        out("自检通过。" if code == 0 else f"自检发现问题（退出码 {code}）。日志目录 {env.LOGS}")
                    except KeyboardInterrupt:
                        out("已取消自检。")
                    except Exception as exc:
                        record_error(exc)
                    if sys.stdin.isatty():
                        ask("按回车返回菜单…")
                case "5":
                    selected = ask("要补齐的档位 basic / standard ", tier)
                    if selected not in env.TIERS:
                        raise ValueError("档位无效。")
                    tier = tier_for_path(selected)
                    show_ready(mode, values, tier, repair=True)
                case "6":
                    selected = ask("设备模式 auto / cuda / cpu ", mode)
                    if selected not in env.MODES:
                        raise ValueError("设备模式无效。")
                    values["device"] = mode = selected
                    env.save_json(env.SETTINGS, values)
                    diagnostic(values, mode, tier)
                case "7":
                    target = ask(f"输入 MinerU 4.x.y 版本（当前 {pkg_info.target_version()}，回车取消） ")
                    if target:
                        upgrade(target, mode, values, tier)
                case _:
                    out("请选择 0–7。")
        except (RuntimeError, OSError, ValueError) as exc:
            record_error(exc)


def upgrade(target: str, mode: str, values: dict, tier: str) -> None:
    if not pkg_info.VERSION_PATTERN.fullmatch(target):
        raise ValueError("请指定已发布的 4.x.y 正式版本。")
    if target == pkg_info.target_version():
        show_ready(mode, values, tier, repair=True)
    else:
        show_ready(mode, values, tier, upgrade=target)
    out(f"MinerU {target} 环境、模型与样本文档检查完成。")


def main(argv: list[str] | None = None) -> int:
    env.utf8_console()
    parser = argparse.ArgumentParser(description="MinerU CUDA 便携启动器")
    parser.add_argument("--device", choices=env.MODES)
    parser.add_argument("--tier", choices=env.TIERS)
    parser.add_argument("--output", type=Path, default=env.OUTPUT)
    parser.add_argument("--format", choices=("markdown", "zip", "middle_json"), default="markdown")
    parser.add_argument("--port", type=int, choices=range(1, 65536), metavar="PORT")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--check", action="store_true")
    actions.add_argument("--repair", action="store_true")
    actions.add_argument("--webui", action="store_true")
    actions.add_argument("--upgrade", metavar="4.x.y")
    actions.add_argument("--run", nargs=argparse.REMAINDER, metavar="COMMAND")
    parser.add_argument("paths", nargs="*")
    args = parser.parse_args(argv)
    try:
        values = env.settings()
        env.build_env(values)
        mode = args.device or os.environ.get("MINERU_PORTABLE_DEVICE") or values["device"]
        if mode not in env.MODES:
            raise ValueError("无效的 MINERU_PORTABLE_DEVICE。")
        if values.get("cuda_visible_devices") is not None:
            out(f"配置覆盖 CUDA_VISIBLE_DEVICES 为 {values['cuda_visible_devices']!r}")
        tier = tier_for_path(args.tier or values["tier"])
        ctypes.windll.kernel32.SetConsoleTitleW(f"MinerU CUDA Portable {pkg_info.target_version()}")
        if args.run is not None:
            return run_command(args.run, mode, values, tier)
        if args.check:
            return diagnostic(values, mode, tier)
        if args.repair:
            show_ready(mode, values, tier, repair=True)
            return 0
        if args.upgrade:
            upgrade(args.upgrade, mode, values, tier)
            return 0
        if args.webui:
            return webui(mode, values, tier, args.port)
        if args.paths:
            return parse_paths(args.paths, mode, values, tier, args.output.resolve(), args.format)
        return interactive(mode, values, tier)
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as exc:
        record_error(exc)
        return 3 if args.device == "cuda" or locals().get("mode") == "cuda" else 1
    except KeyboardInterrupt:
        out("已中断。")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
