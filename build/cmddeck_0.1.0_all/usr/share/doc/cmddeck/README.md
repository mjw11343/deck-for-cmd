# cmddeck

**cmddeck** is a native Debian (`.deb`) desktop command companion built with Python 3, GTK 3, and SQLite. It discovers commands across `$PATH`, shell built-ins, aliases, and password-gated `/sbin` directories, enriches them with `tldr` and `whatis` documentation, and gives you a fast keyboard-triggered Quick Deck pop-up plus a full searchable catalog.

## Features

- **System & Package Discovery (`cmddeck-indexer`)**: Scans `$PATH` (and `/sbin`, `/usr/sbin`, `/usr/local/sbin` when `sudo` mode is unlocked), resolves owning `.deb` packages via `dpkg -S`, indexes shell built-ins and aliases, and attaches `tldr` / `whatis` summaries.
- **Structure-Only History & Secret Guard**: Strips positional arguments and flag values into `<arg>` placeholders while keeping command names and structural flags. Leading-space commands and sensitive patterns (`password`, `token`, `api_key`, `Authorization`, SSH keys, etc.) are dropped before touching SQLite.
- **Password-Gated `sudo` Mode**: Unlocks `/sbin` commands and `sudo` recipes for a 5-minute window via graphical Polkit (`pkexec`) or a transient password prompt (`sudo -S -v`), with instant one-click lock.
- **Quick Deck Pop-Up & Full Explorer**: Launch `cmddeck --popup` via a desktop shortcut for instant access to pinned commands, saved recipes, and frequent command structures with interactive `<placeholder>` filling.
- **Beginner Mode (on by default)**: Shows about 60 everyday commands in plain English and hides the rest. Pinned, used, and aliased commands always stay visible. Turn it off in the Explorer footer.
- **"I Want To…" Learn Page**: Finds commands by goal ("Why is my disk full?"), with a glossary of Linux basics and common mistakes.
- **Flag-by-Flag Breakdown**: Splits any command into clickable pills, so `tar -xzvf` explains `-x`, `-z`, `-v`, and `-f` separately.
- **Safe Preview**: Says what a risky command could change and offers a read-only or print-only version to copy instead. In Beginner Mode this appears before any caution or `sudo` command is copied. cmddeck never runs the command itself.
- **Automatic `apt` Refresh Hook**: Ships `/etc/apt/apt.conf.d/90cmddeck-refresh` so installing or removing `.deb` packages automatically triggers a catalog refresh.

## Repository Layout

```text
cmddeck/
├── bin/
│   ├── cmddeck                   # CLI & GUI launcher entry point
│   └── cmddeck-indexer           # System binary, package, and tldr/whatis indexer
├── cmddeck/
│   ├── __init__.py
│   ├── cli.py                    # Argument parser & CLI commands
│   ├── config.py                 # User settings (~/.config/cmddeck/config.json)
│   ├── db.py                     # SQLite schema & user/system data separation
│   ├── indexer.py                # Command discovery & doc enrichment
│   ├── learning.py               # Beginner content, flag breakdown & safe alternatives
│   ├── learning_ui.py            # Breakdown pills, Safe Preview & glossary widgets
│   ├── normalizer.py             # Argument stripping & secret redaction
│   ├── sudo_auth.py              # Transient sudo / pkexec session helper
│   └── ui_app.py                 # GTK 3 Quick Pop-Up & Full Explorer UI
├── debian/
│   ├── control                   # Debian package metadata & dependencies
│   ├── postinst                  # Post-install initial index & desktop DB update
│   └── prerm                     # Cleanup script on package removal
├── packaging/
│   ├── 90cmddeck-refresh         # DPkg::Post-Invoke hook
│   ├── build-deb.sh              # Builds cmddeck_0.1.0_all.deb via dpkg-deb
│   ├── cmddeck.desktop           # Desktop launcher entry
│   ├── setup-shortcut.sh         # Helper to bind cmddeck --popup shortcut
│   └── shell-hook.sh             # Optional bash/zsh hook for structure-only tracking
├── tests/
│   ├── test_cmddeck.py           # Unit tests for config, DB, indexer, sudo & CLI
│   ├── test_learning.py          # Unit tests for breakdowns, impacts & safe commands
│   └── test_normalizer.py        # Unit tests for normalizer & SQLite persistence
├── LICENSE
├── Makefile
└── README.md
```

## Building & Installing the `.deb` Package on Debian

```bash
# 1. Run unit tests
make test

# 2. Build build/cmddeck_0.1.0_all.deb
make deb

# 3. Install locally via apt
sudo apt install ./build/cmddeck_0.1.0_all.deb
```

## Usage

```bash
cmddeck --popup          # Open the Quick Deck pop-up (bind to a global shortcut)
cmddeck --explorer       # Open the Full Command Catalog & Explorer window
cmddeck --learn          # Open the beginner "I want to…" page
cmddeck --index          # Manually re-index commands
cmddeck --search tar     # Search indexed commands in the terminal
cmddeck --pin systemctl  # Pin a command to the Quick Deck
cmddeck --recipes        # List saved recipes
cmddeck --sudo-unlock    # Unlock sudo mode for 5 minutes
cmddeck --sudo-lock      # Immediately lock sudo mode
cmddeck --config         # Show local config path & settings
```

### Global Shortcut Setup

Run the helper script after installing the `.deb` (or directly from `packaging/setup-shortcut.sh`):

```bash
/usr/share/doc/cmddeck/setup-shortcut.sh
```

### Optional Shell History Hook

To automatically record argument-stripped command structures as you work in Bash or Zsh, add this line to `~/.bashrc` or `~/.zshrc`:

```bash
source /usr/share/doc/cmddeck/shell-hook.sh
```

Commands prefixed with a leading space or matching sensitive patterns are never recorded.
