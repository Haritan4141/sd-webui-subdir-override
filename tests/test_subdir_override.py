import importlib.util
import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from types import SimpleNamespace


SOURCE = Path(__file__).parents[1] / "scripts" / "subdir_override.py"


class _Params:
    def __init__(self, filename, p):
        self.filename = filename
        self.p = p


def _load_extension():
    """Load the extension with tiny stubs instead of Forge/Gradio imports."""

    fake_gradio = types.ModuleType("gradio")
    fake_gradio.Textbox = lambda **kwargs: kwargs

    fake_scripts = types.ModuleType("modules.scripts")

    class Script:
        pass

    fake_scripts.Script = Script
    fake_scripts.AlwaysVisible = object()

    callbacks = {}
    fake_callbacks = types.ModuleType("modules.script_callbacks")
    fake_callbacks.on_before_image_saved = lambda callback, **kwargs: callbacks.setdefault("before", callback)

    fake_modules = types.ModuleType("modules")
    fake_modules.__path__ = []
    fake_modules.script_callbacks = fake_callbacks
    fake_modules.scripts = fake_scripts

    saved = {name: sys.modules.get(name) for name in ("gradio", "modules", "modules.scripts", "modules.script_callbacks")}
    sys.modules["gradio"] = fake_gradio
    sys.modules["modules"] = fake_modules
    sys.modules["modules.scripts"] = fake_scripts
    sys.modules["modules.script_callbacks"] = fake_callbacks

    try:
        spec = importlib.util.spec_from_file_location("subdir_override_test_target", SOURCE)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        for name, original in saved.items():
            if original is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = original

    return module, callbacks


class SubdirOverrideTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.extension, cls.callbacks = _load_extension()

    def test_registers_before_image_saved_callback(self):
        self.assertIn("before", self.callbacks)
        self.assertIs(self.callbacks["before"], self.extension._on_before_image_saved)

    def test_before_process_binds_a_cleaned_value_per_job(self):
        script = self.extension.SubdirOverrideScript()
        p = SimpleNamespace()

        script.before_process(p, "  project..A  ")

        self.assertEqual(p._subdir_override_used, "projectA")

    def test_virtual_save_sets_image_and_sidecar_path_before_write(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir) / "outputs"
            base.mkdir()
            p = SimpleNamespace(_subdir_override_used="projectA")
            params = _Params(str(base / "00001-sample.png"), p)

            self.extension._on_before_image_saved(params)

            target = Path(params.filename)
            self.assertEqual(target.parent, base / "projectA")
            self.assertFalse((base / "00001-sample.png").exists())

            # This is the part Forge performs after the before-save callback.
            target.write_bytes(b"png")
            target.with_suffix(".txt").write_text("parameters", encoding="utf-8")
            self.assertEqual(target.read_bytes(), b"png")
            self.assertEqual(target.with_suffix(".txt").read_text(encoding="utf-8"), "parameters")

    def test_existing_numeric_image_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir) / "outputs"
            target_dir = base / "projectA"
            target_dir.mkdir(parents=True)
            existing = target_dir / "00001-sample.png"
            existing.write_bytes(b"old")
            p = SimpleNamespace(_subdir_override_used="projectA")
            params = _Params(str(base / "00001-sample.png"), p)

            self.extension._on_before_image_saved(params)

            self.assertEqual(Path(params.filename), target_dir / "00002-sample.png")
            self.assertEqual(existing.read_bytes(), b"old")

    def test_existing_nonnumeric_image_uses_suffix(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir) / "outputs"
            target_dir = base / "projectA"
            target_dir.mkdir(parents=True)
            (target_dir / "sample.png").write_bytes(b"old")
            p = SimpleNamespace(_subdir_override_used="projectA")
            params = _Params(str(base / "sample.png"), p)

            self.extension._on_before_image_saved(params)

            self.assertEqual(Path(params.filename), target_dir / "sample_1.png")

    def test_empty_value_is_a_noop(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            filename = str(Path(temp_dir) / "sample.png")
            params = _Params(filename, SimpleNamespace(_subdir_override_used="  "))

            self.extension._on_before_image_saved(params)

            self.assertEqual(params.filename, filename)
            self.assertEqual(list(Path(temp_dir).iterdir()), [])

    def test_windows_name_normalization(self):
        sanitize = self.extension._sanitize

        self.assertEqual(sanitize(" bad:name. "), "bad_name")
        self.assertEqual(sanitize(".."), "")
        self.assertEqual(sanitize("..."), "")
        self.assertEqual(sanitize("CON.txt"), "_CON.txt")
        self.assertEqual(sanitize("LPT1"), "_LPT1")
        self.assertEqual(sanitize("COM¹"), "_COM¹")
        self.assertEqual(sanitize("CONOUT$"), "_CONOUT$")
        self.assertNotIn("\\", sanitize(r"..\outside"))

    def test_japanese_names_and_queued_jobs_are_independent(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            script = self.extension.SubdirOverrideScript()
            first, second = SimpleNamespace(), SimpleNamespace()
            script.before_process(first, "風景テスト")
            script.before_process(second, "second")
            for job, name in ((first, "風景テスト"), (second, "second")):
                params = _Params(str(Path(temp_dir) / "00000.png"), job)
                self.extension._on_before_image_saved(params)
                self.assertEqual(Path(params.filename).parent.name, name)

    def test_path_traversal_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir) / "outputs"
            base.mkdir()

            with self.assertRaises(ValueError):
                self.extension._safe_destination_dir(str(base), "../outside")

    def test_existing_junction_or_symlink_escape_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            base = root / "outputs"
            outside = root / "outside"
            base.mkdir()
            outside.mkdir()
            escape = base / "escape"
            try:
                escape.symlink_to(outside, target_is_directory=True)
            except (OSError, NotImplementedError):
                if os.name != "nt":
                    self.skipTest("directory symlinks are unavailable")
                # Directory junctions do not require Windows symlink privileges.
                result = subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(escape), str(outside)], capture_output=True)
                if result.returncode:
                    self.skipTest("directory symlinks/junctions are unavailable")

            params = _Params(str(base / "sample.png"), SimpleNamespace(_subdir_override_used="escape"))
            self.extension._on_before_image_saved(params)

            self.assertEqual(params.filename, str(base / "sample.png"))
            self.assertFalse((outside / "sample.png").exists())


if __name__ == "__main__":
    unittest.main()
