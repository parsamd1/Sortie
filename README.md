# Sortie

Sorts the files in a folder, subfolders included, into sensible subfolders. You see a preview before anything moves, and every run can be undone.

> **Status: v0.1, rule-based.** Files are grouped by name and type (Images, Documents, Screenshots…). AI grouping that reads file contents is coming in v0.2. It will use **your own** Claude API key, and a privacy notice will explain exactly what is sent.

## Quick start

Requires Python 3.10+ on macOS (Linux should work too).

```bash
git clone <this repo>
cd sortie
pip install -e .              # installs the `sortie` command

# Try it safely on a fake messy folder first:
python3 scripts/make_demo_folder.py demo-downloads
sortie organize demo-downloads --dry-run
```

## Usage

```bash
sortie organize ~/Downloads             # show the plan, then ask before moving
sortie organize ~/Downloads --dry-run   # only show the plan
sortie organize ~/Downloads --mode full # also reorganize files inside subfolders
sortie undo ~/Downloads                 # put everything back from the last run
sortie history ~/Downloads              # list past runs
```

| Option | Meaning |
|---|---|
| `--mode respect` *(default)* | Keeps the folders you made. Only loose files, and files inside generic folders like "untitled folder" or "Misc", get organized. |
| `--mode full` | Reorganizes every file in every subfolder. |
| `--min-group N` | Doesn't create a new folder for fewer than N files (default 2). |
| `--exclude PATTERN` | Leaves matching files or folders alone. Can be repeated. |
| `--yes` | Skips the confirmation question. |
| `--show-all` | Lists every file in the preview. |

### Keeping things out: `.sortieignore`

Put a `.sortieignore` file in the folder you organize:

```
# never touch these
Thesis
Taxes 2025/
*.tmp
```

## Safety

- **Nothing is ever deleted or overwritten.** Files are only moved within the folder you chose. If a name is taken, the file becomes `name (2).ext`.
- **Preview first.** Nothing moves until you confirm.
- **Undo.** Every move is logged as it happens in `<folder>/.sortie/history/`, so even an interrupted run can be undone.
- **Things it never touches:**
  - code projects (anything with `.git`, `package.json`, `pyproject.toml`…)
  - Photos, Music and other app libraries
  - hidden files, symbolic links and other disks
- **Apps are moved whole.** `.app`, `.pages` and other macOS packages are moved as one item and never opened.
- **Folders it refuses to organize:** your whole home folder, `/`, system folders and `~/Library`.
- **Empty folders.** Folders left empty after a run are removed, and undo recreates them. The only file ever deleted is Finder's own `.DS_Store`, which Finder recreates on its own.

## Development

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT. See [LICENSE](LICENSE).

## Code layout

`scanner` (walks the folder) → `categories` (rules) → `planner` (who goes where) → `preview` → `executor` (move, log, undo). The planner takes the grouping function as a parameter, which is where the AI plugs in for v0.2.
