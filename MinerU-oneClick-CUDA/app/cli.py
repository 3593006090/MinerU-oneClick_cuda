"""命令行转发器 —— 让 pip 安装出来的 MinerU 命令在便携包里稳定可用。

为什么不用 ``runtime/python/Scripts/*.exe``：pip 生成的命令行外壳会把安装时的
*python.exe 绝对路径* 写进自身，整包换个盘符/目录后就会失效。这里改为显式调用
包内解释器 + 模块入口，天然可搬移。

GPU 版多一件事：调用前把当前的设备/后端结论讲清楚。用户看到的是
"CUDA 模式"还是"通用模式"，直接决定他该用哪个档位、以及显存不够时该找谁。
"""

from __future__ import annotations

import importlib
import sys

import env_setup
import gpu
import pkg_info

# 命令名 -> (模块, 可调用对象)。与 wheel 的 entry_points.txt 一一对应。
COMMANDS: dict[str, tuple[str, str]] = {
    "mineru": ("mineru.cli.main", "main"),
    "mineru-kit": ("mineru.kit.main", "main"),
    "mineru-api": ("mineru.kit.commands.api_server", "main"),
    "mineru-models-download": ("mineru.kit.commands.models", "download_main"),
    "mineru-openai-server": ("mineru.kit.commands.vlm_server", "main"),
    "mineru-router": ("mineru.kit.router.cli", "main"),
    "mineru-webui": ("mineru.kit.commands.webui", "main"),
}


def _print_commands() -> None:
    print("可用命令：")
    for name in COMMANDS:
        print(f"  {name}")


def _warn_if_cuda_unavailable() -> None:
    """CUDA 模式但 torch 用不了时，提前说清楚，别让用户对着原生库报错猜。"""
    if gpu.detect().profile != "cuda":
        return
    status = gpu.torch_status(env_setup.PYTHON_EXE)
    if status and not status.get("error") and status.get("cuda"):
        return
    reason = (status or {}).get("error") or f"torch {(status or {}).get('version') or '未安装'} 无法使用 CUDA"
    print(
        "[警告] 当前部署模式为 CUDA，但 " + reason + "\n"
        "        standard / advanced 档会尝试加载 VLM，可能直接失败。\n"
        "        建议：改用 --tier basic；或跑 启动MinerU_gpu.bat 菜单 [7] 诊断、[5] 补齐。",
        file=sys.stderr,
    )


def _warn_if_vlm_unavailable(name: str, args: list[str]) -> None:
    """命令行直接调用时，也把「中文路径 + llama.cpp」的问题讲清楚。

    CUDA + LMDeploy 路线不受这条限制（权重由 Python 侧读取），所以只有回退到
    llama.cpp 时才提示 —— 判断统一交给 env_setup.vlm_path_blocker()。
    """
    if name not in ("mineru-kit", "mineru") or "parse" not in args:
        return
    tier = "standard"
    if "--tier" in args:
        index = args.index("--tier")
        if index + 1 < len(args):
            tier = args[index + 1]
    if tier not in env_setup.VLM_TIERS:
        return
    blocker = env_setup.vlm_path_blocker()
    if blocker:
        print(
            f"[警告] 档位 '{tier}' 需要的版面 VLM 无法加载：\n        {blocker}",
            file=sys.stderr,
        )


def main() -> int:
    env_setup.apply_env()

    argv = sys.argv[1:]
    if not argv or argv[0] in ("-h", "--help", "--list", "list"):
        _print_commands()
        return 0

    name, rest = argv[0], argv[1:]
    target = COMMANDS.get(name)
    if target is None:
        print(f"[错误] 未知命令：{name}", file=sys.stderr)
        _print_commands()
        return 2

    _warn_if_cuda_unavailable()
    _warn_if_vlm_unavailable(name, rest)

    module_name, attr = target
    module = importlib.import_module(module_name)
    # Typer/Click 从 sys.argv 取参数，这里还原成官方入口看到的样子
    sys.argv = [name, *rest]
    result = getattr(module, attr)()
    return result if isinstance(result, int) else 0


if __name__ == "__main__":
    sys.exit(main())
