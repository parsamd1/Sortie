# Sortie

Sorts the files in a folder, subfolders included, into sensible subfolders. You see a preview before anything moves, and every run can be undone.

Sortie works in two ways:
- **Rule mode (offline).** Groups files by name and type: Images, Documents, Screenshots…
- **AI mode (`--ai`).** Claude reads short excerpts of your files and groups them by what they're about: *Apartment Lease*, *Job Applications*, *Italy Trip – July 2026*. It runs on **your own** Claude API key, so you pay Anthropic directly for what you use, and Sortie's authors receive nothing.

> **Using AI mode? Read the [privacy notice](PRIVACY.md) first.** It explains exactly what is sent to Anthropic and what never is. Sortie also shows a summary and asks for your consent the first time you use AI on a folder.

## Quick start

Requires Python 3.10+ on macOS (Linux should work too).

```bash
git clone https://github.com/parsamd1/sortie.git
cd sortie
python3 -m venv .venv             # a private Python setup for Sortie, inside this folder
source .venv/bin/activate         # use it in this terminal window
pip install -e ".[ai]"            # installs the `sortie` command, with AI mode
                                  # (or `pip install -e .` for rule mode only, no extra packages)

# Try it safely on a made-up messy folder first:
python scripts/make_demo_folder.py demo-downloads
sortie organize demo-downloads --dry-run          # rule mode
sortie organize demo-downloads --ai --dry-run     # AI mode
```

In a new terminal window, run `source .venv/bin/activate` from the `sortie` folder again
before using `sortie`, or call it by its full path: `/path/to/sortie/.venv/bin/sortie`.

### Setting up AI mode

AI mode needs an **Anthropic API account**. This is separate from a claude.ai Pro/Max subscription, which other apps can't use.

1. Create an account at [platform.claude.com](https://platform.claude.com) and add a payment method.
2. Sign in on your computer:
   ```bash
   ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
   ```
   If you use an API key instead, keep it out of files you share or commit. Sortie never saves it.

Sortie checks your access before it reads anything, and tells you plainly if something is missing.

## Usage

```bash
sortie organize ~/Downloads             # show the plan, then ask before moving
sortie organize ~/Downloads --dry-run   # only show the plan
sortie organize ~/Downloads --mode full # also reorganize files inside subfolders
sortie organize ~/Downloads --ai        # let Claude group files by what they're about
sortie undo ~/Downloads                 # put everything back from the last run
sortie history ~/Downloads              # list past runs
```

| Option | Meaning |
|---|---|
| `--mode respect` *(default)* | Keeps the folders you made. Only loose files, and files inside generic folders like "untitled folder" or "Misc", get organized. |
| `--mode full` | Reorganizes every file in every subfolder. |
| `--min-group N` | Doesn't create a new folder for fewer than N files (default 2). |
| `--exclude PATTERN` | Leaves matching files or folders alone. Can be repeated. |
| `--yes` | Skips the confirmation questions (never the privacy consent). |
| `--show-all` | Lists every file in the preview. |

### AI mode options

| Option | Meaning |
|---|---|
| `--ai` | Lets Claude group files by meaning, using excerpts of their contents. |
| `--instructions "..."` | Your own wishes, e.g. `"group by project"` or `"keep invoices by year"`. |
| `--names-only` | Sends only names, types, sizes and dates. File contents are never read. |
| `--max-cost 0.50` | Spending limit in US dollars. Checked against the estimate before starting, then after each batch. |
| `--model NAME` | Chooses the Claude model. Default `claude-opus-5-6`, the most capable; `claude-haiku-5-5` costs far less. |
| `--batch-size N` | Files per request (default 150). |
| `--accept-privacy-notice` | Agrees to the privacy notice without a prompt, for scripts. |

**What a run looks like:**
1. The first time on a folder, Sortie asks for your consent.
2. It checks your API access.
3. It reads the files it would organize.
4. It shows how many files it will send and **what it should cost**, and asks before sending.
5. It shows the plan, with a description of each new folder, and asks before moving anything.

**What it costs:** As a rough guide, up to about **$0.30 per 100 files** with the default model, and **under $0.01** with `claude-haiku-5-5`. Sortie shows its own estimate for your folder before sending anything. Anthropic's bill is what counts.

### Keeping things out: `.sortieignore`

Put a `.sortieignore` file in the folder you organize:

```
# never touch these
Thesis
Taxes 2025/
*.tmp
```

Ignored files are never moved, never read, and never sent to the AI.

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
- **The AI's plan is checked.** Folder names must be safe, nothing can go into a protected or ignored folder, and a file the AI didn't place well stays where it is. Text inside your files can't give Sortie instructions.

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[ai]"
.venv/bin/python -m unittest discover -s tests -v
```

The tests never call the real Claude API: a fake client stands in, so they run offline and for free.

### Code layout

The pieces run in this order:

1. `scanner` walks the folder.
2. `extract` reads excerpts.
3. `summarize` describes each file.
4. `ai_planner` asks Claude and checks the answer. In rule mode, `categories` applies the rules instead.
5. `planner` works out which file goes where.
6. `preview` shows the plan.
7. `executor` moves files, logs each move, and handles undo.

`cost` estimates prices, and `privacy` handles the consent prompt.

## License

MIT. See [LICENSE](LICENSE).
