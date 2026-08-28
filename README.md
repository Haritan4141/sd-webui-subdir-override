# subdir_override

Extension for Stable Diffusion WebUI Forge - Classic and Forge Neo.
It lets you type a subfolder name per run and saves the image directly into
that subfolder.

## Features

- Adds `Subdirectory override (this run only)` textbox to txt2img and img2img.
- Sets the final output path before Forge writes the image, so PNG metadata,
  optional `.txt` sidecars, `save_image()` return values, and the Gallery all
  refer to the same path.
- Avoids filename collisions with `_1`, `_2`, and so on.
- Fixes value per job at job start, so queued jobs do not mix destinations.

## Folder Name Rules

- Unicode names are accepted by the extension logic (for example Japanese names).
- Windows invalid chars `\ / : * ? " < > |` are replaced with `_`.
- Control characters are replaced with `_` and `..` is removed.
- Leading/trailing spaces and trailing dots are removed.
- Windows device names such as `CON`, `PRN`, `NUL`, `COM1`, and `LPT1` are
  prefixed with `_`.
- An empty result is a no-op and keeps Forge's normal output path.
- The resolved destination must remain strictly below the normal output
  directory; existing junctions/symlinks that escape that directory are
  refused.

## Usage

1. Enter a subfolder name in txt2img or img2img.
2. Click `Generate`.
3. Images are written to the target subfolder under the normal output directory.

Example:

- Input: `projectA`
- Base output: `outputs\txt2img-images\2026-02-11`
- Final output: `outputs\txt2img-images\2026-02-11\projectA`

## Queue Behavior

- Each job uses the textbox value captured at that job start.
- If you change the textbox while job1 is running and queue job2, job1 destination does not change.

## Notes

- The extension changes `ImageSaveParams.filename` in
  `on_before_image_saved`, before the image is written.
- It does not overwrite an existing image selected by the extension; numeric
  names continue the destination folder's sequence and nonnumeric names use a
  suffix.
- Textbox value is not auto-cleared to support queue workflows.

## Installation location

For Forge Neo launched with a separate `--data-dir`, install this extension
under that data directory's `extensions\subdir_override` folder. For example:

```text
D:\ForgeData\extensions\subdir_override
```

The extension uses only the public `Script`, `ImageSaveParams`, and
`on_before_image_saved` callback contracts shared by Classic and Neo. It does
not patch `FilenameGenerator`.

The path and sequence checks are process-local. They are sufficient for the
normal single Forge process, but they are not a full inter-process locking
scheme if multiple Forge processes write to the same output directory.

## Tests

The repository includes dependency-free stub tests. They exercise the
before-save path assignment, virtual PNG/sidecar save, sequence collision
handling, empty values, Windows-name normalization, traversal rejection, and
symlink/junction escape rejection:

```text
python -m unittest discover -s tests -v
```
