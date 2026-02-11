import os
import re
import shutil
import threading

import gradio as gr

from modules import script_callbacks, scripts


_move_lock = threading.Lock()


def _sanitize(name: str) -> str:
    name = (name or "").strip()
    name = name.replace("..", "")
    name = re.sub(r'[\\/:*?"<>|]', "_", name)
    name = name.strip("/ ").strip()
    return name


def _unique_path(path: str) -> str:
    if not os.path.exists(path):
        return path

    root, ext = os.path.splitext(path)
    i = 1
    while True:
        candidate = f"{root}_{i}{ext}"
        if not os.path.exists(candidate):
            return candidate
        i += 1


def _on_image_saved(params):
    src = getattr(params, "filename", None)
    if not src or not os.path.isfile(src):
        return

    p = getattr(params, "p", None)
    subdir = _sanitize(getattr(p, "_subdir_override_used", "")) if p else ""
    if not subdir:
        return

    base_dir = os.path.dirname(src)
    dst_dir = os.path.join(base_dir, subdir)

    try:
        with _move_lock:
            os.makedirs(dst_dir, exist_ok=True)
            dst = _unique_path(os.path.join(dst_dir, os.path.basename(src)))
            shutil.move(src, dst)
    except Exception as e:
        print(f"[subdir_override] move failed: {e}")


class SubdirOverrideScript(scripts.Script):
    sorting_priority = -10

    def title(self):
        return "Subdirectory override"

    def show(self, is_img2img):
        return scripts.AlwaysVisible

    def ui(self, is_img2img):
        tab = "img2img" if is_img2img else "txt2img"
        textbox = gr.Textbox(
            label="Subdirectory override (this run only)",
            placeholder="examples: projectA / 2026-02-11 / Japanese folder names are OK",
            lines=1,
            elem_id=f"subdir_override_{tab}",
        )
        return [textbox]

    def before_process(self, p, subdir_override_value):
        # This value is bound to the queued job's script args.
        p._subdir_override_used = _sanitize(subdir_override_value)


script_callbacks.on_image_saved(_on_image_saved)
