"""GPU / CUDA 探测与验证 —— 这一层只描述硬件，不配置任何东西。

为什么单独一层
    「有没有 NVIDIA 卡」「驱动支持的 CUDA 上限」「torch 到底能不能用 GPU」
    是三件不同的事，而且判断时机不同：前两件在装依赖之前就要知道（决定装不装
    2.5 GB 的 CUDA 栈），第三件只能装完再验。把它们收在一个模块里，
    env_setup / bootstrap / launcher 都从这里取结论，避免三处各写一份。

约束
    本模块只依赖标准库，且不 import env_setup（env_setup 会反过来 import 本模块）。
    这样它既能被启动器调用，也能被 `python app\\gpu.py --report` 单独运行，
    在依赖还没装好的首启阶段同样可用。

设备档位（profile）
    cuda     有 NVIDIA 驱动 + 可用显卡 -> 小模型走 Torch(CUDA)，VLM 走 LMDeploy(CUDA)
    generic  没有可用 NVIDIA -> 退回基础包路线（ONNX DirectML + llama.cpp）
    选择结果写到 ``data/.gpu_profile``：装过一次 2.5 GB 的 CUDA 栈之后，
    后续启动不必重复探测，也保证"装了什么就用什么"，不会因为偶发的探测失败
    而在两套依赖之间来回横跳。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path

ROOT: Path = Path(__file__).resolve().parent.parent
DATA_DIR: Path = ROOT / "data"
PROFILE_FILE: Path = DATA_DIR / ".gpu_profile"

PROFILES: tuple[str, ...] = ("cuda", "generic")

# 显存门槛：官方 ONNX 自动选型要求独显 ≥ 6 GB 才直选 GPU；
# Torch 路径没有这条硬性规则，但 VLM 在 4 bit/8 bit 下也要 4 GB 上下，
# 低于 6 GB 时给出明确警告而不是假装没事。
VRAM_COMFORT_MB = 6144

# 驱动支持的 CUDA 上限 -> PyTorch 官方 wheel 源。
# 只做向下映射，不猜未来版本：cu128 的 wheel 在更新的驱动上照常可用，
# 所以 >= 12.8 一律映射到 cu128，而不是去猜 cu130 是否存在。
_TORCH_INDEX_TABLE: tuple[tuple[tuple[int, int], str], ...] = (
    ((12, 8), "cu128"),
    ((12, 6), "cu126"),
    ((12, 4), "cu124"),
    ((12, 1), "cu121"),
    ((11, 8), "cu118"),
)
DEFAULT_TORCH_INDEX = "https://download.pytorch.org/whl/cu128"


# --------------------------------------------------------------------------
# 进程工具
# --------------------------------------------------------------------------
def _flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _run(cmd: list[str], timeout: int = 30) -> tuple[int, str]:
    """跑一个命令并合并 stdout/stderr；任何异常都折算成 (-1, 说明)。"""
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=_flags(),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return -1, f"{type(exc).__name__}: {exc}"
    return proc.returncode, f"{proc.stdout or ''}\n{proc.stderr or ''}"


# --------------------------------------------------------------------------
# nvidia-smi
# --------------------------------------------------------------------------
def nvidia_smi() -> tuple[tuple[str, ...], tuple[int, ...], str | None, tuple[int, int] | None]:
    """返回 (显卡名, 各自显存 MB, 驱动版本, 驱动支持的 CUDA 上限)。

    只问 nvidia-smi：它是驱动自带的，装依赖之前就存在，而且它报的
    "CUDA Version" 就是这块驱动实际能跑的上限——比读注册表或猜版本可靠。
    """
    exe = shutil.which("nvidia-smi")
    if not exe:
        return (), (), None, None

    code, out = _run(
        [exe, "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader,nounits"],
        timeout=20,
    )
    names: list[str] = []
    vrams: list[int] = []
    driver: str | None = None
    if code == 0:
        for line in out.splitlines():
            fields = [f.strip() for f in line.split(",")]
            if len(fields) < 3 or not fields[0]:
                continue
            names.append(fields[0])
            try:
                vrams.append(int(float(fields[1])))
            except ValueError:
                vrams.append(0)
            if fields[2]:
                driver = fields[2]

    # 表头里的 CUDA 版本只能从不带 --query 的完整输出里读到。
    # 老驱动写 "CUDA Version: 12.8"，新驱动（2025 起）改写为 "CUDA UMD Version: 13.5"，
    # 两种都要认——只匹配前者会得到"未知"，进而把 PyTorch 源选错。
    cuda_max: tuple[int, int] | None = None
    code, full = _run([exe], timeout=20)
    if code == 0:
        for line in full.splitlines():
            matched = re.search(r"CUDA\s+(?:UMD\s+)?Version:\s*([0-9]+)\.([0-9]+)", line)
            if matched:
                cuda_max = (int(matched.group(1)), int(matched.group(2)))
                break
    return tuple(names), tuple(vrams), driver, cuda_max


# --------------------------------------------------------------------------
# 设备结论
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class Device:
    profile: str
    gpus: tuple[str, ...] = ()
    vrams: tuple[int, ...] = ()
    driver: str | None = None
    cuda_max: tuple[int, int] | None = None
    reason: str = ""

    @property
    def has_nvidia(self) -> bool:
        return bool(self.gpus)

    @property
    def vram_min_mb(self) -> int:
        values = [v for v in self.vrams if v > 0]
        return min(values) if values else 0

    @property
    def vram_max_mb(self) -> int:
        values = [v for v in self.vrams if v > 0]
        return max(values) if values else 0

    @property
    def vram_gb(self) -> float:
        return self.vram_max_mb / 1024 if self.vram_max_mb else 0.0

    @property
    def cuda_text(self) -> str:
        return ".".join(str(p) for p in self.cuda_max) if self.cuda_max else "未知"

    @property
    def gpu_text(self) -> str:
        if not self.gpus:
            return "无"
        uniq = list(dict.fromkeys(self.gpus))
        suffix = f" ×{len(self.gpus)}" if len(self.gpus) > 1 else ""
        return "、".join(uniq) + suffix

    def summary(self) -> str:
        if self.profile == "cuda":
            return (
                f"CUDA 加速（{self.gpu_text}，显存 {self.vram_gb:.1f} GB，"
                f"驱动 {self.driver or '未知'}，驱动支持 CUDA {self.cuda_text}）"
            )
        if self.has_nvidia:
            return f"通用模式（检测到 {self.gpu_text}，但未启用 CUDA 栈）"
        return f"通用模式（未检测到 NVIDIA 显卡：{self.reason or 'nvidia-smi 不可用'}）"

    def too_small(self) -> bool:
        return self.profile == "cuda" and 0 < self.vram_max_mb < VRAM_COMFORT_MB


_CACHE: Device | None = None


def read_marker() -> str | None:
    try:
        value = PROFILE_FILE.read_text(encoding="utf-8").strip().lower()
    except OSError:
        return None
    return value if value in PROFILES else None


def write_marker(profile: str) -> None:
    if profile not in PROFILES:
        return
    try:
        PROFILE_FILE.parent.mkdir(parents=True, exist_ok=True)
        PROFILE_FILE.write_text(profile + "\n", encoding="utf-8")
    except OSError:
        pass


def detect(refresh: bool = False) -> Device:
    """给出当前设备结论。

    优先级：
      1. ``MINERU_GPU_PROFILE=cuda|generic`` —— 显式强制（调试/排障用）
      2. 已落盘的 ``data/.gpu_profile`` —— 但仅当本机现在真的有 NVIDIA 卡；
         包被拷到无显卡机器上时，旧结论必须作废，否则会一路报"CUDA 不可用"
      3. 现场探测 nvidia-smi
    """
    global _CACHE
    if _CACHE is not None and not refresh:
        return _CACHE

    forced = os.environ.get("MINERU_GPU_PROFILE", "").strip().lower()
    names, vrams, driver, cuda_max = nvidia_smi()
    present = bool(names)

    if forced in PROFILES:
        device = Device(forced, names, vrams, driver, cuda_max, "MINERU_GPU_PROFILE")
    else:
        marked = read_marker()
        if marked == "cuda" and present:
            device = Device("cuda", names, vrams, driver, cuda_max, "已记录的选择")
        elif marked == "generic" and not present:
            device = Device("generic", names, vrams, driver, cuda_max, "已记录的选择")
        elif marked and present and marked == "generic":
            # 用户可能在无卡时用过、后来装了卡：尊重记录，但把机会说清楚
            device = Device("generic", names, vrams, driver, cuda_max, "已记录为通用模式")
        elif present:
            device = Device("cuda", names, vrams, driver, cuda_max, "nvidia-smi")
        else:
            device = Device("generic", (), (), None, None, "nvidia-smi 未报告可用显卡")

    _CACHE = device
    return device


# --------------------------------------------------------------------------
# PyTorch 源
# --------------------------------------------------------------------------
def torch_index_for(cuda_max: tuple[int, int] | None) -> str | None:
    """按驱动支持的 CUDA 上限选 PyTorch wheel 源；低于 11.8 返回 None。"""
    if cuda_max is None:
        return DEFAULT_TORCH_INDEX
    version = (cuda_max[0], cuda_max[1])
    for minimum, tag in _TORCH_INDEX_TABLE:
        if version >= minimum:
            return f"https://download.pytorch.org/whl/{tag}"
    return None


def pytorch_index() -> str:
    """实际要用的 PyTorch 源：环境变量 > 按驱动推断 > 默认 cu128。"""
    override = os.environ.get("MINERU_TORCH_INDEX", "").strip()
    if override:
        return override
    return torch_index_for(detect().cuda_max) or DEFAULT_TORCH_INDEX


# --------------------------------------------------------------------------
# 运行时验证（需要包内解释器，装完依赖才能用）
# --------------------------------------------------------------------------
_TORCH_PROBE = r"""
import json
info = {}
try:
    import torch
except ModuleNotFoundError as exc:
    if (exc.name or "").split(".")[0] == "torch":
        print("TORCH_MISSING")
    else:
        print("TORCH " + json.dumps({"error": "缺少依赖 " + str(exc.name)}))
    raise SystemExit(0)
except BaseException as exc:
    print("TORCH " + json.dumps({"error": type(exc).__name__ + ": " + str(exc)}))
    raise SystemExit(0)
info["version"] = torch.__version__
try:
    info["cuda"] = bool(torch.cuda.is_available())
    info["built"] = torch.version.cuda or ""
except BaseException as exc:
    info["cuda"] = False
    info["built"] = "probe-failed: " + str(exc)
if info.get("cuda"):
    try:
        index = torch.cuda.current_device()
        prop = torch.cuda.get_device_properties(index)
        info["device"] = torch.cuda.get_device_name(index)
        info["vram_mb"] = int(prop.total_memory / 1048576)
        info["cap"] = "%d.%d" % torch.cuda.get_device_capability(index)
    except BaseException as exc:
        info["device"] = "读取失败: " + str(exc)
print("TORCH " + json.dumps(info, ensure_ascii=False))
"""

# 只做一次 2048×2048 矩阵乘：目的不是测性能上限，而是证明
# "CUDA 这条路真的能算"，而不是只 import 成功。
_TORCH_BENCH = r"""
import json, time
try:
    import torch
    assert torch.cuda.is_available(), "torch.cuda.is_available() 为 False"
    a = torch.randn(2048, 2048, device="cuda")
    b = torch.randn(2048, 2048, device="cuda")
    torch.cuda.synchronize()
    start = time.perf_counter()
    for _ in range(5):
        a @ b
    torch.cuda.synchronize()
    ms = (time.perf_counter() - start) * 1000 / 5
    print("BENCH " + json.dumps({"ok": True, "ms": round(ms, 2)}))
except BaseException as exc:
    print("BENCH " + json.dumps({"ok": False, "error": type(exc).__name__ + ": " + str(exc)}))
"""


def _probe(python_exe: Path, script: str, tag: str, timeout: int = 180) -> dict | None:
    code, out = _run([str(python_exe), "-c", script], timeout=timeout)
    for line in out.splitlines():
        if line.startswith(tag + " "):
            try:
                return json.loads(line[len(tag) + 1 :])
            except json.JSONDecodeError:
                return None
    if code != 0:
        return {"error": out.strip().splitlines()[-1] if out.strip() else f"退出码 {code}"}
    return None


def torch_status(python_exe: Path) -> dict | None:
    """包里 torch 的状态：{version, cuda, built, device, vram_mb, cap} 或 {error}。

    返回 None 只表示"没装"；装了但导入失败会返回 {error}，两者不能混——
    前者首启会自动装，后者要用户修，混在一起会给出错的处理建议。
    """
    exe = Path(python_exe)
    if not exe.is_file():
        return None
    code, out = _run([str(exe), "-c", _TORCH_PROBE], timeout=180)
    for line in out.splitlines():
        if line.startswith("TORCH_MISSING"):
            return None
        if line.startswith("TORCH "):
            try:
                return json.loads(line[len("TORCH ") :])
            except json.JSONDecodeError:
                return {"error": "无法解析 torch 探测输出"}
    tail = [ln for ln in out.strip().splitlines() if ln.strip()]
    return {"error": tail[-1] if tail else f"探测进程退出码 {code}"}


def cuda_bench(python_exe: Path) -> dict:
    """跑一次真实 GPU 计算；返回 {ok, ms} 或 {ok: False, error}。"""
    result = _probe(Path(python_exe), _TORCH_BENCH, "BENCH", timeout=300)
    return result or {"ok": False, "error": "未拿到结果（解释器或 torch 不可用）"}


def engine_status(python_exe: Path) -> dict[str, str]:
    """VLM 引擎与 ONNX 运行时的可读状态，用于自检展示。"""
    script = r"""
import json
info = {}
for name in ("lmdeploy", "onnxruntime", "mineru_llama_cpp"):
    try:
        module = __import__(name)
        info[name] = getattr(module, "__version__", "已安装")
    except BaseException:
        info[name] = ""
try:
    import onnxruntime
    info["providers"] = ",".join(onnxruntime.get_available_providers())
except BaseException:
    info["providers"] = ""
print("ENGINE " + json.dumps(info, ensure_ascii=False))
"""
    data = _probe(Path(python_exe), script, "ENGINE", timeout=180) or {}
    return {k: str(v) for k, v in data.items()}


# --------------------------------------------------------------------------
# 报告
# --------------------------------------------------------------------------
def _display_width(text: str) -> int:
    """CJK 全角按 2 列算；`str.ljust` 按字符数算，中文标签会歪。"""
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in text)


def _row(label: str, value: str, width: int = 18) -> str:
    return f"{label}{' ' * max(1, width - _display_width(label))}: {value}"


def report(python_exe: Path | None = None, *, bench: bool = False) -> list[str]:
    """人读的诊断文本（自检 / 独立运行共用一份，避免两处结论不一致）。"""
    device = detect(refresh=True)
    lines: list[str] = []
    lines.append(_row("部署模式", f"{device.profile}（{device.reason or '自动检测'}）"))
    lines.append(_row("显卡", device.gpu_text))
    if device.has_nvidia:
        lines.append(_row("显存", f"{device.vram_max_mb} MB（{device.vram_gb:.1f} GB）"))
        lines.append(_row("驱动版本", device.driver or "未知"))
        lines.append(_row("驱动支持 CUDA", device.cuda_text))
    lines.append(_row("PyTorch 源", pytorch_index()))
    if device.too_small():
        lines.append(
            f"[警告] 显存 {device.vram_gb:.1f} GB 低于建议的 "
            f"{VRAM_COMFORT_MB / 1024:.0f} GB，standard 档可能 OOM；建议先用 basic 档"
        )

    if python_exe is None:
        return lines

    status = torch_status(python_exe)
    if status is None:
        lines.append(_row("PyTorch", "未安装（首启会自动安装 CUDA 版）"))
    elif status.get("error"):
        lines.append(_row("PyTorch", f"不可用（{status['error']}）"))
    else:
        lines.append(
            _row("PyTorch", f"{status.get('version')}（编译时 CUDA {status.get('built') or '无'}）")
        )
        cuda = "可用" if status.get("cuda") else "不可用"
        extra = f" -> {status.get('device')}" if status.get("cuda") else ""
        lines.append(_row("torch.cuda", cuda + extra))
        if status.get("cuda") and status.get("vram_mb"):
            cap = str(status.get("cap", "?")).replace(".", "")
            lines.append(_row("设备算力/显存", f"sm_{cap} / {status.get('vram_mb')} MB"))

    engines = engine_status(python_exe)
    lines.append(_row("LMDeploy (VLM)", engines.get("lmdeploy") or "未安装"))
    lines.append(_row("llama.cpp (回退)", engines.get("mineru_llama_cpp") or "未安装"))
    onnx = engines.get("providers") or "未安装 onnxruntime"
    if device.profile == "cuda" and "Dml" in onnx and "CUDA" not in onnx:
        # Windows 上 ONNX 小模型走 DirectML 是设计如此，CUDA 跑的是 torch/LMDeploy
        # 那条通道。不解释这一句，用户会把这一行读成「CUDA 没生效」。
        onnx += "  （DirectML，小模型通道；与上面的 CUDA 通道独立）"
    lines.append(_row("ONNX 可用后端", onnx))

    if bench:
        if status is None or status.get("error"):
            lines.append(_row("GPU 实算测试", "跳过（torch 未就绪）"))
        else:
            result = cuda_bench(python_exe)
            if result.get("ok"):
                lines.append(_row("GPU 实算测试", f"通过（2048² 矩阵乘 {result.get('ms')} ms/次）"))
            else:
                lines.append(_row("GPU 实算测试", f"失败（{result.get('error')}）"))
    return lines


def backend_env(device: Device | None = None, *, has_lmdeploy: bool = True) -> dict[str, str]:
    """MinerU 的后端选择环境变量。

    这些变量的名字来自上游 4.x 文档（``MINERU_MODEL_SMALL_BACKEND`` /
    ``MINERU_MODEL_VLM_ENGINE`` / ``MINERU_MODEL_ONNX_DEVICE``），不是本包自创。

    ``has_lmdeploy`` 很重要：上游的行为是"显式指定后端缺依赖就报错，不会静默
    改用另一种"。所以 lmdeploy 没装成功时必须主动退回 llama-cpp，
    否则 WebUI 一进 standard 档就抛错。
    """
    device = device or detect()
    if device.profile == "cuda":
        return {
            "MINERU_MODEL_SMALL_BACKEND": "torch",
            "MINERU_MODEL_VLM_ENGINE": "lmdeploy" if has_lmdeploy else "llama-cpp",
        }
    # 通用模式：让上游按 DirectML/WebGPU 自动选 GPU，档位由 onnx_device 决定
    return {"MINERU_MODEL_ONNX_DEVICE": "gpu"}


# --------------------------------------------------------------------------
# 独立运行：python app\gpu.py [--json] [--bench] [--force cuda|generic]
# --------------------------------------------------------------------------
def main() -> int:
    argv = sys.argv[1:]
    if "--force" in argv:
        index = argv.index("--force")
        if index + 1 < len(argv) and argv[index + 1] in PROFILES:
            os.environ["MINERU_GPU_PROFILE"] = argv[index + 1]
            write_marker(argv[index + 1])
            detect(refresh=True)

    python_exe = ROOT / "runtime" / "python" / "python.exe"
    if "--json" in argv:
        device = detect(refresh=True)
        payload = {
            "profile": device.profile,
            "gpus": list(device.gpus),
            "vram_mb": device.vram_max_mb,
            "driver": device.driver,
            "cuda_max": device.cuda_text,
            "pytorch_index": pytorch_index(),
            "torch": torch_status(python_exe),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    print()
    print("=" * 66)
    print("  MinerU GPU 版 —— CUDA 诊断")
    print("=" * 66)
    for line in report(python_exe, bench=("--bench" in argv)):
        print("  " + line)
    print("=" * 66)
    if detect().profile != "cuda":
        print("  当前为通用模式：没有可用的 NVIDIA CUDA 环境。")
        print("  装好 NVIDIA 驱动后重新运行本诊断，或在菜单 [7] 里强制切换。")
    elif "--bench" not in argv:
        print("  加 --bench 可跑一次真实 GPU 矩阵乘，确认算力通道真的通。")
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
