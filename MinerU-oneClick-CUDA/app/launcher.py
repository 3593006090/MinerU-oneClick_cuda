"""MinerU GPU 版 —— 一键启动菜单。

所有中文提示都在这里打印（启动用的 .bat 保持纯 ASCII，避免 cmd.exe 按
GBK 解析 UTF-8 时吞掉换行导致的诡异报错）。

「缺什么、齐了没」的判断统一取自 pkg_info，首启自动补齐交给 bootstrap，
「显卡/驱动/CUDA 能不能用」统一取自 gpu。本文件只负责交互与展示。
当前 mineru 版本不写死在这里 —— 一律问 importlib.metadata（升级后菜单 [6]
会自动改掉 pkg_info 里的记录值）。
"""

from __future__ import annotations

import importlib.metadata
import os
import subprocess
import sys
from pathlib import Path

import bootstrap
import env_setup
import gpu
import pkg_info
from env_setup import DATA_DIR, MODELS_DIR, OUTPUT_DIR, PYTHON_EXE, ROOT
from pkg_info import (
    LLAMA_SERVER,
    dir_size,
    human,
    missing_modules,
    missing_soft,
    models_ready,
    models_ready_for,
    required_modules,
)

LINE = "=" * 66


# --------------------------------------------------------------------------
# 工具
# --------------------------------------------------------------------------
def vulkan_devices() -> list[str]:
    """探测 llama.cpp 可用的 Vulkan 设备（通用模式的 VLM 加速靠它）。"""
    if not LLAMA_SERVER.is_file():
        return []
    try:
        proc = subprocess.run(
            [str(LLAMA_SERVER), "--list-devices"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception:  # noqa: BLE001
        return []
    out = f"{proc.stdout or ''}\n{proc.stderr or ''}"
    return [line.strip() for line in out.splitlines() if line.strip().startswith("Vulkan")]


def run_mineru(args: list[str], *, cwd: Path | None = None) -> int:
    """以包内解释器运行 ``mineru app.cli`` 命令，输出直通当前控制台。"""
    env = env_setup.build_env()
    cmd = [str(PYTHON_EXE), str(ROOT / "app" / "cli.py"), *args]
    print()
    try:
        return subprocess.call(cmd, env=env, cwd=str(cwd or ROOT))
    except KeyboardInterrupt:
        print("\n[已中断]")
        return 130


def pause(msg: str = "按回车键返回菜单…") -> None:
    try:
        input(f"\n{msg}")
    except (EOFError, KeyboardInterrupt):
        print()


def ask(prompt: str, default: str = "") -> str:
    try:
        raw = input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return default
    return raw or default


def strip_quotes(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


# --------------------------------------------------------------------------
# 版本号
# --------------------------------------------------------------------------
def current_version() -> str:
    """已安装的 mineru 版本；运行时问 importlib.metadata，升级后自动跟随。"""
    return pkg_info.mineru_version() or pkg_info.MINERU_VERSION


def set_console_title() -> None:
    """把控制台窗口标题栏同步成实际版本号与部署模式。

    启动的 .bat 必须保持纯 ASCII，所以那里只能写死的 `title MinerU GPU`；
    真正的版本号由这里补上。
    """
    try:
        import ctypes

        mode = "CUDA" if gpu.detect().profile == "cuda" else "CPU/GPU-DirectML"
        ctypes.windll.kernel32.SetConsoleTitleW(f"MinerU {current_version()} GPU Portable [{mode}]")
    except Exception:  # noqa: BLE001
        pass


# --------------------------------------------------------------------------
# 横幅
# --------------------------------------------------------------------------
def banner() -> None:
    device = gpu.detect()
    profile = device.profile
    small, vlm = models_ready(profile)
    chosen, _partial = pkg_info.read_tier_choice()
    print()
    print(LINE)
    ver = current_version()
    print(f"  MinerU {ver} GPU 版   PDF / 图片 / Office → Markdown")
    print(LINE)
    print(f"  程序目录 : {ROOT}")
    print(f"  输出目录 : {OUTPUT_DIR}")
    print(f"  部署模式 : {device.summary()}")
    if profile == "cuda":
        status = gpu.torch_status(PYTHON_EXE) or {}
        engine = env_setup.vlm_engine()
        detail = f"      torch {status.get('version') or '未装'} · VLM 引擎 {engine}"
        print(detail)
    print(f"  模型目录 : {MODELS_DIR}")
    status_small = "就绪" if small else "缺失"
    status_vlm = "就绪" if vlm else "缺失"
    total = dir_size(MODELS_DIR)
    deps_bad = len(missing_modules(profile))
    deps_state = "就绪" if deps_bad == 0 else f"缺失 {deps_bad} 项"
    print(f"  Python 依赖 : {deps_state}")
    print(f"  模型状态 : 小模型 {status_small} / 版面 VLM {status_vlm}   (共 {human(total)})")
    if chosen is not None:
        print(f"  档位偏好 : {chosen}（决定补下哪些模型、命令行向导的默认值；")
        print("               WebUI 内可随时切换档位，不受此项限制）")

    active = chosen or remembered_tier()
    if deps_bad or not models_ready_for(active, profile) or pkg_info.cuda_stack_broken():
        print("  [提示] 组件不完整：菜单 [4] 可查看缺什么，[5] 可自动补齐")
    if profile == "cuda" and pkg_info.cuda_stack_broken():
        print("  [重要] 已选择 CUDA 模式，但 torch 当前无法使用 GPU：")
        print("         请跑菜单 [7] 诊断，或在驱动安装好后重跑菜单 [5]。")

    blocker = env_setup.vlm_path_blocker()
    if blocker:
        print(LINE)
        print("  [重要] " + blocker.replace("\n", "\n         "))
    print(LINE)


def ask_tier(*, first_run: bool = False, default: str = "standard") -> str:
    """询问解析档位，返回 "standard" / "basic"。"""
    print()
    if first_run:
        print("  请选择要下载的模型档位（现在选，之后才开始下载）：")
        print("    [1] standard  小模型 + 版面 VLM   约 2.1 GB  （推荐，识别质量最好）")
        print("                  公式、表格、多栏排版更准")
        print("    [2] basic     仅小模型            约 0.9 GB  （快、省空间）")
        print("                  纯文本 PDF 效果接近；复杂排版 / 公式可能识别不佳")
        print()
        print("  提示：选 basic 可省下约 1.2 GB；以后想升级，菜单 [5] 可随时补下。")
    else:
        print("  解析档位（影响识别质量与速度）：")
        print("    [1] standard  推荐。小模型 + 版面 VLM，识别质量最好")
        print("                  公式、表格、多栏排版更准；较慢、占显存较多")
        print("    [2] basic     只用小模型。快、省显存，纯文本 PDF 效果接近")
        print("                  无版面 VLM，复杂排版 / 公式可能识别不佳")
    hint = "1" if default != "basic" else "2"
    picked = ask(f"  请选择 [1/2]（回车={hint}）：", hint)
    return {"1": "standard", "2": "basic"}.get(picked, default)


def remembered_tier() -> str:
    """使用者上次选定的档位；从没选过则返回按环境推出的默认值。"""
    chosen, _partial = pkg_info.read_tier_choice()
    if chosen is not None:
        return chosen
    # CUDA + LMDeploy 不受中文路径限制；只有 llama.cpp 才需要退回 basic
    relaxed = env_setup.vlm_engine() == "lmdeploy" or env_setup.path_is_ascii()
    return "standard" if relaxed else "basic"


def webui_full_tiers() -> bool:
    """WebUI 该不该对外广告全部档位 —— 由「本机实际装了什么」决定。

    不用上游的 `--tier auto`：它只看硬件、不看模型 —— CPU 机器哪怕 VLM 装齐了
    也只放开两档，GPU 机器哪怕只有小模型也放开四档（一选就报模型未就绪）。
    """
    small, vlm = models_ready()
    if not (small and vlm):
        return False
    return env_setup.vlm_engine() == "lmdeploy" or env_setup.path_is_ascii()


def resolve_tier(tier: str, *, where: str) -> str:
    """按档位把模型备齐；缺什么补什么，全部就绪时静默通过。"""
    blocker = env_setup.vlm_path_blocker()
    if tier in env_setup.VLM_TIERS and blocker is not None:
        print()
        print("  [冲突] 所选档位需要版面 VLM，但它无法在非英文路径下加载：")
        print(f"    {blocker}")
        print()
        print("  已自动改用 basic 档继续（纯文本 PDF 效果差不多）。")
        print(f"  如确实要 standard：先把文件夹移到纯英文路径，再重跑{where}。")
        tier = "basic"
        pkg_info.write_tier_choice(tier)

    profile = pkg_info.current_profile()
    if missing_modules(profile) or not models_ready_for(tier, profile):
        print()
        print(f"  所选档位（{tier}）组件还没齐，先补齐再继续。")
        if not bootstrap.ensure_ready(tier=tier, argv=["--tier", tier], ask_if_missing=False):
            print()
            print("  [失败] 组件未能补齐，请检查网络后重试；")
            print("         或改用菜单 [5] 手动补齐。")
            pause()
            return tier
    return tier


def menu() -> None:
    print()
    print("  [1] 打开网页界面 (WebUI)      ← 推荐，拖拽文件即可解析")
    print("  [2] 解析文件（命令行向导）")
    print("  [3] 打开 MinerU 命令行")
    print("  [4] 环境自检 / 模型校验")
    print("  [5] 检查并补齐缺失组件（依赖 + 模型）")
    print("  [6] 升级 MinerU（只换程序，不动模型）")
    print("  [7] CUDA 诊断（显卡 / 驱动 / 实算测试）")
    print("  [0] 退出")
    print()


# --------------------------------------------------------------------------
# [1] WebUI
# --------------------------------------------------------------------------
def action_webui() -> None:
    port = env_setup.find_free_port(7860)
    url = f"http://127.0.0.1:{port}"
    profile = pkg_info.current_profile()

    full = webui_full_tiers()
    tier = "standard" if full else "basic"
    if missing_modules(profile) or not models_ready_for(tier, profile):
        print()
        print(f"  补齐 {tier} 档所需组件…")
        if not bootstrap.ensure_ready(tier=tier, argv=["--tier", tier], ask_if_missing=False):
            print()
            print("  [失败] 组件未能补齐，请检查网络后重试；")
            print("         或改用菜单 [5] 手动补齐。")
            pause()
            return

    profile = pkg_info.current_profile()
    device = gpu.detect()
    print()
    print(LINE)
    print("  即将启动网页界面，浏览器会自动打开：")
    print(f"      {url}")
    print("  首次解析需要加载模型，可能要等几十秒。")
    print("  关闭时：回到本窗口按 Ctrl+C，或直接关掉本窗口。")
    if profile == "cuda":
        status = gpu.torch_status(PYTHON_EXE) or {}
        print(f"  CUDA 已启用：{status.get('device') or device.gpu_text}")
        print(f"      小模型走 Torch/CUDA，VLM 走 {env_setup.vlm_engine()}")
        print("      界面里选 standard 档即可用满 VLM；basic 档只跑小模型。")
    else:
        print("  未启用 CUDA 栈（通用模式）：小模型走 ONNX/DirectML，VLM 走 llama.cpp。")
    print(f"  档位在界面内切换：{' / '.join(pkg_info.webui_tier_names(want_all=full))}")
    if not full:
        if env_setup.vlm_path_blocker():
            print("  （本包路径含非英文字符且 VLM 引擎为 llama.cpp，故只开放这两档；")
            print("    移到纯英文路径或改用 CUDA/LMDeploy 后即可解锁 standard / advanced）")
        else:
            print("  （本机只装了 ONNX/Torch 小模型；菜单 [5] 可补下版面 VLM，")
            print("    之后就能在界面里选 standard / advanced）")
    print(LINE)
    print()
    run_mineru(
        [
            "mineru-kit",
            "webui",
            "--server-name",
            "127.0.0.1",
            "--server-port",
            str(port),
            "--output-dir",
            str(OUTPUT_DIR),
            # 参数名与取值都随上游变过（4.0.x: --api-server-tier standard；
            # 4.1.x: --tier advanced），由 pkg_info 现探，探不到就不传。
            *pkg_info.webui_tier_args(want_all=full),
        ]
    )
    pause()


# --------------------------------------------------------------------------
# [2] 解析向导
# --------------------------------------------------------------------------
def action_parse(argv: list[str] | None = None) -> None:
    print()
    print("  支持格式：PDF、png/jpg 等图片、doc/docx、ppt/pptx、xls/xlsx、")
    print("            epub、ofd、html、csv、rtf、odt/ods/odp、mhtml")
    print("  可以直接把文件从资源管理器拖进本窗口，或粘贴完整路径；")
    print("  多个文件/整个文件夹用空格分隔。")
    print()

    if argv:
        raw = " ".join(argv)
        print(f"  已接收参数：{raw}")
    else:
        raw = ask("  请输入文件或文件夹路径：")

    if not raw.strip():
        print("  [取消] 没有输入路径。")
        pause()
        return

    inputs: list[Path] = []
    for token in raw.replace('"', " ").replace("'", " ").split():
        path = Path(strip_quotes(token)).expanduser()
        if not path.exists():
            print(f"  [警告] 路径不存在，已跳过：{path}")
            continue
        inputs.append(path)
    if not inputs:
        print("  [取消] 没有有效路径。")
        pause()
        return

    print()
    tier = ask_tier(default=remembered_tier())
    pkg_info.write_tier_choice(tier)
    tier = resolve_tier(tier, where="本向导")

    print()
    print("  输出格式：")
    print("    [1] markdown     单文件 .md。图片以 base64 内联在正文里（默认）")
    print("                     体积大，适合只取文字、或整篇丢给 AI 读")
    print("    [2] zip          推荐。得到 markdown.md + images/ 图片文件，")
    print("                     正文用 images/xxx.jpg 相对路径引用，便于存档")
    print("    [3] middle_json  结构化 JSON，不含图片，适合二次开发")
    fmt_raw = ask("  请选择 [1/2/3]（回车=1）：", "1")
    fmt = {"1": "markdown", "2": "zip", "3": "middle_json"}.get(fmt_raw, fmt_raw)
    if fmt not in ("markdown", "middle_json", "zip"):
        fmt = "markdown"

    args = ["mineru-kit", "parse", *[str(p) for p in inputs], "-o", str(OUTPUT_DIR), "--tier", tier, "-f", fmt]
    print()
    print(f"  输出目录：{OUTPUT_DIR}")
    print(f"  执行：mineru-kit parse ... --tier {tier} -f {fmt}")
    code = run_mineru(args)
    if code == 0:
        print()
        print(f"  [完成] 结果已写入：{OUTPUT_DIR}")
    else:
        print()
        print(f"  [失败] 退出码 {code}，请查看上方日志（日志目录：{DATA_DIR / 'logs'}）")
    pause()


# --------------------------------------------------------------------------
# [3] 交互式命令行
# --------------------------------------------------------------------------
def action_shell() -> None:
    print()
    print("  已进入 MinerU 命令行（PATH 里已有 mineru / mineru-kit 等命令）。")
    print("  常用示例：")
    print("    mineru-kit parse 文档.pdf -o D:\\out --tier standard")
    print("    mineru-kit models verify --tier standard")
    print("    mineru-kit hardware info --json")
    print("    mineru-kit --help")
    print("  输入 exit 返回菜单。")
    print()
    env = env_setup.build_env()
    comspec = env.get("COMSPEC") or r"C:\Windows\System32\cmd.exe"
    try:
        subprocess.call([comspec, "/k"], env=env, cwd=str(ROOT))
    except KeyboardInterrupt:
        pass


# --------------------------------------------------------------------------
# [4] 自检
# --------------------------------------------------------------------------
def action_selfcheck() -> None:
    device = gpu.detect()
    profile = device.profile
    print()
    print(LINE)
    print("  环境自检")
    print(LINE)

    print(f"[1] 便携解释器   : {PYTHON_EXE}")
    print(f"                  存在={PYTHON_EXE.is_file()}  版本={sys.version.split()[0]}")

    try:
        ver = importlib.metadata.version("mineru")
        print(f"[2] mineru 版本   : {ver}")
    except Exception as exc:  # noqa: BLE001
        print(f"[2] mineru 版本   : 读取失败 ({exc})")
    for name, label in (("torch", "torch"), ("lmdeploy", "lmdeploy"), ("onnxruntime", "onnxruntime")):
        print(f"    {label:<14}: {pkg_info.package_version(name) or '未安装'}")

    print(f"[3] 关键依赖 ({profile}) :")
    for mod, label in required_modules(profile):
        try:
            __import__(mod)
            state = "OK"
        except Exception as exc:  # noqa: BLE001
            state = f"失败 ({type(exc).__name__}: {exc})"
        print(f"      {label:<24} {mod:<18} {state}")
    for mod, label in missing_soft(profile):
        print(f"      {label:<24} {mod:<18} 未安装（可退回 llama.cpp）")

    small, vlm = models_ready(profile)
    small_dir = pkg_info.resolve_dir(pkg_info.SMALL_DIRS[profile], pkg_info.SMALL_PATTERN)
    vlm_dir = pkg_info.resolve_dir(pkg_info.VLM_DIRS[profile], pkg_info.VLM_PATTERN)
    print("[4] 模型          :")
    print(f"      小模型 ({profile})   : {'就绪' if small else '缺失'}  {small_dir}")
    print(f"      版面 VLM ({profile}) : {'就绪' if vlm else '缺失'}  {vlm_dir}")
    print(f"      权重文件数        : 小模型 {pkg_info.weight_count(small_dir)} / VLM {pkg_info.weight_count(vlm_dir)}")
    print(f"      下载完成标记      : {'有' if pkg_info.download_marked() else '无'}")
    print(f"      模型总体积        : {human(dir_size(MODELS_DIR))}")

    print("[5] 路径隔离      :")
    for key in ("MINERU_HOME", "TEMP", "APPDATA", "LOCALAPPDATA", "CUDA_CACHE_PATH", "MODELSCOPE_CACHE"):
        value = os.environ.get(key, "(未设置)")
        inside = "包内 OK" if value != "(未设置)" and value.lower().startswith(str(ROOT).lower()) else "包外 !"
        print(f"      {key:<18} = {value}   [{inside}]")

    print("[6] 路径字符集    :")
    if env_setup.path_is_ascii():
        print("      纯 ASCII        : 是")
    else:
        print("      纯 ASCII        : 否")
        blocker = env_setup.vlm_path_blocker()
        print("      VLM 影响        : " + ("无（当前引擎为 LMDeploy，Python 侧读权重）" if blocker is None else blocker.replace("\n", "\n      ")))

    print("[7] GPU / CUDA    :")
    for line in gpu.report(PYTHON_EXE):
        print("      " + line)
    engine = env_setup.vlm_engine()
    if profile == "cuda":
        torch_ready = bool((gpu.torch_status(PYTHON_EXE) or {}).get("cuda"))
        if engine == "lmdeploy" and torch_ready:
            verdict = "LMDeploy + CUDA（就绪）"
        elif engine == "lmdeploy":
            verdict = "LMDeploy 已装但 torch 无 CUDA，standard 档会失败"
        else:
            verdict = "llama.cpp（LMDeploy 未装，VLM 走 Vulkan/CPU）"
    else:
        verdict = "llama.cpp（通用模式）"
    print(f"      VLM 引擎判定      : {verdict}")

    print("[8] 后端变量      :")
    backend = gpu.backend_env(device, has_lmdeploy=env_setup.has_module("lmdeploy"))
    for key, value in backend.items():
        print(f"      {key:<28} = {value}")
    for key in ("CUDA_VISIBLE_DEVICES", "MINERU_TORCH_INDEX"):
        print(f"      {key:<28} = {os.environ.get(key, '(未设置)')}")

    print("[9] WebUI 档位参数:")
    tier_flag = pkg_info.upstream_webui_tier_flag()
    if tier_flag is None:
        print("      识别失败        : 上游换了参数名，启动器将不传该参数（退回上游默认）")
    else:
        full_args = " ".join(pkg_info.webui_tier_args(want_all=True)) or "(不传)"
        basic_args = " ".join(pkg_info.webui_tier_args(want_all=False)) or "(不传)"
        print(f"      上限参数        : {tier_flag}")
        print(f"      模型装齐时      : {full_args}  -> 界面 {' / '.join(pkg_info.webui_tier_names(want_all=True))}")
        print(f"      只有小模型时    : {basic_args}  -> 界面 {' / '.join(pkg_info.webui_tier_names(want_all=False))}")

    print()
    print("[10] 用 MinerU 官方命令复核模型状态：")
    run_mineru(["mineru-kit", "models", "verify", "--tier", "standard"])

    print()
    print(LINE)
    print("  自检结束（要验证 CUDA 真能出算力，请用菜单 [7]）")
    print(LINE)
    pause()


# --------------------------------------------------------------------------
# [5] 补齐组件
# --------------------------------------------------------------------------
def action_download_models() -> None:
    profile = pkg_info.current_profile()
    print()
    print("  检查依赖与模型，缺失的部分自动补齐。")
    if profile == "cuda":
        print("  当前为 CUDA 模式：依赖走 mineru[full] + CUDA 版 torch（PyTorch 官方源）")
    else:
        print("  当前为通用模式：依赖走清华/阿里 PyPI 镜像；模型来自 ModelScope")
    print("  basic 档需要小模型（约 0.9 GB）；standard 档还需要版面 VLM（约 1.2 GB）。")
    print()
    tier = ask_tier(default=remembered_tier())
    pkg_info.write_tier_choice(tier)

    missing = missing_modules(profile)
    if missing:
        print()
        print(f"  缺少 {len(missing)} 个依赖：{', '.join(m for m, _ in missing)}")
        if not bootstrap.install_deps(profile):
            # CUDA 装不上时退回通用模式，别让用户卡死在这里
            if profile == "cuda":
                print("\n  [降级] CUDA 依赖未就绪，改用通用模式继续。")
                gpu.write_marker("generic")
                gpu.detect(refresh=True)
                profile = "generic"
                if not bootstrap.install_deps(profile):
                    print("\n  [失败] 依赖未装全，请检查网络后重试。")
                    pause()
                    return
            else:
                print("\n  [失败] 依赖未装全，请检查网络后重试。")
                pause()
                return
    if not models_ready_for(tier, profile):
        if not bootstrap.install_models(tier, profile):
            print("\n  [失败] 模型未下载完整，请检查网络后重试。")
            pause()
            return
    print()
    print("  [完成] 组件已就绪。")
    pause()


# --------------------------------------------------------------------------
# [6] 升级
# --------------------------------------------------------------------------
def action_upgrade() -> None:
    profile = pkg_info.current_profile()
    print()
    print(LINE)
    print("  升级 MinerU")
    print(LINE)
    print("  只替换包内的上游程序文件（几十 MB）。模型权重、output 里的结果、")
    print("  档位设置都不受影响；升级后会自动同步自写层的版本号与依赖清单，")
    print("  并复核 CUDA 栈是否仍然可用。")
    print()

    current = bootstrap.current_version() or "(读不到)"
    print(f"  当前版本 : {current}")
    print("  正在查询可安装的版本…")
    latest, versions = bootstrap.available_versions()
    if latest is None:
        print("  [失败] 查不到版本列表（多半是网络问题）。稍后可重试，或手动执行：")
        print(f'      "{PYTHON_EXE}" -m pip install --upgrade mineru==<版本>')
        print("      -i https://mirrors.aliyun.com/pypi/simple")
        pause()
        return
    print(f"  最新版本 : {latest}")
    if versions:
        shown = "、".join(versions[:12])
        print("  可选版本 : " + shown + ("…" if len(versions) > 12 else ""))
    print()

    raw = ask("  目标版本（回车={0}；q=取消）：".format(latest), latest)
    target = raw.strip().lstrip("vV")
    if target.lower() in ("q", "quit", "exit"):
        print("  [取消] 未做任何改动。")
        pause()
        return
    if not bootstrap.is_version_like(target):
        print(f"  [取消] 这不像版本号：{target}")
        pause()
        return
    if target == bootstrap.current_version():
        print(f"  当前已经是 {target}，无需升级。")
        pause()
        return
    if versions and target not in versions:
        print(f"  [警告] 版本列表里没有 {target}，可能是拼错了。")
        if ask("  仍要继续？(y/N)：", "n").lower() not in ("y", "yes"):
            print("  [取消] 未做任何改动。")
            pause()
            return
    if ask(f"  确认升级到 {target}？(y/N)：", "n").lower() not in ("y", "yes"):
        print("  [取消] 未做任何改动。")
        pause()
        return

    print()
    print("  需要联网（pip 走国内镜像）。升级期间请勿关闭本窗口。")
    if not bootstrap.upgrade_mineru(target, profile):
        print()
        print("  [失败] 升级未完成，环境仍是原来的版本。请检查网络后重试；")
        print("         若提示权限不足或被占用，请先关掉其他正在运行的 MinerU 窗口。")
        pause()
        return

    print()
    print(LINE)
    print("  升级完成，开始复核")
    print(LINE)

    print("[1] 冒烟测试：逐个导入命令入口（首次可能要十几秒）…")
    ok, notes = bootstrap.smoke_test()
    for note in notes:
        print("      " + note)
    if not ok:
        print()
        print("  [警告] 冒烟测试未通过 —— 新版可能改了模块结构，或依赖没装全。")
        print("         回退办法：菜单 [6] 里再装回旧版本，或执行")
        print(f'                   "{PYTHON_EXE}" -m pip install mineru=={current}')
        if current not in ("(读不到)", "(未安装)") and ask(
            f"         现在就自动回退到 {current}？(y/N)：", "n"
        ).lower() in ("y", "yes"):
            if bootstrap.upgrade_mineru(current, profile):
                print("         [完成] 已回退到 " + current)
            else:
                print("         [失败] 回退未成功，请手动处理。")
        pause()
        return

    print("[2] 同步自写层（版本号 + 依赖清单 + 文档）")
    for note in bootstrap.sync_self_layer(target):
        print("      " + note)

    print("[3] 校验模型清单是否跟上新版")
    same, issues = bootstrap.check_model_catalog()
    for note in issues:
        print("      " + note)
    if not same:
        print()
        print("  [注意] 新版换了模型，想用满全部档位得重下对应的那部分：")
        print("         菜单 [5] 选 standard 会自动补下。")

    if pkg_info.current_profile() == "cuda":
        print("[4] 复核 CUDA 栈")
        if bootstrap.torch_ok():
            status = gpu.torch_status(PYTHON_EXE) or {}
            print(f"      torch.cuda 可用：{status.get('device')}（torch {status.get('version')}）")
        else:
            print("      [警告] torch 升级后无法使用 CUDA，请跑菜单 [7] 诊断。")

    print()
    print(LINE)
    print(f"  已升级到 mineru {bootstrap.current_version()}")
    print("  建议接着跑一次菜单 [4] 环境自检，确认依赖与模型都正常。")
    print(LINE)
    pause()


# --------------------------------------------------------------------------
# [7] CUDA 诊断
# --------------------------------------------------------------------------
def action_gpu_diag() -> None:
    device = gpu.detect(refresh=True)
    print()
    print(LINE)
    print("  CUDA 诊断")
    print(LINE)
    for line in gpu.report(PYTHON_EXE, bench=False):
        print("  " + line)
    print(LINE)

    if device.profile == "cuda":
        status = gpu.torch_status(PYTHON_EXE)
        if status is None:
            print("  [待安装] 便携解释器或 torch 还没装好，先跑菜单 [5] 补齐，再做实算测试。")
        else:
            print("  正在跑一次真实 GPU 矩阵乘（验证算力通道，不只是 import 成功）…")
            result = gpu.cuda_bench(PYTHON_EXE)
            if result.get("ok"):
                print(f"  [通过] 2048×2048 矩阵乘 {result.get('ms')} ms/次 —— CUDA 真的能算")
                print("         WebUI 里选 standard 档即会用 VLM（LMDeploy）跑在这张卡上。")
            else:
                print(f"  [失败] {result.get('error')}")
                print("         常见原因：torch 是 CPU 版 / 驱动与 CUDA 版本不匹配 / 显存不足。")
                print("         可重跑菜单 [5] 重新安装 CUDA 版 torch。")
    else:
        print("  当前是通用模式：没有可用的 NVIDIA CUDA 环境。")
        print("  小模型走 ONNX/DirectML，VLM 走 llama.cpp（Vulkan 或 CPU）。")
        print("  装好 NVIDIA 驱动后，可在下面切换为 CUDA 模式。")

    print()
    print("  说明：CUDA 模式的小模型走 Torch，VLM 走 LMDeploy；")
    print("        两者都需要与驱动匹配的 CUDA 版 wheel，由本包自动安装。")
    print()

    if ask("  要切换部署模式吗？(y/N)：", "n").lower() in ("y", "yes"):
        target = ask("  输入 cuda 或 generic（回车=CUDA）：", "cuda").strip().lower()
        if target in gpu.PROFILES:
            if target == device.profile:
                print(f"  当前已经是 {target} 模式，未做改动。")
            else:
                gpu.write_marker(target)
                gpu.detect(refresh=True)
                print(f"  已记录为 {target} 模式。")
                print("  两种模式的模型格式不同（Torch/safetensors vs ONNX/GGUF），")
                print("  请跑一次菜单 [5] 补齐对应模型；依赖也会按新模式补齐。")
        else:
            print("  [取消] 只接受 cuda 或 generic。")
    pause()


# --------------------------------------------------------------------------
# 入口
# --------------------------------------------------------------------------
def main() -> int:
    env_setup.apply_env()
    env_setup.apply_safe_stdio()

    import uikit

    uikit.install()

    set_console_title()

    argv = sys.argv[1:]
    headless = bool(argv) and all(not a.startswith("-") for a in argv)
    default_tier = remembered_tier()

    def _choose() -> str:
        picked = ask_tier(first_run=True, default=default_tier)
        pkg_info.write_tier_choice(picked)
        return picked

    if not bootstrap.ensure_ready(
        tier=default_tier,
        argv=argv,
        tier_chooser=_choose,
        ask_if_missing=not headless,
    ):
        pause("  按回车键退出…")
        return 1

    if headless:
        banner()
        action_parse(argv)
        return 0

    while True:
        os.system("cls")
        banner()
        menu()
        choice = ask("  请选择 [0-7]（回车=1）：", "1")
        os.system("cls")

        if choice in ("1", "webui"):
            banner()
            action_webui()
        elif choice in ("2", "parse"):
            banner()
            action_parse()
        elif choice in ("3", "shell", "cli"):
            banner()
            action_shell()
        elif choice in ("4", "check"):
            action_selfcheck()
        elif choice in ("5", "models", "download"):
            banner()
            action_download_models()
        elif choice in ("6", "upgrade", "update"):
            banner()
            action_upgrade()
        elif choice in ("7", "gpu", "cuda"):
            action_gpu_diag()
        elif choice in ("0", "q", "quit", "exit"):
            print("\n  已退出。\n")
            return 0
        else:
            print(f"\n  [提示] 无效选择：{choice}")
            pause()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n\n  已中断退出。\n")
        sys.exit(130)
