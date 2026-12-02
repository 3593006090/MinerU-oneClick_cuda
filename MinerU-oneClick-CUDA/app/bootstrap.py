"""首启自举：检查并自动补齐依赖与模型，并保证 CUDA 栈真的可用。

与 CPU 版的差别集中在"依赖"这一段
    CPU 版装一份锁定表就完事；GPU 版要装的是两段东西：
      ① ``mineru[full]`` —— 带来 Torch 与 LMDeploy（上游在 Windows 的 CUDA 组合）
      ② CUDA 版 torch    —— PyPI 上的 torch 是 CPU 版，必须从 PyTorch 官方源重装
    第 ② 步容易"看起来成功"（退出码 0）但 ``torch.cuda.is_available()`` 仍是 False，
    所以这里一律以"能不能真的用 CUDA"为成功判据，而不是 pip 的退出码。

设计原则（沿用便携包）
    * 幂等：每次都先检查，齐了就静默跳过。
    * 只补缺的：不覆盖已装好的依赖，不重下已有模型。
    * 国内优先：pip 走清华/阿里镜像；PyTorch 官方源无国内镜像，只能直连。
    * 可降级：CUDA 栈装不上时退回通用模式（ONNX + llama.cpp），而不是让整个包不可用。
    * 可关闭：MINERU_SKIP_SETUP=1 或 --skip-setup 可整段跳过。
"""

from __future__ import annotations

import importlib
import importlib.metadata
import os
import platform
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import env_setup
import gpu
import pkg_info
from pkg_info import LOCK_FILE, MINERU_VERSION, PYTHON_EXE

LINE = "=" * 66

# pip 源：先国内镜像，再官方。tuna 未收录的包用 --extra-index-url 兜底到 PyPI。
PIP_INDEXES: tuple[str, ...] = (
    "https://pypi.tuna.tsinghua.edu.cn/simple",
    "https://mirrors.aliyun.com/pypi/simple",
    "https://pypi.org/simple",
)
PIP_FALLBACK_EXTRA = "https://pypi.org/simple"


def skip_requested(argv: list[str] | None = None) -> bool:
    if os.environ.get("MINERU_SKIP_SETUP", "").strip().lower() in {"1", "true", "yes", "on"}:
        return True
    return bool(argv and "--skip-setup" in argv)


def _run(cmd: list[str]) -> int:
    env = env_setup.build_env()
    try:
        return subprocess.call(cmd, env=env, cwd=str(env_setup.ROOT))
    except KeyboardInterrupt:
        print("\n  [已中断]")
        return 130


def _pip(args: list[str], index: str | None = None) -> int:
    cmd = [str(PYTHON_EXE), "-m", "pip", "install", "--no-input", "--no-warn-script-location"]
    if index:
        cmd += ["-i", index]
        if index != PIP_FALLBACK_EXTRA:
            cmd += ["--extra-index-url", PIP_FALLBACK_EXTRA]
    return _run(cmd + args)


def _pip_from(index: str, args: list[str]) -> int:
    """从指定 index-url 安装（PyTorch 官方源要独占，不能混 extra-index）。"""
    return _run(
        [
            str(PYTHON_EXE),
            "-m",
            "pip",
            "install",
            "--no-input",
            "--no-warn-script-location",
            "--index-url",
            index,
        ]
        + args
    )


# --------------------------------------------------------------------------
# CUDA 栈
# --------------------------------------------------------------------------
def torch_ok() -> bool:
    status = gpu.torch_status(PYTHON_EXE)
    return bool(status and not status.get("error") and status.get("cuda"))


def cuda_torch_candidates() -> list[str]:
    """要尝试的 PyTorch 源，按驱动推断的那个排第一，再退一档。"""
    primary = gpu.pytorch_index()
    candidates = [primary]
    device = gpu.detect()
    if device.cuda_max:
        lower = (device.cuda_max[0], device.cuda_max[1] - 2)
        fallback = gpu.torch_index_for(lower)
        if fallback and fallback != primary:
            candidates.append(fallback)
    return candidates


def ensure_cuda_torch() -> bool:
    """确保 torch 能用 CUDA；失败返回 False（调用方负责降级）。"""
    status = gpu.torch_status(PYTHON_EXE)
    if status and not status.get("error") and status.get("cuda"):
        print(f"        [完成] torch.cuda 可用：{status.get('device')}（{status.get('version')}）")
        return True
    if status is None:
        print("        [跳过] torch 未安装，无法验证 CUDA")
        return False

    reason = status.get("error") or f"torch {status.get('version')} 编译时 CUDA={status.get('built') or '无'}"
    print(f"        [提示] 当前 torch 不能用 CUDA（{reason}）")
    print("               需要从 PyTorch 官方源重装 CUDA 版（约 2.5 GB，可中断）")

    for index in cuda_torch_candidates():
        print(f"        来源 {index}")
        code = _pip_from(index, ["--force-reinstall", "torch>=2.7.0,<3", "torchvision"])
        if code == 0 and torch_ok():
            status = gpu.torch_status(PYTHON_EXE) or {}
            print(f"        [完成] torch.cuda 可用：{status.get('device')}（{status.get('version')}）")
            return True
        print("        [失败] 这个源没装上或装上仍不可用，换下一个")

    print("        [警告] CUDA 版 torch 未能就绪 —— 常见原因：")
    print("               · 显卡驱动过旧（先跑 nvidia-smi 看 CUDA Version）")
    print("               · 网络无法访问 download.pytorch.org")
    print("               · 显卡算力低于 Torch 要求（Volta 以下）")
    return False


# --------------------------------------------------------------------------
# 依赖
# --------------------------------------------------------------------------
def dep_plans(profile: str) -> list[tuple[list[str], str]]:
    """按优先级排列的安装计划。GPU 路线多两级：full -> torch -> 基础包。

    注意 requirements.gpu.txt 只在 CUDA 路线用：它写的是 ``mineru[full]``，
    降级到通用模式时再装一遍会白拉 2.5 GB 的 CUDA 栈。
    """
    plans: list[tuple[list[str], str]] = []
    if LOCK_FILE.is_file() and profile == "cuda":
        plans.append((["-r", str(LOCK_FILE)], LOCK_FILE.name))
    local_whl = sorted(env_setup.ROOT.glob("mineru-*.whl"))
    if local_whl:
        plans.append(([str(local_whl[-1])], f"包内 {local_whl[-1].name}"))
    if profile == "cuda":
        plans.append(([f"mineru[full]=={MINERU_VERSION}"], "mineru[full]（Torch + LMDeploy）"))
        plans.append(([f"mineru[torch]=={MINERU_VERSION}"], "mineru[torch]（仅 Torch）"))
    plans.append(([f"mineru=={MINERU_VERSION}"], "mineru（基础包）"))
    return plans


def install_deps(profile: str | None = None) -> bool:
    """安装/补齐 Python 依赖；CUDA 路线额外确保 torch 真的能用 GPU。"""
    profile = profile or pkg_info.current_profile()
    print()
    if profile == "cuda":
        print("  [1/2] 补齐依赖（CUDA 路线：mineru[full] + CUDA 版 torch，首次约 2.5 GB）")
    else:
        print("  [1/2] 补齐 Python 依赖（首次约 900 MB 下载，走国内镜像）")

    # 先尽力更新 pip，老 pip 解析新轮子元数据可能出错
    for index in PIP_INDEXES:
        if _pip(["--upgrade", "pip", "--quiet"], index) == 0:
            break

    for args, label in dep_plans(profile):
        for index in PIP_INDEXES:
            print(f"        尝试 {label}  ← {index}")
            importlib.invalidate_caches()
            if _pip(args, index) == 0 and pkg_info.deps_ready(profile):
                if profile == "cuda" and not ensure_cuda_torch():
                    return False
                print("        [完成] 依赖已就绪")
                return True
        print(f"        [失败] {label} 未能装全，换下一种方式")
    return False


# --------------------------------------------------------------------------
# 模型
# --------------------------------------------------------------------------
def install_models(tier: str = "standard", profile: str | None = None) -> bool:
    """下载/补全模型（来源 ModelScope），按当前后端下载对应格式。"""
    profile = profile or pkg_info.current_profile()
    kind = "Torch 小模型 + safetensors VLM" if profile == "cuda" else "ONNX 小模型 + GGUF VLM"
    print()
    print(f"  [2/2] 下载模型权重（档位 {tier}，后端 {profile}：{kind}）")
    print("        basic    约 0.9 GB —— 小模型")
    if tier != "basic":
        print("        standard 再加约 1.2 GB —— 版面 VLM")
    print("        下载可中断，重跑本步骤会断点续传。")
    code = _run(
        [
            str(PYTHON_EXE),
            str(env_setup.ROOT / "app" / "cli.py"),
            "mineru-kit",
            "models",
            "download",
            "--tier",
            tier,
        ]
    )
    ok = code == 0 and pkg_info.models_ready_for(tier, profile)
    if ok:
        pkg_info.mark_downloaded(tier)
    elif code == 0:
        # 下载命令"成功"但本包判定不就绪，最常见的原因是上游按另一种引擎
        # 拉了另一种格式（GGUF vs safetensors）。把实际下到的目录列出来，
        # 比只说一句"未下载完整"有用得多。
        print()
        print("        [提示] 下载命令返回成功，但按当前后端判定仍不完整。实际权重目录：")
        try:
            for folder in sorted(p for p in env_setup.MODELS_DIR.iterdir() if p.is_dir()):
                count = pkg_info.weight_count(folder)
                if count:
                    print(f"          {folder.name}：{count} 个权重文件")
        except OSError:
            pass
        print("          若格式与当前后端不符，请用菜单 [7] 切换模式后重跑本步骤。")
    return ok


# --------------------------------------------------------------------------
# 升级 MinerU（只替换上游程序包；模型、输出、设置都不动）
# --------------------------------------------------------------------------
VERSION_PATTERN = re.compile(r"^\d+(\.\d+)*([._-]?(a|b|rc|dev|post)\d*)*$", re.IGNORECASE)


def current_version() -> str | None:
    return pkg_info.mineru_version()


def is_version_like(text: str) -> bool:
    return bool(VERSION_PATTERN.match(text.strip()))


def available_versions() -> tuple[str | None, list[str]]:
    """查询可安装的版本，返回 ``(最新版, 全部版本)``；查不到则 ``(None, [])``。"""
    for index in PIP_INDEXES:
        try:
            proc = subprocess.run(
                [str(PYTHON_EXE), "-m", "pip", "index", "versions", "mineru", "-i", index],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env_setup.build_env(),
                cwd=str(env_setup.ROOT),
                timeout=120,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception:  # noqa: BLE001
            continue
        latest: str | None = None
        versions: list[str] = []
        for line in f"{proc.stdout or ''}\n{proc.stderr or ''}".splitlines():
            line = line.strip()
            matched = re.match(r"^mineru \(([^)]+)\)", line)
            if matched:
                latest = matched.group(1).strip()
            if line.lower().startswith("available versions:"):
                versions = [v.strip() for v in line.split(":", 1)[1].split(",") if v.strip()]
        if latest or versions:
            return latest or versions[0], versions
    return None, []


def upgrade_mineru(target: str, profile: str | None = None) -> bool:
    """把 mineru 升到 ``target``；CUDA 路线要带上 full extra，免得依赖被裁掉。"""
    profile = profile or pkg_info.current_profile()
    before = pkg_info.mineru_version() or "(未安装)"
    print()
    print(f"  即将升级：mineru {before}  →  {target}")
    print("  只替换包内程序文件；模型权重、output 里的结果、个人设置都不受影响。")
    print()
    package = f"mineru[full]=={target}" if profile == "cuda" else f"mineru=={target}"
    for index in PIP_INDEXES:
        print(f"        来源 {index}")
        code = _pip(["--upgrade", package], index)
        installed = pkg_info.mineru_version()
        if code == 0 and installed == target:
            return True
        if code == 0:
            print(f"        [异常] 安装命令返回成功，但版本读出来是 {installed}，换下一个源重试")
        else:
            print(f"        [失败] 退出码 {code}，换下一个源重试")
    return False


def smoke_test() -> tuple[bool, list[str]]:
    """升级后冒烟测试：把 app/cli.py 里登记的每个命令入口都真的 import 一遍。

    这才是本次升级真正依赖的对外契约 —— 上游若改了模块路径，pip 不会报错，
    但菜单和命令行会当场失灵，所以宁可在这里花十几秒先撞出来。
    """
    import cli  # 同层模块：命令入口表以它为准，避免这里再抄一份

    modules = sorted({module for module, _attr in cli.COMMANDS.values()})
    script = (
        "import importlib, importlib.metadata as md\n"
        f"mods = {modules!r}\n"
        "bad = []\n"
        "for name in mods:\n"
        "    try:\n"
        "        importlib.import_module(name)\n"
        "    except BaseException as exc:\n"
        "        bad.append('%s -> %s: %s' % (name, type(exc).__name__, exc))\n"
        "print('SMOKE_VERSION ' + md.version('mineru'))\n"
        "for line in bad:\n"
        "    print('SMOKE_BAD ' + line)\n"
    )
    try:
        proc = subprocess.run(
            [str(PYTHON_EXE), "-c", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env_setup.build_env(),
            cwd=str(env_setup.ROOT),
            timeout=600,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as exc:  # noqa: BLE001
        return False, [f"冒烟测试无法启动：{type(exc).__name__}: {exc}"]

    notes: list[str] = []
    seen_version = False
    for line in (proc.stdout or "").splitlines():
        line = line.strip()
        if line.startswith("SMOKE_VERSION"):
            seen_version = True
            notes.append("mineru 版本 = " + line.split(" ", 1)[-1])
        elif line.startswith("SMOKE_BAD"):
            notes.append("导入失败 " + line.split(" ", 1)[-1])
    if not seen_version:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-3:]
        notes.append("冒烟测试整体失败（退出码 %s）：%s" % (proc.returncode, " / ".join(tail)))
        return False, notes
    ok = not any(n.startswith("导入失败") for n in notes)
    return ok, notes


def _regenerate_freeze(version: str) -> str | None:
    """按当前环境生成一份完整冻结表（requirements.freeze.txt）。

    为什么不覆盖 requirements.gpu.txt：那份是"声明式"清单（mineru[full]==x），
    带着 extras 与版本约束；pip freeze 出来的是"结果式"清单，会把 extras 摊平成
    一堆包名，反而丢掉"要装 full"这个意图。两份各司其职。
    """
    if not Path(PYTHON_EXE).is_file():
        return "跳过冻结表（便携解释器尚未就绪）"
    try:
        proc = subprocess.run(
            [str(PYTHON_EXE), "-m", "pip", "freeze"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env_setup.build_env(),
            cwd=str(env_setup.ROOT),
            timeout=300,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception:  # noqa: BLE001
        return None
    if proc.returncode != 0:
        return None

    lines: list[str] = []
    rewritten = 0
    for raw in (proc.stdout or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if " @ " in line:
            # 用本地 wheel 装的包，pip freeze 会写成本机文件路径 —— 换台机器就装不上
            name = line.split(" @ ", 1)[0].strip()
            try:
                ver = importlib.metadata.version(name)
            except Exception:  # noqa: BLE001
                continue
            lines.append(f"{name}=={ver}")
            rewritten += 1
        else:
            lines.append(line)
    if not lines:
        return None

    target = env_setup.ROOT / "requirements.freeze.txt"
    header = (
        f"# MinerU GPU 版 {version} —— 当前环境的完整冻结表（仅供参考/复现）\n"
        "#\n"
        "# 由包内 pip freeze 生成（菜单 [6] 升级时自动重生成）。\n"
        "# 真正用于安装的是 requirements.gpu.txt（声明式，带 extras）。\n"
        f"# 生成环境：{platform.system()} {platform.machine()} / CPython {platform.python_version()}\n"
    )
    try:
        target.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
    except OSError:
        return None
    return f"冻结表已重生成：{target.name}（{len(lines)} 项" + (
        f"，其中 {rewritten} 项本地路径已改回版本号" if rewritten else ""
    ) + "）"


def _rewrite_file(path: Path, replacements: list[tuple[str, str]]) -> list[str]:
    """在文件里做定点替换，返回改动说明。"""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return [f"[失败] 读不到 {path.name}：{exc}"]
    original = text
    notes: list[str] = []
    for old, new in replacements:
        if old and old in text:
            text = text.replace(old, new)
            notes.append(f"{path.name}：{old} → {new}")
    if text != original and not notes:
        notes.append(f"{path.name}：已更新")
    if text != original:
        try:
            path.write_text(text, encoding="utf-8")
        except OSError as exc:
            return [f"[失败] 写不进 {path.name}：{exc}"]
    return notes


def sync_self_layer(new_version: str) -> list[str]:
    """升级后同步"贴着上游版本写死"的几处，返回做了什么的说明。

    CPU 版只同步 pkg_info 与锁定表；这里多两处：
      * requirements.gpu.txt 里的 ``mineru[full]==`` / ``mineru[torch]==`` 版本
      * README 里给人看的版本号（CPU 版正是漏了这一步，才会出现文档写 4.0.10、
        代码是 4.1.3 的漂移）
    """
    notes: list[str] = []
    old_version = pkg_info.MINERU_VERSION

    pkg_notes = _rewrite_file(
        env_setup.ROOT / "app" / "pkg_info.py",
        [(f'MINERU_VERSION = "{old_version}"', f'MINERU_VERSION = "{new_version}"')],
    )
    notes += pkg_notes
    if any("MINERU_VERSION" in note for note in pkg_notes):
        # bootstrap 用 `from pkg_info import MINERU_VERSION` 取的值副本，
        # 改完文件要同步本进程里的两处，否则横幅/兜底计划还说旧版本
        globals()["MINERU_VERSION"] = new_version
        pkg_info.MINERU_VERSION = new_version
    else:
        notes.append(
            f'[注意] pkg_info.py 里没找到「MINERU_VERSION = "{old_version}"」这一行，'
            f"请手动改成 {new_version}"
        )

    if LOCK_FILE.is_file():
        notes += _rewrite_file(
            LOCK_FILE,
            [
                (f"mineru[full]=={old_version}", f"mineru[full]=={new_version}"),
                (f"mineru[torch]=={old_version}", f"mineru[torch]=={new_version}"),
                (f"mineru=={old_version}", f"mineru=={new_version}"),
                (f"MinerU GPU 版 {old_version}", f"MinerU GPU 版 {new_version}"),
            ],
        )
    else:
        notes.append(f"依赖清单不存在（{LOCK_FILE.name}），无需处理")

    readme = env_setup.ROOT / "README.md"
    if readme.is_file():
        notes += _rewrite_file(
            readme,
            [
                (f"MinerU {old_version}", f"MinerU {new_version}"),
                (f"mineru=={old_version}", f"mineru=={new_version}"),
                (f"mineru[full]=={old_version}", f"mineru[full]=={new_version}"),
            ],
        )

    result = _regenerate_freeze(new_version)
    notes.append(result if result else "[注意] 冻结表重新生成失败（不影响使用）")
    return notes


def check_model_catalog() -> tuple[bool, list[str]]:
    """比对「新版期望的模型」与「本包登记的目录」，返回 (是否一致, 说明)。"""
    catalog = pkg_info.upstream_model_catalog()
    if catalog is None:
        return True, ["[跳过] 读不到新版期望的模型清单（不影响使用，模型状态请看菜单 [4]）"]

    profile = pkg_info.current_profile()
    local_small = pkg_info.SMALL_DIRS.get(profile, pkg_info.SMALL_DIRS["generic"]).name
    local_vlm = pkg_info.VLM_DIRS.get(profile, pkg_info.VLM_DIRS["generic"]).name

    issues: list[str] = []
    small_name = catalog.get("small") or ""
    vlm_name = catalog.get("vlm") or ""
    if small_name and small_name != local_small:
        issues.append(f"小模型仓库变了：新版期望 {small_name}，本包按 {local_small} 判断")
    if vlm_name and vlm_name != local_vlm:
        issues.append(f"VLM 仓库变了：新版期望 {vlm_name}，本包按 {local_vlm} 判断")

    # 反向：本包预期、新版已不认（说明命名被淘汰）
    known = {small_name, vlm_name}
    for candidate in {d.name for d in pkg_info.SMALL_DIRS.values()} | {d.name for d in pkg_info.VLM_DIRS.values()}:
        if candidate not in known:
            issues.append(f"本包仍登记 {candidate}，新版已不认（可清理，不影响当前后端）")

    if issues:
        return False, issues
    return True, [f"模型清单与上游一致：{small_name}（小模型）、{vlm_name}（VLM），无需重下"]


# --------------------------------------------------------------------------
# 总入口
# --------------------------------------------------------------------------
def ensure_ready(
    tier: str = "standard",
    argv: list[str] | None = None,
    *,
    tier_chooser: Callable[[], str] | None = None,
    ask_if_missing: bool = True,
) -> bool:
    """检查运行环境，缺什么补什么。返回是否可以继续。

    行为（按优先级）：
    1. 使用者已选定过档位：直接按该档位检查、缺什么补什么，不再询问。
    2. 从没选过、且当前档位确实缺件：调用 ``tier_chooser`` 让使用者选，然后记住。
    3. 一切齐备：零开销直接放行，一句不问。
    4. CUDA 栈补不上：降级为通用模式继续，而不是把用户挡在门外。
    """
    if skip_requested(argv):
        return True

    profile = pkg_info.current_profile()
    missing = pkg_info.missing_modules(profile)
    small, vlm = pkg_info.models_ready(profile)

    chosen, _partial = pkg_info.read_tier_choice()
    if chosen is not None:
        tier = chosen

    ready_now = not missing and pkg_info.models_ready_for(tier, profile) and not pkg_info.cuda_stack_broken()
    if ready_now:
        return True

    if chosen is None and tier_chooser is not None and ask_if_missing:
        selected = tier_chooser()
        if selected in ("standard", "basic"):
            tier = selected
        pkg_info.write_tier_choice(tier)

    need_models = not pkg_info.models_ready_for(tier, profile)

    device = gpu.detect()
    print()
    print(LINE)
    print("  首次启动：正在检查运行环境")
    print(LINE)
    print(f"  程序目录 : {env_setup.ROOT}")
    print(f"  部署模式 : {device.summary()}")
    print(f"  后端选择 : {profile}" + (
        "（Torch 小模型 + LMDeploy VLM，均走 CUDA）" if profile == "cuda"
        else "（ONNX/llama.cpp，未启用 CUDA）"
    ))
    print(f"  模型目录 : {env_setup.MODELS_DIR}")
    if missing:
        print(f"  Python 依赖 : 缺少 {len(missing)} 项 -> {', '.join(m for m, _ in missing)}")
    else:
        print("  Python 依赖 : 就绪")
    print(f"  模型权重 : 小模型 {'就绪' if small else '缺失'} / 版面 VLM {'就绪' if vlm else '缺失'}")
    print(f"  本次档位 : {tier}" + ("" if need_models else "（已就绪，无需下载）"))
    print(LINE)
    if need_models:
        print("  接下来会自动下载缺失部分，全程需要联网。")
        print("  想跳过请按 Ctrl+C，或用环境变量 MINERU_SKIP_SETUP=1 启动。")
    print()

    if missing and not install_deps(profile):
        if profile == "cuda":
            # CUDA 栈失败不该让"能解析文档"这件事也失败：退回通用模式再试一次
            print()
            print("  [降级] CUDA 依赖未能就绪，改用通用模式（ONNX + llama.cpp）继续。")
            print("         GPU 仍可通过 DirectML/Vulkan 加速，但不再是 CUDA 路线。")
            gpu.write_marker("generic")
            profile = "generic"
            gpu.detect(refresh=True)
            if not install_deps(profile):
                print()
                print(LINE)
                print("  [失败] 通用模式的依赖也未能装全。请检查网络后重试；")
                print("         或改用环境变量 MINERU_SKIP_SETUP=1 手动安装。")
                print(LINE)
                return False
            need_models = not pkg_info.models_ready_for(tier, profile)
        else:
            print()
            print(LINE)
            print("  [失败] Python 依赖未能装全。请检查网络后重试；")
            print("         或改用环境变量 MINERU_SKIP_SETUP=1 手动安装。")
            print(LINE)
            return False

    # 依赖装完后 torch 可能刚就位，重新确认一次 CUDA 栈（降级后 profile 已变）
    if profile == "cuda" and not torch_ok():
        print()
        print("  [降级] torch 仍无法使用 CUDA，改用通用模式继续。")
        gpu.write_marker("generic")
        profile = "generic"
        gpu.detect(refresh=True)
        need_models = not pkg_info.models_ready_for(tier, profile)
        if need_models:
            install_deps(profile)

    if need_models and not install_models(tier, profile):
        print()
        print(LINE)
        print("  [失败] 模型未能下载完整。可稍后在菜单 [5] 重新下载。")
        print(LINE)
        return False

    print()
    print(LINE)
    print("  环境已就绪，继续启动。")
    if profile == "cuda":
        status = gpu.torch_status(PYTHON_EXE) or {}
        print(f"  CUDA 通道 : {status.get('device')}（torch {status.get('version')}）")
    print(LINE)
    return True


# --------------------------------------------------------------------------
# 命令行入口：python app\bootstrap.py [--tier standard|basic] [--profile cuda]
# --------------------------------------------------------------------------
def main() -> int:
    env_setup.apply_env()
    env_setup.apply_safe_stdio()

    import uikit

    uikit.install()

    tier = "standard"
    argv = sys.argv[1:]
    for i, a in enumerate(argv):
        if a == "--tier" and i + 1 < len(argv):
            tier = argv[i + 1]
        if a == "--profile" and i + 1 < len(argv) and argv[i + 1] in gpu.PROFILES:
            gpu.write_marker(argv[i + 1])
            gpu.detect(refresh=True)
    if "--basic" in argv:
        tier = "basic"

    # 直接用本模块时忽略 MINERU_SKIP_SETUP，尊重用户的显式调用
    os.environ.pop("MINERU_SKIP_SETUP", None)
    return 0 if ensure_ready(tier=tier) else 1


if __name__ == "__main__":
    raise SystemExit(main())
