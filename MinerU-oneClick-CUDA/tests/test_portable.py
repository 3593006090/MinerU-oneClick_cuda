"""Regression tests for portable launch, selection and model repair contracts."""
from contextlib import nullcontext
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import bootstrap
import env_setup
import gpu_info
import launcher


class PortableTests(unittest.TestCase):
    def test_paths_keep_spaces_and_chinese(self):
        with tempfile.TemporaryDirectory(dir=env_setup.DATA / "temp") as work:
            directory = Path(work)
            files = [directory / name for name in ("two words.pdf", "中文 文件.pdf")]
            for file in files:
                file.touch()
            with (patch.object(launcher, "show_ready", return_value=("cpu", Path("python.exe"))),
                  patch.object(launcher, "invoke", return_value=0) as invoke):
                self.assertEqual(0, launcher.parse_paths(list(map(str, files)), "cpu", {}, "basic", directory, "markdown"))
                self.assertEqual(invoke.call_args.args[3][2:4], list(map(str, files)))

    def test_native_vlm_path_falls_back(self):
        with patch.object(env_setup, "ROOT", Path("D:/便携 包")):
            self.assertEqual("basic", launcher.tier_for_path("standard"))

    def test_visibility_mask_is_only_replaced_when_configured(self):
        with patch.dict(os.environ, {"CUDA_VISIBLE_DEVICES": "3", "PYTHONPATH": "bad",
                                    "PYTHONHOME": "bad", "MINERU_CONFIG": "bad"}):
            env = env_setup.build_env({"cuda_visible_devices": None}, "cpu")
            self.assertEqual(env["CUDA_VISIBLE_DEVICES"], "3")
            self.assertNotIn("PYTHONPATH", env)
            self.assertNotIn("PYTHONHOME", env)
            self.assertNotIn("MINERU_CONFIG", env)
            self.assertEqual(env["MINERU_MODEL_ONNX_DEVICE"], "cpu")
            self.assertEqual(env["MINERU_LLAMA_CPP_BACKEND"], "cpu")
            self.assertEqual(env_setup.build_env({"cuda_visible_devices": "1"})["CUDA_VISIBLE_DEVICES"], "1")

    def test_no_gpu_force_fails_and_auto_uses_cpu(self):
        report = {"driver_version": None, "cuda_available": False, "errors": []}
        gpu_info.issue(report, "no_gpu")
        with (patch.object(bootstrap, "setup_lock", return_value=nullcontext()),
              patch.object(gpu_info, "inventory", return_value=report),
              patch.object(gpu_info, "check", return_value=report),
              patch.object(bootstrap, "install_dependencies", return_value=(Path("python.exe"), False)) as install):
            with self.assertRaisesRegex(bootstrap.SetupError, "no_gpu"):
                bootstrap.prepare("cuda", "basic", {}, need_models=False)
            self.assertEqual(install.call_count, 0)
            self.assertEqual(bootstrap.prepare("auto", "basic", {}, need_models=False)[0], "cpu")
            self.assertEqual(install.call_args.args[0], "cpu")

    def test_upgrade_only_activates_after_model_and_sample_checks(self):
        with (tempfile.TemporaryDirectory(dir=env_setup.DATA / "temp") as work,
              patch.object(bootstrap, "setup_lock", side_effect=nullcontext),
              patch.object(bootstrap, "install_dependencies", return_value=(Path(work) / "python.exe", True)),
              patch.object(bootstrap.pkg_info, "model_step", return_value=True),
              patch.object(bootstrap, "sample", side_effect=bootstrap.SetupError("sample failed")) as sample,
              patch.object(bootstrap, "save_json") as save):
            with self.assertRaisesRegex(bootstrap.SetupError, "sample failed"):
                bootstrap.prepare("cpu", "basic", {}, upgrade="4.1.4")
            save.assert_not_called()
            sample.side_effect = None
            bootstrap.prepare("cpu", "basic", {}, upgrade="4.1.4")
            save.assert_called_once_with(bootstrap.pkg_info.VERSION_FILE, {"mineru": "4.1.4"})

    def test_interrupted_profile_copy_is_not_published(self):
        with tempfile.TemporaryDirectory(dir=env_setup.DATA / "temp") as work:
            target = Path(work) / "profiles" / "cpu-4.1.3" / "python.exe"

            def interrupt(_source, stage, **_kwargs):
                stage.mkdir()
                (stage / "python.exe").touch()
                raise OSError("interrupted copy")

            with (patch.object(bootstrap.pkg_info, "profile_python", return_value=target),
                  patch.object(bootstrap.shutil, "copytree", side_effect=interrupt)):
                with self.assertRaisesRegex(OSError, "interrupted copy"):
                    bootstrap.install_dependencies("cpu", "4.1.3", {})
            self.assertFalse(target.parent.exists())
            self.assertEqual(list(target.parent.parent.iterdir()), [])

    def test_gpu_error_categories(self):
        for text, reason in (
            ("CUDA out of memory", "out_of_memory"),
            ("[WinError 126] c10_cuda.dll", "dll_missing"),
            ("NVIDIA driver too old", "driver_incompatible"),
            ("Found no NVIDIA driver on your system", "no_driver"),
            ("CUDA initialization error", "init_failed"),
        ):
            with self.subTest(reason=reason):
                self.assertEqual(gpu_info.classify(text), reason)


if __name__ == "__main__":
    env_setup.build_env()
    unittest.main()
