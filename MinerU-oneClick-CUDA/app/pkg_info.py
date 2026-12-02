"""Version, installation inventory, and official model verification."""
from __future__ import annotations

import importlib
import importlib.metadata as md
import json
import re
from pathlib import Path

from env_setup import APP, DATA, LOGS, MATRIX, RUNTIME, build_env, run_logged

COMMANDS = (
    "mineru", "mineru-kit", "mineru-api", "mineru-webui", "mineru-models-download",
    "mineru-openai-server", "mineru-router",
)
VERSION_FILE = DATA / "mineru-version.json"
VERSION_PATTERN = re.compile(r"4\.\d+\.\d+\Z")


def target_version() -> str:
    if not VERSION_FILE.is_file():
        return MATRIX["mineru"]
    result = json.loads(VERSION_FILE.read_text(encoding="utf-8"))["mineru"]
    if not VERSION_PATTERN.fullmatch(result):
        raise ValueError("data/mineru-version.json 中的版本无效。")
    return result


def profile_python(profile: str, version: str) -> Path:
    return RUNTIME / "profiles" / f"{profile}-{version}" / "python.exe"


def distributions() -> dict[str, str]:
    return {re.sub(r"[-_.]+", "-", item.metadata["Name"]).lower(): item.version
            for item in md.distributions() if item.metadata["Name"]}


def validate_imports(profile: str) -> None:
    modules = ["mineru", "onnxruntime", "docvortex", "cv2", "gradio", "mineru_llama_cpp"]
    if profile != "cpu":
        modules.extend(("torch", "torchvision", "transformers", "accelerate", "safetensors"))
    if profile == "cuda-full":
        modules.extend(("lmdeploy", "lmdeploy.turbomind"))
    for module in modules:
        importlib.import_module(module)
    entries = {ep.name: ep for ep in md.distribution("mineru").entry_points if ep.group == "console_scripts"}
    for name in COMMANDS:
        if not callable(entries[name].load()):
            raise RuntimeError(f"Invalid MinerU entry point: {name}")


def cli_args(exe: Path, *args: str) -> list[str]:
    return [str(exe), "-B", str(APP / "cli.py"), *args]


def model_worker(deployment: str, source: str | None = None) -> bool:
    from mineru.model.download import download_model_files, download_model_repo, verify_model_repo
    from mineru.model.registry import model_repos_for_tier

    extras = {
        "MinerU-4_models_torch": (
            "Layout/PP-DocLayoutV2/config.json", "Layout/PP-DocLayoutV2/model.safetensors",
            "Layout/PP-DocLayoutV2/preprocessor_config.json",
            "OCR/paddleocr/ch_PP-OCRv6_tiny_det_infer.safetensors",
            "OCR/paddleocr/ch_PP-OCRv6_small_rec_infer.safetensors", "OCR/paddleocr/seal_PP-OCRv4_det_infer.pth",
        ),
        "MinerU2.5-Pro-2605-1.2B": (
            "added_tokens.json", "chat_template.jinja", "config.json", "generation_config.json", "merges.txt",
            "model.safetensors", "preprocessor_config.json", "special_tokens_map.json", "tokenizer.json",
            "tokenizer_config.json", "vocab.json",
        ),
    }
    ready = True
    for repo in model_repos_for_tier(deployment):
        # Use the registry paths for the installed release, including the GGUF files.
        # The additional names cover upstream entries that are directory-level paths.
        root = repo.local_dir()
        def missing_files() -> list[str]:
            candidates = set(repo.paths.values()) | set(extras.get(repo.name, ()))
            return sorted(name for name in candidates if (Path(name).suffix or not (root / name).is_dir())
                          and (not (root / name).is_file() or (root / name).stat().st_size == 0))

        state = verify_model_repo(repo)
        missing = sorted(set(state.missing_paths + missing_files()))
        if not missing:
            print(f"{repo.name} OK {root}", flush=True)
            continue
        print(f"{repo.name} 缺失 {', '.join(missing)}", flush=True)
        if source is not None:
            if repo.download_mode == "full" and not state.ready:
                download_model_repo(repo, source=source)
            else:
                download_model_files(repo, missing, source=source)
            state = verify_model_repo(repo)
            missing = sorted(set(state.missing_paths + missing_files()))
            if missing:
                print(f"{repo.name} 补齐后仍缺失 {', '.join(missing)}", flush=True)
        ready = ready and not missing
    return ready


def model_step(exe: Path, profile: str, tier: str, values: dict, *, download: bool = False) -> bool:
    env = build_env(values, profile, exe)
    deployment = "standard" if tier in ("standard", "advanced") else "basic"
    command = [str(exe), "-B", str(APP / "pkg_info.py"), "--models", deployment]
    sources = ("modelscope", "huggingface") if download else (None,)
    for source in sources:
        if run_logged(command + ([source] if source else []), env,
                      LOGS / "models.log", quiet=not download) == 0:
            return True
    return False


if __name__ == "__main__":
    import sys

    if sys.argv[1:] == ["--versions"]:
        print(json.dumps(distributions()))
    elif len(sys.argv) == 3 and sys.argv[1] == "--imports":
        validate_imports(sys.argv[2])
    elif len(sys.argv) in (3, 4) and sys.argv[1] == "--models":
        raise SystemExit(0 if model_worker(*sys.argv[2:]) else 1)
    else:
        raise SystemExit(2)
