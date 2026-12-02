"""MinerU GPU 版的环境隔离。

沿用便携包的单点定义思路：所有环境变量只在这里出现一次，
launcher / bootstrap / cli / app/bin 下的批处理外壳都从这里取，避免多处漂移。

与 CPU 版的差别只有两处：

1. 多了 CUDA 相关缓存的重定向（``CUDA_CACHE_PATH`` / ``TORCH_HOME`` 等）。
   CUDA 的 JIT 缓存默认写到 ``%APPDATA%\\NVIDIA\\ComputeCache``，不重定向的话
   "零足迹"就被打破了；而这类缓存恰恰是第二次启动变快的原因，不能直接关掉。
2. 多了 MinerU 的后端选择变量（``MINERU_MODEL_SMALL_BACKEND`` /
   ``MINERU_MODEL_VLM_ENGINE``）。这些变量名来自上游 4.x，不是本包自创，
   具体取值由 ``gpu.backend_env()`` 按当前设备决定。
"""

from __future__ import annotations

import importlib.util
import os
import socket
import sys
from pathlib import Path

import gpu

# 包根目录（本文件位于 <包根>/app/ 下）
ROOT: Path = Path(__file__).resolve().parent.parent
PYTHON_DIR: Path = ROOT / "runtime" / "python"
PYTHON_EXE: Path = PYTHON_DIR / "python.exe"
DATA_DIR: Path = ROOT / "data"
MODELS_DIR: Path = DATA_DIR / "models"
OUTPUT_DIR: Path = ROOT / "output"

# 包内需要存在的可写目录：(相对 data 的路径, 用途)
DATA_SUBDIRS: tuple[tuple[str, str], ...] = (
    ("temp", "临时文件（TEMP/TMP）"),
    ("logs", "MinerU 运行日志"),
    ("models", "模型权重"),
    ("hf-cache", "HuggingFace 缓存"),
    ("ms-cache", "ModelScope 缓存"),
    ("gradio", "WebUI 临时产物"),
    ("appdata", "隔离的 %APPDATA%"),
    ("localappdata", "隔离的 %LOCALAPPDATA%"),
    # Intel/NVIDIA 驱动的 shader 缓存会写到 %LOCALAPPDATA% 的兄弟目录 LocalLow，
    # 我们重定向了 LOCALAPPDATA，所以它也会落在包内（体积很小）。
    ("LocalLow", "GPU 驱动 shader 缓存"),
    # ---- GPU 版新增 ----
    ("torch-cache", "PyTorch hub / 编译缓存（TORCH_HOME）"),
    ("cuda-cache", "CUDA JIT 缓存（CUDA_CACHE_PATH），二次启动变快靠它"),
    ("numba-cache", "LMDeploy / numba 的编译缓存"),
)

# 依赖版面 VLM（llama.cpp）的档位；这些档位要求「模型文件能被原生库以窄字符路径打开」，
# 而 llama.cpp 的 Windows 构建做不到这点 —— 只要包路径含非 ASCII 字符就会在
# Engine 构造阶段抛 RuntimeError: No mapping for the Unicode character exists in the
# target multi-byte code page.（已实测：中文路径必现，ASCII + 空格正常。）
VLM_TIERS: tuple[str, ...] = ("flash", "standard", "advanced")


def has_module(name: str) -> bool:
    """包内是否装了某个模块（不 import，只查 spec，首启阶段也能安全调用）。

    刚 pip 装完的包在同一 site-packages 里，但导入系统可能还缓存着"目录里没有它"
    的旧结论；查不到时清一次缓存再查，避免"刚装好却判定未装"。
    """
    try:
        if importlib.util.find_spec(name) is not None:
            return True
        importlib.invalidate_caches()
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def vlm_engine() -> str:
    """当前 VLM 引擎：lmdeploy（CUDA）或 llama-cpp（回退）。

    上游的规则是「显式指定的后端缺依赖就报错，不会静默改用另一种」，
    所以这里必须先看依赖再决定传什么，不能一律写 lmdeploy。
    """
    if gpu.detect().profile == "cuda" and has_module("lmdeploy"):
        return "lmdeploy"
    return "llama-cpp"


def path_is_ascii() -> bool:
    """整包路径（含盘符、各级目录名）是否全部为 ASCII 字符。"""
    return str(ROOT).isascii()


def vlm_path_blocker() -> str | None:
    """包路径不可用于当前 VLM 引擎时返回说明文本；可用则返回 None。

    CUDA + LMDeploy 这条路上，权重是 Python 侧用 safetensors/torch 直接读的，
    不经过原生库的窄字符 API，因此中文路径可以正常工作 —— 这是 GPU 版相对
    CPU 版（llama.cpp）的一个实际好处。只有回退到 llama.cpp 时才拦。
    """
    if vlm_engine() == "lmdeploy":
        return None
    if path_is_ascii():
        return None
    return (
        "整包路径含有非英文字符，而当前 VLM 引擎是 llama.cpp（原生库不支持非 ASCII "
        "模型路径），standard / advanced / flash 档位无法加载模型。\n"
        f"    当前路径：{ROOT}\n"
        "    解决办法：① 把这个 MinerU 文件夹整体移到纯英文路径（如 D:\\Tools\\MinerU）；"
        "或 ② 装好 CUDA 栈改用 LMDeploy 引擎（菜单 [7] 可诊断）。\n"
        "    basic 档不受影响，中文路径下可以正常使用。"
    )


def ensure_dirs() -> None:
    """确保包内所有可写目录存在（拷贝到新机器后也自愈）。"""
    for name, _desc in DATA_SUBDIRS:
        (DATA_DIR / name).mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def build_env() -> dict[str, str]:
    """返回用于启动 MinerU 子进程的完整环境变量。"""
    ensure_dirs()
    env = os.environ.copy()

    # 顺序即优先级，app/bin 必须排在 Scripts 前面：
    # pip 生成的 Scripts\*.exe 把安装时的 python.exe 绝对路径写进了自身，
    # 整包换目录后就会失效；app/bin 下的外壳走的是相对路径，搬移后依然可用。
    path_parts = [str(ROOT / "app" / "bin"), str(PYTHON_DIR), str(PYTHON_DIR / "Scripts")]
    env["PATH"] = os.pathsep.join(path_parts + [env.get("PATH", "")])

    device = gpu.detect()
    env.update(
        {
            # ---- MinerU 自身 ----
            "MINERU_HOME": str(DATA_DIR),
            "MINERU_MODEL_SOURCE": "modelscope",
            "MINERU_LANG": "zh",
            # ---- Python 运行时 ----
            "PYTHONUTF8": "1",
            "PYTHONIOENCODING": "utf-8",
            "PYTHONNOUSERSITE": "1",  # 不加载宿主机用户 site-packages
            "PYTHONDONTWRITEBYTECODE": "1",  # 不在包内生成新的 __pycache__
            # ---- 零足迹：临时目录与缓存全部包内化 ----
            "TEMP": str(DATA_DIR / "temp"),
            "TMP": str(DATA_DIR / "temp"),
            "HF_HOME": str(DATA_DIR / "hf-cache"),
            "HUGGINGFACE_HUB_CACHE": str(DATA_DIR / "hf-cache" / "hub"),
            "MODELSCOPE_CACHE": str(DATA_DIR / "ms-cache"),
            "GRADIO_TEMP_DIR": str(DATA_DIR / "gradio"),
            "APPDATA": str(DATA_DIR / "appdata"),
            "LOCALAPPDATA": str(DATA_DIR / "localappdata"),
            # ---- GPU 版新增：CUDA / Torch 缓存也留在包内 ----
            "CUDA_CACHE_PATH": str(DATA_DIR / "cuda-cache"),
            "TORCH_HOME": str(DATA_DIR / "torch-cache"),
            "TORCHINDUCTOR_CACHE_DIR": str(DATA_DIR / "torch-cache" / "inductor"),
            "NUMBA_CACHE_DIR": str(DATA_DIR / "numba-cache"),
            "XDG_CACHE_HOME": str(DATA_DIR / "torch-cache" / "xdg"),
            # ---- 关闭遥测 ----
            "GRADIO_ANALYTICS_ENABLED": "False",
            "HF_HUB_DISABLE_TELEMETRY": "1",
            "MODELSCOPE_TELEMETRY": "off",
            "DO_NOT_TRACK": "1",
            # ---- 关闭 transformers 5.x 的「云端融合算子」下载 ----
            # transformers 5.x 给 nn.SiLU / nn.GELU 这类层挂了 use_kernel_forward_from_hub，
            # 推理时会去 huggingface.co 取 kernels-community/activation 的融合算子。取之前
            # 要调 get_organization_overview 验证发布方是否可信，而国内网络（含代理返回 502）
            # 打不通这个接口 —— 上游只 catch 了 FileNotFoundError / AssertionError，没 catch
            # 这个 ValueError，于是整个解析被一行网络状态直接打断。
            #
            # 本包所有模型都是本地目录直读，不依赖任何 HF 在线资源；关掉后走纯 torch 实现，
            # 代价是少了几个融合算子（通常一两成速度），换来解析结果不再受网络状况左右。
            # 换一台能直连 HF 的机器时，把这个值改成 1 即可恢复。
            "USE_HUB_KERNELS": "0",
        }
    )

    # 后端选择：cuda -> torch + lmdeploy；generic -> ONNX 自动选 GPU
    backend = gpu.backend_env(device, has_lmdeploy=has_module("lmdeploy"))
    env.update(backend)

    # 宿主机注入的这些变量会污染便携解释器，必须清掉。
    # MINERU_MODEL_* 也一并清：否则宿主机设过 CPU 版配置，会把本包的 GPU 选择顶掉。
    for key in ("PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP"):
        env.pop(key, None)
    for key in ("MINERU_MODEL_SMALL_BACKEND", "MINERU_MODEL_VLM_ENGINE", "MINERU_MODEL_ONNX_DEVICE"):
        if key not in backend:
            env.pop(key, None)
    return env


def apply_env() -> dict[str, str]:
    """写入当前进程并返回环境副本（供 import mineru 之前调用）。"""
    env = build_env()
    os.environ.update(env)
    return env


def apply_safe_stdio() -> None:
    """控制台按 UTF-8 输出中文，避免 GBK 乱码/报错。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except Exception:  # noqa: BLE001
            pass


def find_free_port(start: int = 7860, limit: int = 60) -> int:
    """从 start 起找一个空闲的本机端口。"""
    for port in range(start, start + limit):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    return start
