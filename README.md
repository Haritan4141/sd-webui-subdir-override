# subdir_override

Extension for Stable Diffusion WebUI Forge - Classic.
It lets you type a subfolder name per run and moves saved images into that subfolder.

## Features

- Adds `Subdirectory override (this run only)` textbox to txt2img and img2img.
- Moves each saved image to `original_output_dir/<subfolder>/`.
- Avoids filename collisions with `_1`, `_2`, and so on.
- Fixes value per job at job start, so queued jobs do not mix destinations.

## Folder Name Rules

- Unicode names are accepted by the extension logic (for example Japanese names).
- Windows invalid chars `\ / : * ? " < > |` are replaced with `_`.
- `..` is removed.
- Leading and trailing spaces and `/` are trimmed.

## Usage

1. Enter a subfolder name in txt2img or img2img.
2. Click `Generate`.
3. Images are moved to the target subfolder under the normal output directory.

Example:

- Input: `projectA`
- Base output: `outputs\txt2img-images\2026-02-11`
- Final output: `outputs\txt2img-images\2026-02-11\projectA`

## Queue Behavior

- Each job uses the textbox value captured at that job start.
- If you change the textbox while job1 is running and queue job2, job1 destination does not change.

## Notes

- The extension moves files in `on_image_saved`.
- Textbox value is not auto-cleared to support queue workflows.
