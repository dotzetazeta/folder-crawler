# Installation

| [Overview](../README.md) | [Library](library.md) | [Command line](command-line.md) | **Installation** | [API reference](api-reference.md) |
|---|---|---|---|---|

- **Install:** [the package](#the-package) · [extras](#extras) · [ExifTool](#exiftool)
- **Help:** [when something is not found](#when-something-is-not-found)

## The package

You need Python 3.10 or newer.

```bash
pip install folder-crawler
```

This installs the package `crawler`, the command `crawler`, and
[Send2Trash](https://pypi.org/project/Send2Trash/), which moves files to the recycle bin.

If you only want the command, [pipx](https://pipx.pypa.io/) keeps it apart from your other packages:

```bash
pipx install folder-crawler
```

## Extras

| Extra | Adds | You need it to |
|---|---|---|
| `python` | [Black](https://pypi.org/project/black/), [isort](https://pypi.org/project/isort/) | format code and sort imports after `strip()` |
| `7z` | [py7zr](https://pypi.org/project/py7zr/) | search and unpack `.7z` files |
| `deflate64` | [inflate64](https://pypi.org/project/inflate64/) | unpack large zip files made by Windows Explorer |

```bash
pip install "folder-crawler[7z]"
pip install "folder-crawler[all]"  # all of them
```

## ExifTool

[ExifTool](https://exiftool.org/) reads the properties of files: author, camera, page count, the date
a photo was taken. You need it for `properties=`, `{taken}` and `read_properties()`, and for nothing else.

| System | Command |
|---|---|
| Windows | `winget install OliverBetz.ExifTool` |
| macOS | `brew install exiftool` |
| Debian, Ubuntu | `sudo apt install libimage-exiftool-perl` |

The package finds ExifTool when its folder is in `PATH`. Check it in a new terminal:

```bash
exiftool -ver
```

## When something is not found

| Message | Do this |
|---|---|
| `crawler` is not a command | run `python -m crawler`, or add Python's `Scripts` folder to `PATH` |
| ExifTool was not found in PATH | install it as above, then open a new terminal |
| Black or isort is not installed | install the extra `python`, or pass `format=False` and `sort_imports=False` |
| Reading .7z files needs py7zr | install the extra `7z` |
| unsupported compression method Deflate64 | install the extra `deflate64` |
