"""Prepare package-owned profiles without replacing the active Python environment."""
from __future__ import annotations

import contextlib
import json
import msvcrt
import shutil
import subprocess
import time
from tempfile import TemporaryDirectory
from pathlib import Path

import gpu_info
import pkg_info
from env_setup import APP, DATA, LOGS, MATRIX, OUTPUT, PYTHON, ROOT, build_env, run_logged, save_json

INDEXES = (
    "https://mirrors.aliyun.com/pypi/simple",
    "https://pypi.tuna.tsinghua.edu.cn/simple",
    "https://pypi.org/simple",
)
CUDA_LOCK = ROOT / "requirements.cuda.lock"
BASE_LOCK = ROOT / "requirements.base.lock"
BOOT_LOG = LOGS / "bootstrap.log"


class SetupError(RuntimeError):
    pass


@contextlib.contextmanager
def setup_lock():
    with (DATA / "setup.lock").open("a+b") as stream:
        deadline = time.monotonic() + 600
        while True:
            try:
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise SetupError("等待其他 MinerU 安装进程超时。")
                time.sleep(0.5)
        try:
            yield
        finally:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)


def pip(exe: Path, env: dict, args: list[str], *, torch: bool = False) -> None:
    stamp = f"{exe.parent.name}-{time.time_ns()}"
    log = LOGS / f"pip-{stamp}.log"
    prefix = [str(exe), "-m", "pip", "--log", str(log), "install", "--no-input",
              "--retries", "2", "--timeout", "20", "--no-warn-script-location", "--progress-bar", "off"]
    if torch:
        prefix.append("--only-binary=:all:")
    sources = ("https://download.pytorch.org/whl/" + MATRIX["wheel_tag"],) if torch else INDEXES
    for index in sources:
        print(f"安装来源 {index}，日志 {log.name}", flush=True)
        if run_logged(prefix + ["--index-url", index, *args], env, BOOT_LOG) == 0:
            return
    raise SetupError(f"依赖安装失败，完整日志 {log}")


def versions(exe: Path, env: dict) -> dict:
    proc = subprocess.run([str(exe), "-B", str(APP / "pkg_info.py"), "--versions"],
                          env=env, text=True, encoding="utf-8", capture_output=True, timeout=30)
    if proc.returncode:
        raise SetupError(f"读取 {exe} 的安装版本失败：{proc.stderr}")
    return json.loads(proc.stdout)


def expected_cuda() -> dict[str, str]:
    return {name: f"{MATRIX[name]}+{MATRIX['wheel_tag']}" for name in ("torch", "torchvision")}


def validate(exe: Path, env: dict, profile: str) -> bool:
    return all(
        run_logged(cmd, env, BOOT_LOG, quiet=True) == 0 for cmd in (
            [str(exe), "-m", "pip", "check"],
            [str(exe), "-B", str(APP / "pkg_info.py"), "--imports", profile],
        )
    )


def install_dependencies(profile: str, version: str, values: dict, *, repair: bool = False) -> tuple[Path, bool]:
    exe = pkg_info.profile_python(profile, version)
    env = build_env(values, profile, exe)
    marker = exe.parent / ".portable-ready.json"
    if not exe.is_file():
        origin = PYTHON.parent
        previous = pkg_info.profile_python(profile, pkg_info.target_version())
        if previous != exe and (previous.parent / ".portable-ready.json").is_file():
            origin = previous.parent
        if profile == "cuda-full":
            cuda = pkg_info.profile_python("cuda", version)
            if (cuda.parent / ".portable-ready.json").is_file():
                origin = cuda.parent
        exe.parent.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".seed-", dir=exe.parent.parent) as temporary:
            stage = Path(temporary) / "python"
            shutil.copytree(origin, stage,
                            ignore=shutil.ignore_patterns(".portable-ready.json", ".sample-ok", "__pycache__"))
            # A previous release may have left an incomplete profile at this path.
            if exe.parent.exists():
                exe.parent.rename(exe.parent.with_name(f".incomplete-{exe.parent.name}-{time.time_ns()}"))
            stage.rename(exe.parent)
    installed = versions(exe, env)
    expected = {"mineru": version, **(expected_cuda() if profile != "cpu" else {})}
    opencv = "opencv-python-headless" if profile == "cuda-full" else "opencv-python"
    if profile == "cuda-full" and "opencv-python" in installed:
        obsolete = sorted({"opencv-python", "opencv-python-headless"} & installed.keys())
        if run_logged([str(exe), "-m", "pip", "uninstall", "-y", *obsolete], env, BOOT_LOG) != 0:
            raise SetupError(f"无法修复 full 环境的重复 OpenCV，详情见 {BOOT_LOG}")
        installed = versions(exe, env)
    required = {"modelscope", opencv}
    if profile != "cpu":
        required.update(("transformers", "accelerate", "safetensors"))
    if profile == "cuda-full":
        required.add("lmdeploy")
    matches = all(installed.get(name) == value for name, value in expected.items()) and required <= installed.keys()
    if matches and marker.is_file() and not repair:
        try:
            if json.loads(marker.read_text(encoding="utf-8")) == installed:
                return exe, False
        except ValueError:
            pass
    verified = matches and validate(exe, env, profile)
    if verified:
        if not marker.is_file():
            save_json(marker, installed)
            return exe, True
        save_json(marker, installed)
        return exe, False

    if "pip" not in installed and run_logged([str(exe), "-m", "ensurepip"], env, BOOT_LOG) != 0:
        raise SetupError("无法从便携 CPython 初始化 pip。")
    if not marker.is_file() and not (exe.parent / ".pip-upgraded").is_file():
        try:
            pip(exe, env, ["--upgrade", "pip"])
            (exe.parent / ".pip-upgraded").touch()
        except SetupError as exc:
            print(f"继续使用包内 pip。{exc}")

    constraints = ["-c", str(BASE_LOCK)] if version == MATRIX["mineru"] else []
    if profile != "cpu":
        wanted = expected_cuda()
        missing = [f"{name}=={value}" for name, value in wanted.items() if installed.get(name) != value]
        if missing:
            pip(exe, env, ["-c", str(CUDA_LOCK), *missing], torch=True)
        constraints += ["-c", str(CUDA_LOCK)]
    base = [f"mineru=={version}", "modelscope", opencv]
    if profile == "cpu" and version == MATRIX["mineru"]:
        base = ["-r", str(ROOT / "requirements.cpu.lock")]
    pip(exe, env, [*constraints, *base])
    if profile != "cpu":
        extra = "full" if profile == "cuda-full" else "torch"
        spec = ["-r", str(ROOT / f"requirements.{extra}.lock")] if version == MATRIX["mineru"] else [f"mineru[{extra}]=={version}"]
        pip(exe, env, [*constraints, *spec])
    installed = versions(exe, env)
    if (any(installed.get(name) != value for name, value in expected.items())
            or not required <= installed.keys() or not validate(exe, env, profile)):
        raise SetupError(f"{profile} 导入或依赖检查失败。详情见 {BOOT_LOG}。已下载的文件保留供排查。")
    save_json(marker, installed)
    return exe, True


def sample(exe: Path, profile: str, values: dict) -> None:
    """A real PDF smoke test at Basic, using the models already verified."""
    source = DATA / "temp" / "MinerU smoke test.pdf"
    destination = OUTPUT / "_smoke" / f"{profile}-{time.time_ns()}.md"
    destination.parent.mkdir(exist_ok=True)
    content = b"BT /F1 16 Tf 72 720 Td (MinerU CUDA portable smoke test) Tj ET\n"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"endstream",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for index, body in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf.extend(b"%d 0 obj\n" % index + body + b"\nendobj\n")
    xref = len(pdf)
    pdf.extend(b"xref\n0 6\n0000000000 65535 f \n")
    for offset in offsets:
        pdf.extend(b"%010d 00000 n \n" % offset)
    pdf.extend(b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % xref)
    source.write_bytes(pdf)
    args = pkg_info.cli_args(exe, "mineru-kit", "parse", str(source), "-o", str(destination),
                            "--tier", "basic", "-f", "markdown")
    if (run_logged(args, build_env(values, profile, exe), LOGS / "sample.log") != 0
            or not destination.is_file() or "portable smoke test" not in destination.read_text(encoding="utf-8")):
        raise SetupError(f"样本解析校验失败，见 {LOGS / 'sample.log'}")
    print(f"样本解析通过 {destination}")


def fallback(mode: str, report: dict, detail: str = "") -> str:
    reasons = " ".join(f"[{item['code']}] {item['message']} {item['detail']}" for item in report["errors"])
    message = f"CUDA 不可用，驱动 {report['driver_version'] or '未知'}。{reasons} {detail}".strip()
    with BOOT_LOG.open("a", encoding="utf-8") as log:
        log.write(message + "\n")
    if mode == "cuda":
        raise SetupError(message)
    print(f"{message}\n已回退 CPU，解析速度可能下降。")
    return "cpu"


def prepare(mode: str, tier: str, values: dict, *, need_models: bool = True,
            repair: bool = False, upgrade: str | None = None) -> tuple[str, Path, dict | None, bool | None]:
    profile = "cpu" if mode == "cpu" else ("cuda-full" if values.get("full") else "cuda")
    report = None
    with setup_lock():
        version = upgrade or pkg_info.target_version()
        if profile != "cpu":
            env = build_env(values, profile)
            physical = gpu_info.inventory(env)
            blocked = {"no_driver", "no_gpu", "driver_incompatible", "devices_hidden"}
            if any(item["code"] in blocked for item in physical["errors"]):
                report = gpu_info.check(env, pkg_info.profile_python(profile, version), physical)
                if not report["cuda_available"]:
                    profile = fallback(mode, report)
            if profile != "cpu":
                try:
                    exe, fresh = install_dependencies(profile, version, values, repair=repair or bool(upgrade))
                except SetupError as exc:
                    report = gpu_info.check(env, pkg_info.profile_python(profile, version))
                    if upgrade:
                        raise
                    profile = fallback(mode, report, str(exc))
                else:
                    report = gpu_info.check(build_env(values, profile, exe), exe)
                    if not report["cuda_available"]:
                        profile = fallback("cuda" if upgrade else mode, report)
        if profile == "cpu":
            exe, fresh = install_dependencies(profile, version, values, repair=repair or bool(upgrade))
        ready = None
        if need_models:
            ready = pkg_info.model_step(exe, profile, tier, values)
            if not ready:
                print(f"补齐 {profile} / {tier} 缺失模型，现存文件和 provider 缓存会被复用。")
                ready = pkg_info.model_step(exe, profile, tier, values, download=True) and pkg_info.model_step(
                    exe, profile, tier, values)
                if not ready:
                    raise SetupError(f"模型未通过校验，详情见 {LOGS / 'models.log'}")
            smoke_marker = exe.parent / ".sample-ok"
            if fresh or upgrade or repair or not smoke_marker.is_file():
                sample(exe, profile, values)
                smoke_marker.touch()
        if upgrade:
            save_json(pkg_info.VERSION_FILE, {"mineru": version})
        return profile, exe, report, ready
