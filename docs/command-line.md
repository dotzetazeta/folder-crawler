# Command line

| [Overview](../README.md) | [Library](library.md) | **Command line** | [Installation](installation.md) | [API reference](api-reference.md) |
|---|---|---|---|---|

- **Start:** [first steps](#first-steps) · [options for every command](#options-for-every-command) ·
  [exit status](#exit-status)
- **Commands:** [find](#find) · [move, copy](#move-and-copy) · [rename](#rename-and-rename-case) ·
  [undo](#undo) · [remove](#remove) · [dedupe](#dedupe) · [compare](#compare) ·
  [compress, extract](#compress-and-extract) · [clean](#clean-cache-and-remove-empty-dirs) ·
  [tree, stats](#tree-and-stats) · [strip, join, split](#strip-join-and-split)
- **Combine:** [chains and pipes](#chains-and-pipes)

## First steps

```bash
crawler find --root downloads
crawler find "*.pdf" --root downloads --dry-run --move-to papers
crawler find "*.pdf" --root downloads --move-to papers
crawler undo
```

`crawler -h` lists the commands. `crawler find -h` shows the options and examples of one.
Put patterns in quotes, or your shell replaces them before crawler sees them.

## Options for every command

They can stand before or after the command.

| Option | Does |
|---|---|
| `--root DIR` | works on this folder; repeat for more. Without it: the current folder |
| `--no-recursive` | leaves out the folders below |
| `--ignore-dir NAME` | leaves out folders with this name; repeat for more |
| `--default-ignores` | leaves out `.git`, `node_modules`, `.venv`, `dist` and the like |
| `--follow-symlinks` | enters linked folders |
| `--sort-by`, `--sort-order` | `name`, `type`, `date` or `size`; `asc` or `desc` |
| `--no-progress` | shows no progress meter |
| `-v`, `--verbose` | logs more |

Commands that change files also take `--dry-run`: it shows what would happen and changes nothing.

## Exit status

| Status | Means |
|---|---|
| 0 | everything worked |
| 1 | something failed, or `compare` found a difference |
| 2 | the command line is wrong |
| 130 | stopped with Ctrl+C |

When some files fail, the others go on. The failed ones are listed with the reason.

## find

```bash
crawler find "*.jpg" --root downloads --root project
crawler find --root downloads --category images video --min-size 10MB --max-size 2GB
crawler find --root downloads --ext pdf docx --modified-after 2024-01-01 --modified-before 2024-12-31
crawler find --root downloads --name invoice --sort-by date --sort-order desc
crawler find "OLD/*" --root downloads --ignore-case
crawler find --root downloads --regex "/20[0-9]{2}/"
crawler find --root project --ext log --contains "disk full"
```

The output is one path per line. For a table, or a file:

```bash
crawler find --root downloads --format csv --write-to files.csv --quiet
crawler find --root downloads --category documents --format json
```

With [ExifTool](installation.md#exiftool), search and show properties:

```bash
crawler find --root downloads --ext docx --property "Author=*acme*"
crawler find --root downloads --category images --format csv --show-property Model
```

Look inside `.zip`, `.tar.gz`, `.gz` and `.7z` files, then take one file out:

```bash
crawler find "*.txt" --root downloads --inside-archives  # .../good.zip!/in/one.txt
crawler extract downloads/good.zip --member in/one.txt --to texts
```

## move and copy

```bash
crawler move downloads/film.mp4 downloads/report.docx --to sorted
crawler copy project --to disk
crawler find --root downloads --category images --copy-to photos --subfolder "{taken:%Y/%m}" --if-exists rename
```

- `--if-exists` is `error` (nothing is moved), `skip`, `overwrite` or `rename` (`mail-01.pst`).
- `--subfolder` takes `{category}`, `{folder}`, `{extension}`, `{modified:%Y/%m}` or `{taken:%Y}`; see
  [Library](library.md#move-and-copy).

## rename and rename-case

```bash
crawler rename downloads/film.mp4 --to "{modified:%Y-%m-%d} {name}{extension}"
crawler rename downloads/a/IMG.jpg downloads/b/IMG.jpg --replace IMG photo
crawler rename "downloads/b/copy of IMG.jpg" --replace "\s+" _ --replace-regex
crawler rename-case downloads/report.docx --to pascal  # downloads/Report.docx
```

## undo

```bash
crawler move downloads/film.mp4 --to films
crawler undo
```

`crawler undo` takes back the last move or rename, also after you closed the window. Use it again for the
one before, up to 20. Copies, deleted files and replaced files are not restored. For this, crawler keeps the old
and new paths in a small file in your own account: `%LOCALAPPDATA%\folder-crawler` on Windows,
`~/Library/Application Support/folder-crawler` on macOS, `~/.local/state/folder-crawler` on Linux.

## remove

```bash
crawler remove downloads/film.mp4 --to-trash
crawler remove project/old.log
```

Without `--to-trash`, files and folders are deleted for good.

## dedupe

```bash
crawler dedupe --root downloads
crawler dedupe --root downloads --by name
crawler dedupe --root downloads --extras
crawler dedupe --root downloads --remove --keep newest --to-trash
crawler dedupe --root phone --copies-of library --remove
```

- Without `--remove` nothing is deleted. `--extras` prints only the files that `--remove` would delete.
- `--keep` is `oldest`, `newest`, `first` or `last`.
- `--copies-of` picks only files that another folder has already. Those in the other folder stay.

## compare

```powershell
crawler compare E:/backup --root D:/project
crawler compare E:/backup --root D:/project --default-ignores --json
```

It prints `missing:`, `extra:` and `different:` with a path, and ends with status 1 when there is any.

## compress and extract

```bash
crawler compress project.zip project
crawler compress project.tar.gz --root project --default-ignores
crawler compress old.log.gz project/old.log --remove-originals
crawler extract project.zip --to restored
crawler extract project.zip --to restored --if-exists overwrite
crawler extract project.zip --to large --max-size 50GB
crawler extract project.zip --to trusted --no-limits
```

`compress` without files packs the root. `extract` without `--to` unpacks next to the archive.
`.7z` files can be searched and unpacked with the [extra `7z`](installation.md#extras), but not written.

## clean-cache and remove-empty-dirs

```bash
crawler clean-cache --root project --dry-run
crawler clean-cache --root project
crawler remove-empty-dirs --root project
```

`.git` and Python environments are never touched.

## tree and stats

```bash
crawler tree --root project --max-depth 2 --show-size --hide-hidden
crawler tree --root project --write-to tree.md --quiet
crawler stats --root downloads
crawler stats --root downloads --json
```

## strip, join and split

```bash
crawler strip project/src/m.py --no-backup
crawler strip --root project --no-comments --no-sort-imports --no-format
crawler strip --root project --no-docstrings
crawler join code.txt --root project --ext py --extra-file README.md
crawler split code.txt --to restored
```

`strip` needs the [extra `python`](installation.md#extras), unless you pass both `--no-sort-imports` and
`--no-format`.

## Chains and pipes

`find`, `move`, `copy`, `rename`, `rename-case`, `compress` and `extract` can do more steps, in the order
you write them. Each step works on what the one before made.

```bash
crawler find "*.log" --root project --compress logs.zip --remove-originals --move-to archive
crawler find --root downloads --ext docx --copy-to disk --if-exists rename --replace report letter
crawler find --root downloads --ext mp4 --remove --to-trash
```

| Step | Hands on |
|---|---|
| `--move-to DIR`, `--copy-to DIR` | the new paths |
| `--rename-to PATTERN`, `--replace OLD NEW`, `--rename-case CASE` | the new paths |
| `--compress ARCHIVE` | the archive |
| `--remove` | nothing; it must be the last step |

Pipes work too. A command without files reads them from the pipe, one per line:

```powershell
crawler find --ext tmp --root D:/ | crawler remove --to-trash
crawler dedupe --root D:/photos --extras | crawler move --to D:/quarantine --if-exists rename
```
