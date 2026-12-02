"""GPU 版的「资产清单」—— 跑起来需要哪些东西、现在齐了没有。

沿用便携包的单一真相源原则：launcher（展示/自检）与 bootstrap（首启补齐）
都从这里取判断，不各写一份。

与 CPU 版的三处关键差异
    1. 模型目录随后端而变：CUDA 路线的小模型是 Torch 权重（``MinerU-4_models_torch``），
       VLM 是 safetensors（``MinerU2.5-Pro-2605-1.2B``）；回退到通用模式才是
       ONNX（``..._onnx``）与 GGUF。所以"就绪"必须带 profile 参数判断。
    2. 不再逐文件硬编码清单：上游 4.1 会在首次使用时按需补下 OCR rec 等权重，
       文件集合会变。改成「目录里权重文件数量达到下限」+「我们成功下载过一次」，
       既不会因为上游加了文件而误报缺失，也挡住了半个包就宣称就绪。
    3. 依赖分硬/软两档：lmdeploy 装不上不该让整个首启失败（可以退回 llama.cpp），
       但 torch 装不上就必须报出来（否则"GPU 版"名不副实）。
"""

from __future__ import annotations

import importlib.metadata
import json
import os
import subprocess
from pathlib import Path

import env_setup
import gpu
from env_setup import MODELS_DIR, PYTHON_DIR, ROOT

# --------------------------------------------------------------------------
# 模型资产
# --------------------------------------------------------------------------
# 同一个包可能在两种后端之间切换，目录名两套都要认。
SMALL_DIRS: dict[str, Path] = {
    "cuda": MODELS_DIR / "MinerU-4_models_torch",
    "generic": MODELS_DIR / "MinerU-4_models_onnx",
}
VLM_DIRS: dict[str, Path] = {
    "cuda": MODELS_DIR / "MinerU2.5-Pro-2605-1.2B",
    "generic": MODELS_DIR / "MinerU2.5-Pro-2605-1.2B-GGUF",
}

# 上游换过目录名/后缀，用 glob 兜底，避免"模型明明在却报缺失"
SMALL_PATTERN = "MinerU-4_models*"
VLM_PATTERN = "MinerU2.5-*"

WEIGHT_SUFFIXES: tuple[str, ...] = (".onnx", ".gguf", ".pth", ".safetensors", ".bin")

# 下限而不是精确清单：Torch 版小模型至少是 layout/ocr/mfr/table 这几套权重
SMALL_MIN_WEIGHTS = 5
VLM_MIN_WEIGHTS = 1

# 下载成功标记：由 bootstrap 在 models download 返回 0 且判定就绪后写入。
# 它解决的是"权重文件数量够了但其实是半个包"这种误判——数量只是快筛，
# 真正的完成凭证是这条记录（与上游 .mineru_complete 并存，缺一不可时不强求）。
DOWNLOAD_MARKER = MODELS_DIR / ".download_ok"

# --------------------------------------------------------------------------
# Python 依赖资产
# --------------------------------------------------------------------------
# 导入名 -> 说明。硬依赖：缺了必然跑不起来。
BASE_MODULES: tuple[tuple[str, str], ...] = (
    ("mineru", "MinerU 本体"),
    ("gradio", "网页界面"),
    ("cv2", "图像处理"),
    ("docvortex", "文档解析内核"),
)
PROFILE_MODULES: dict[str, tuple[tuple[str, str], ...]] = {
    "cuda": (
        ("torch", "CUDA 小模型（Torch 后端）"),
        ("mineru_llama_cpp", "llama.cpp 回退引擎"),
    ),
    "generic": (
        ("onnxruntime", "ONNX 小模型推理"),
        ("mineru_llama_cpp", "llama.cpp 版面 VLM"),
    ),
}
# 软依赖：装不上只影响体验（换引擎），不影响能不能启动
SOFT_MODULES: tuple[tuple[str, str], ...] = (("lmdeploy", "CUDA 版 VLM 引擎（LMDeploy）"),)

MINERU_VERSION = "4.1.3"
LOCK_FILE = ROOT / "requirements.gpu.txt"
PYTHON_EXE = PYTHON_DIR / "python.exe"
LLAMA_SERVER = PYTHON_DIR / "Lib" / "site-packages" / "mineru_llama_cpp" / "bin" / "llama-server.exe"


def current_profile() -> str:
    return gpu.detect().profile


# --------------------------------------------------------------------------
# 体积辅助
# --------------------------------------------------------------------------
def human(size: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def dir_size(path: Path) -> int:
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += (Path(root) / name).stat().st_size
            except OSError:
                pass
    return total


# --------------------------------------------------------------------------
# 就绪判断
# --------------------------------------------------------------------------
def resolve_dir(expected: Path, pattern: str) -> Path:
    """先看预期目录，再按 pattern 在 models 下找一个，最后才返回预期值。"""
    if expected.is_dir():
        return expected
    try:
        found = sorted(p for p in MODELS_DIR.glob(pattern) if p.is_dir())
    except OSError:
        found = []
    return found[0] if found else expected


def weight_count(folder: Path) -> int:
    if not folder.is_dir():
        return 0
    count = 0
    for root, _dirs, files in os.walk(folder):
        for name in files:
            if os.path.splitext(name)[1].lower() in WEIGHT_SUFFIXES:
                count += 1
    return count


def download_marked() -> bool:
    try:
        return DOWNLOAD_MARKER.is_file()
    except OSError:
        return False


def mark_downloaded(tier: str) -> None:
    try:
        DOWNLOAD_MARKER.parent.mkdir(parents=True, exist_ok=True)
        DOWNLOAD_MARKER.write_text(f"{tier}\n", encoding="utf-8")
    except OSError:
        pass


def models_ready(profile: str | None = None) -> tuple[bool, bool]:
    """返回 (小模型就绪, 版面 VLM 就绪)，按当前后端判断。"""
    profile = profile or current_profile()
    small_dir = resolve_dir(SMALL_DIRS.get(profile, SMALL_DIRS["generic"]), SMALL_PATTERN)
    vlm_dir = resolve_dir(VLM_DIRS.get(profile, VLM_DIRS["generic"]), VLM_PATTERN)

    small = weight_count(small_dir) >= SMALL_MIN_WEIGHTS
    vlm = weight_count(vlm_dir) >= VLM_MIN_WEIGHTS and (
        (vlm_dir / ".mineru_complete").is_file() or download_marked()
    )
    return small, vlm


def models_ready_for(tier: str, profile: str | None = None) -> bool:
    """按档位判断是否够用：basic 只要有 ONNX 小模型，standard 两者都要。"""
    small, vlm = models_ready(profile)
    return small if tier == "basic" else (small and vlm)


# --------------------------------------------------------------------------
# 档位偏好（记住使用者选过什么）
# --------------------------------------------------------------------------
# 「模型齐不齐」与「使用者想用哪一档」是两件事。只想用 basic 的人，常态就是
# 「小模型在、VLM 故意不装」——如果拿「模型不齐」当询问条件，他每次启动都会
# 被问一遍「要不要下 VLM」。所以把偏好单独记下来，询问时机改为
# 「从没选过 + 当前档位真的缺东西」。
TIER_CHOICE_FILE = MODELS_DIR / ".tier_choice"
PARTIAL_MARKER = ".partial"  # 与档位名同文件：basic.partial 表示「借用 basic 跑，缺 VLM」


def _parse_tier_choice(text: str) -> tuple[str | None, bool]:
    lines = [ln.strip().lower() for ln in (text or "").splitlines() if ln.strip()]
    if not lines:
        return None, False
    raw = lines[0]
    partial = len(lines) > 1 and lines[1] == PARTIAL_MARKER.lstrip(".")
    tier = raw if raw in ("basic", "standard") else None
    return tier, partial


def read_tier_choice() -> tuple[str | None, bool]:
    try:
        return _parse_tier_choice(TIER_CHOICE_FILE.read_text(encoding="utf-8"))
    except OSError:
        return None, False


def write_tier_choice(tier: str, *, partial: bool = False) -> None:
    if tier not in ("basic", "standard"):
        return
    body = tier if not partial else f"{tier}\n{PARTIAL_MARKER}"
    try:
        TIER_CHOICE_FILE.parent.mkdir(parents=True, exist_ok=True)
        TIER_CHOICE_FILE.write_text(body + "\n", encoding="utf-8")
    except OSError:
        pass


# --------------------------------------------------------------------------
# 依赖判断
# --------------------------------------------------------------------------
def required_modules(profile: str | None = None) -> tuple[tuple[str, str], ...]:
    profile = profile or current_profile()
    return BASE_MODULES + PROFILE_MODULES.get(profile, PROFILE_MODULES["generic"])


def soft_modules(profile: str | None = None) -> tuple[tuple[str, str], ...]:
    """软依赖只在 CUDA 路线有意义（lmdeploy 是 CUDA 的 VLM 引擎）。"""
    profile = profile or current_profile()
    return SOFT_MODULES if profile == "cuda" else ()


def _missing(entries: tuple[tuple[str, str], ...]) -> list[tuple[str, str]]:
    """统一走 env_setup.has_module：它会在查不到时清一次导入缓存，
    刚 pip 装完的包不会被误判成"未安装"。"""
    return [(mod, label) for mod, label in entries if not env_setup.has_module(mod)]


def missing_modules(profile: str | None = None) -> list[tuple[str, str]]:
    """硬依赖中真正导入不了的（软依赖另算，见 missing_soft）。"""
    return _missing(required_modules(profile))


def missing_soft(profile: str | None = None) -> list[tuple[str, str]]:
    return _missing(soft_modules(profile))


def deps_ready(profile: str | None = None) -> bool:
    """只要求硬依赖齐全；软依赖缺失会退化成 llama.cpp，不算失败。"""
    return not missing_modules(profile)


def cuda_stack_broken(python_exe: Path | None = None) -> bool:
    """CUDA 路线下 torch 装了但用不了 —— 这才是"GPU 版"真正的失败。

    「还没装」不算坏：那是依赖缺失，由 missing_modules 负责报，两件事不要混。
    """
    if current_profile() != "cuda":
        return False
    status = gpu.torch_status(python_exe or PYTHON_EXE)
    if status is None:
        return False
    if status.get("error"):
        return True
    return not status.get("cuda")


def mineru_version() -> str | None:
    try:
        return importlib.metadata.version("mineru")
    except Exception:  # noqa: BLE001
        return None


def package_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except Exception:  # noqa: BLE001
        return None


# --------------------------------------------------------------------------
# 上游 WebUI 的「档位上限」参数 —— 上游改过名也改过语义，一律运行时现探
# --------------------------------------------------------------------------
TIER_ORDER: tuple[str, ...] = ("flash", "basic", "standard", "advanced")


def upstream_webui_tier_flag() -> str | None:
    """上游 WebUI 里「档位上限」那个命令行选项的名字；探不到返回 None。

    上游改过一次名：4.0.x 是 ``--api-server-tier``，4.1.x 起是 ``--tier``。
    与其记版本号（记了也会忘了更新），不如直接看 webui 命令声明的 typer 参数。
    """
    try:
        import inspect

        from mineru.kit.commands import webui as upstream_webui
    except Exception:  # noqa: BLE001
        return None
    try:
        parameters = inspect.signature(upstream_webui.webui_cmd).parameters
    except (AttributeError, TypeError, ValueError):
        return None
    for name, param in parameters.items():
        decls = getattr(param.default, "param_decls", None) or ()
        flags = [d for d in decls if isinstance(d, str) and d.startswith("--")]
        if "--api-server-tier" in flags:
            return "--api-server-tier"
        if name == "tier" and "--tier" in flags:
            return "--tier"
    return None


def upstream_ceiling_for(tiers: tuple[str, ...]) -> str | None:
    """反查：想让界面出现且仅出现 ``tiers`` 这几档，上限该设成哪个值。

    同一件事两版不一样：
      4.0.x  standard -> flash/basic/standard/advanced（那时没有独立的 advanced 上限）
      4.1.x  advanced -> flash/basic/standard/advanced（standard 只放到 standard）
    所以「全开」到底传 standard 还是 advanced，只能按上游映射表反查，不能写死。
    """
    try:
        from mineru.types import TIERS_BY_SERVER_TIER
    except Exception:  # noqa: BLE001
        return None
    wanted = tuple(tiers)
    for ceiling, covered in TIERS_BY_SERVER_TIER.items():
        if tuple(covered) == wanted:
            return ceiling
    return None


def webui_tier_names(*, want_all: bool) -> tuple[str, ...]:
    """界面里预计会出现的档位名（只给文案用）；探不到就按四档/两档兜底。"""
    ceiling = upstream_ceiling_for(TIER_ORDER if want_all else TIER_ORDER[:2])
    if ceiling is not None:
        try:
            from mineru.types import TIERS_BY_SERVER_TIER

            covered = TIERS_BY_SERVER_TIER.get(ceiling)
            if covered:
                return tuple(covered)
        except Exception:  # noqa: BLE001
            pass
    return TIER_ORDER if want_all else TIER_ORDER[:2]


def webui_tier_args(*, want_all: bool) -> list[str]:
    """拼出 WebUI 的档位上限参数；有一环拿不准就返回空列表，交给上游默认值。"""
    flag = upstream_webui_tier_flag()
    if flag is None:
        return []
    ceiling = upstream_ceiling_for(TIER_ORDER if want_all else TIER_ORDER[:2])
    if ceiling is None:
        return []
    return [flag, ceiling]


def everything_ready(profile: str | None = None) -> bool:
    profile = profile or current_profile()
    return deps_ready(profile) and models_ready_for("standard", profile)


def status_line(profile: str | None = None) -> str:
    """一行摘要，给横幅用。"""
    profile = profile or current_profile()
    if everything_ready(profile) and not cuda_stack_broken():
        return "完整（依赖 + 全部模型就绪）"
    bits: list[str] = []
    missing = missing_modules(profile)
    if missing:
        bits.append(f"缺依赖 {len(missing)} 个（{missing[0][0]} 等）")
    if cuda_stack_broken():
        bits.append("torch 无法使用 CUDA")
    small, vlm = models_ready(profile)
    if not small:
        bits.append("缺小模型")
    elif not vlm:
        bits.append("缺版面 VLM")
    return "需补齐：" + "，".join(bits) if bits else "完整"


# --------------------------------------------------------------------------
# 上游期望的模型目录（只读，供升级后比对）
# --------------------------------------------------------------------------
def upstream_model_catalog() -> dict | None:
    """问上游「这个版本、这套后端期望哪些仓库与权重文件」。

    在子进程里跑，避免把 mineru 的重量级 import 拖进启动器进程。
    """
    if not PYTHON_EXE.is_file():
        return None
    script = (
        "import json\n"
        "from mineru.model.registry import small_model_repo, vlm_model_repo\n"
        "s = small_model_repo()\n"
        "v = vlm_model_repo()\n"
        "def paths(repo):\n"
        "    try:\n"
        "        return sorted(str(p) for p in repo.paths.values())\n"
        "    except BaseException:\n"
        "        return []\n"
        "print('CATALOG ' + json.dumps({\n"
        "    'small': s.name, 'small_files': paths(s),\n"
        "    'vlm': v.name, 'vlm_files': paths(v)}))\n"
    )
    try:
        proc = subprocess.run(
            [str(PYTHON_EXE), "-c", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception:  # noqa: BLE001
        return None
    for line in (proc.stdout or "").splitlines():
        if line.startswith("CATALOG "):
            try:
                return json.loads(line[len("CATALOG ") :])
            except json.JSONDecodeError:
                return None
    return None
