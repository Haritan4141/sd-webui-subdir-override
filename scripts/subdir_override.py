import os
import re
import threading

import gradio as gr

from modules import script_callbacks, scripts


_path_lock = threading.Lock()

_WINDOWS_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    "CONIN$",
    "CONOUT$",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
    *(f"{prefix}{digit}" for prefix in ("COM", "LPT") for digit in "¹²³"),
}


def _is_windows_reserved_name(name: str) -> bool:
    """Return whether *name* is a Windows device name.

    Windows reserves the device name even when an extension is appended (for
    example ``CON.txt``), so only the part before the first dot is examined.
    """

    stem = name.split(".", 1)[0].rstrip(" .").upper()
    return stem in _WINDOWS_RESERVED_NAMES


def _sanitize(name: str) -> str:
    """Normalize a single Windows folder-name component.

    Separators are replaced rather than interpreted as path components.  An
    empty result means that the caller should leave the original save path
    unchanged.  Reserved device names are prefixed so that a user can still
    recognize the requested name without creating an unsafe Windows path.
    """

    name = (name or "").strip()
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", name)
    # Keep the original extension's traversal-resistant behavior for names
    # containing two dots while the separator replacement above prevents a
    # component from becoming a path.
    name = name.replace("..", "")
    # Dots at the end are invalid on Windows.  This also turns '.', '..', and
    # strings made only of dots/spaces into the empty/no-op value.
    name = name.rstrip(" .")
    if not name:
        return ""

    if _is_windows_reserved_name(name):
        name = f"_{name}"

    return name


def _path_is_within(root: str, candidate: str) -> bool:
    """Check that *candidate* is strictly below *root* after resolution."""

    try:
        root = os.path.normcase(os.path.realpath(os.path.abspath(root)))
        candidate = os.path.normcase(os.path.realpath(os.path.abspath(candidate)))
        return candidate != root and os.path.commonpath((root, candidate)) == root
    except (OSError, ValueError):
        # ValueError covers different Windows drives (and malformed paths).
        return False


def _safe_destination_dir(base_dir: str, subdir: str) -> str:
    """Resolve a destination below *base_dir*, rejecting junction escapes."""

    base_root = os.path.realpath(os.path.abspath(base_dir))
    candidate = os.path.join(base_root, subdir)
    resolved = os.path.realpath(candidate)
    if not _path_is_within(base_root, resolved):
        raise ValueError("subdirectory resolves outside the image output directory")
    return resolved


def _unique_path(path: str) -> str:
    # lexists() also treats a broken symlink as occupied, so a stale link is
    # never replaced by a generated image.
    if not os.path.lexists(path):
        return path

    root, ext = os.path.splitext(path)
    i = 1
    while True:
        candidate = f"{root}_{i}{ext}"
        if not os.path.lexists(candidate):
            return candidate
        i += 1


def _next_seq_path(dst_dir: str, original_name: str) -> str:
    stem, ext = os.path.splitext(original_name)
    m = re.match(r"^(\d+)(.*)$", stem)
    if not m:
        return _unique_path(os.path.join(dst_dir, original_name))

    original_num, rest = m.groups()
    width = len(original_num)
    max_num = -1
    seq_pattern = re.compile(r"^(\d+)(?:[-._].*)?$")

    for name in os.listdir(dst_dir):
        other_stem, other_ext = os.path.splitext(name)
        if other_ext.lower() != ext.lower():
            continue
        n = seq_pattern.match(other_stem)
        if n:
            max_num = max(max_num, int(n.group(1)))

    next_num = max_num + 1
    candidate = f"{next_num:0{width}d}{rest}{ext}"
    return _unique_path(os.path.join(dst_dir, candidate))


def _on_before_image_saved(params):
    """Choose the final path before Forge writes the image and sidecar."""

    p = getattr(params, "p", None)
    subdir = _sanitize(getattr(p, "_subdir_override_used", "")) if p else ""
    if not subdir:
        return

    try:
        src = getattr(params, "filename", None)
        if not src:
            return

        # Forge supplies an output filename before saving.  Resolve the
        # source directory first so an existing junction cannot redirect the
        # destination outside the normal output tree.
        src = os.path.abspath(os.fspath(src))
        base_dir = os.path.dirname(src)
        dst_dir = _safe_destination_dir(base_dir, subdir)

        with _path_lock:
            os.makedirs(dst_dir, exist_ok=True)
            # Re-resolve after creating the directory.  This catches an
            # existing junction and protects against a directory replacement
            # between the first check and os.makedirs().
            if not _path_is_within(base_dir, dst_dir):
                raise ValueError("destination directory resolves outside the image output directory")
            dst = _next_seq_path(dst_dir, os.path.basename(src))
            params.filename = dst
    except Exception as e:
        # Leave params.filename unchanged on any safety or filesystem error;
        # Forge then saves to its normal output path instead of failing a job.
        print(f"[subdir_override] destination unchanged: {e}")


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


script_callbacks.on_before_image_saved(_on_before_image_saved)
