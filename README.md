# deck-for-cmd

**deck-for-cmd** is a native Debian (`.deb`) desktop command companion built with Python 3, GTK 3, and SQLite. It discovers commands across `$PATH`, shell built-ins, aliases, and password-gated `/sbin` directories, enriches them with `tldr` and `whatis` documentation, and gives you a fast keyboard-triggered Quick Deck pop-up plus a full searchable catalog.

## Features

- **System & Package Discovery (`deck-for-cmd-indexer`)**: Scans `$PATH` (and `/sbin`, `/usr/sbin`, `/usr/local/sbin` when `sudo` mode is unlocked), resolves owning `.deb` packages via `dpkg -S`, indexes shell built-ins and aliases, and attaches `tldr` / `whatis` summaries.
- **Structure-Only History & Secret Guard**: Strips positional arguments and flag values into `<arg>` placeholders while keeping command names and structural flags. Leading-space commands and sensitive patterns (`password`, `token`, `api_key`, `Authorization`, SSH keys, etc.) are dropped before touching SQLite.
- **Password-Gated `sudo` Mode**: Unlocks `/sbin` commands and `sudo` recipes for a 5-minute window via graphical Polkit (`pkexec`) or a transient password prompt (`sudo -S -v`), with instant one-click lock.
- **Quick Deck Pop-Up & Full Explorer**: Launch `deck-for-cmd --popup` via a desktop shortcut for instant access to pinned commands, saved recipes, and frequent command structures with interactive `<placeholder>` filling.
- **Beginner Mode (on by default)**: Shows about 60 everyday commands in plain English and hides the rest. Pinned, used, and aliased commands always stay visible. Turn it off in the Explorer footer.
- **"I Want To…" Learn Page**: Finds commands by goal ("Why is my disk full?"), with a glossary of Linux basics and common mistakes.
- **Flag-by-Flag Breakdown**: Splits any command into clickable pills, so `tar -xzvf` explains `-x`, `-z`, `-v`, and `-f` separately.
- **All Flags Menu**: Opens a searchable list of every flag in a command's manual page, with everyday flags in plain English first.
- **Safe Preview**: Says what a risky command could change and offers a read-only or print-only version to copy instead. In Beginner Mode this appears before any caution or `sudo` command is copied. deck-for-cmd never runs the command itself.
- **Automatic `apt` Refresh Hook**: Ships `/etc/apt/apt.conf.d/90deck-for-cmd-refresh` so installing or removing `.deb` packages automatically triggers a catalog refresh.

## Repository Layout

```text
deck-for-cmd/
├── bin/
│   ├── deck-for-cmd               # CLI & GUI launcher entry point
│   └── deck-for-cmd-indexer       # System binary, package, and tldr/whatis indexer
├── deck_for_cmd/                  # Python package (hyphens are not allowed here)
│   ├── __init__.py
│   ├── cli.py                     # Argument parser & CLI commands
│   ├── config.py                  # User settings (~/.config/deck-for-cmd/config.json)
│   ├── db.py                      # SQLite schema & user/system data separation
│   ├── desktop_setup.py           # GNOME shortcut & top-bar icon setup
│   ├── indexer.py                 # Command discovery & doc enrichment
│   ├── learning.py                # Beginner content, flag breakdown & safe alternatives
│   ├── learning_ui.py             # Breakdown pills, Safe Preview & glossary widgets
│   ├── manpages.py                # Reads every flag from manual pages
│   ├── normalizer.py              # Argument stripping & secret redaction
│   ├── sudo_auth.py               # Transient sudo / pkexec session helper
│   └── ui_app.py                  # GTK 3 Quick Pop-Up & Full Explorer UI
├── debian/
│   ├── control                    # Debian package metadata & dependencies
│   ├── postinst                   # Post-install initial index & desktop DB update
│   └── prerm                      # Cleanup script on package removal
├── packaging/
│   ├── 90deck-for-cmd-refresh     # DPkg::Post-Invoke hook
│   ├── build-deb.sh               # Builds deck-for-cmd_0.2.0_all.deb via dpkg-deb
│   ├── deck-for-cmd.desktop       # Desktop launcher entry
│   ├── setup-shortcut.sh          # Helper to bind deck-for-cmd --popup shortcut
│   └── shell-hook.sh              # Optional bash/zsh hook for structure-only tracking
├── tests/
│   ├── test_deck_for_cmd.py       # Unit tests for config, DB, indexer, sudo & CLI
│   ├── test_desktop.py            # Unit tests for setup, migration & app search
│   ├── test_manpages.py           # Unit tests for the flag parser
│   ├── test_learning.py           # Unit tests for breakdowns, impacts & safe commands
│   └── test_normalizer.py         # Unit tests for normalizer & SQLite persistence
├── LICENSE
├── Makefile
└── README.md
```

## Building & Installing the `.deb` Package on Debian

```bash
# 1. Run unit tests
make test

# 2. Build build/deck-for-cmd_0.2.0_all.deb
make deb

# 3. Install locally via apt
sudo apt install ./build/deck-for-cmd_0.2.0_all.deb
```

## Usage

```bash
deck-for-cmd --popup          # Open the Quick Deck pop-up (bind to a global shortcut)
deck-for-cmd --explorer       # Open the Full Command Catalog & Explorer window
deck-for-cmd --learn          # Open the beginner "I want to…" page
deck-for-cmd --index          # Manually re-index commands
deck-for-cmd --search tar     # Search indexed commands in the terminal
deck-for-cmd --pin systemctl  # Pin a command to the Quick Deck
deck-for-cmd --recipes        # List saved recipes
deck-for-cmd --sudo-unlock    # Unlock sudo mode for 5 minutes
deck-for-cmd --sudo-lock      # Immediately lock sudo mode
deck-for-cmd --config         # Show local config path & settings
```

### Global Shortcut Setup

Run the helper script after installing the `.deb`. It binds Super+Shift+D and refuses keys that are already in use:

```bash
/usr/share/doc/deck-for-cmd/setup-shortcut.sh
```

To use a different key, pass it: `setup-shortcut.sh '<Super><Alt>d'`.

### Top-Bar Icon (GNOME)

Installing the package enables an icon next to Wi-Fi. GNOME only finds new extensions at login, so log out and back in once after the first install. Click it to open the Quick Deck, double-click to keep it above other windows, or right-click for a menu.

### Upgrading from cmddeck

This package was named `cmddeck` before 0.2.0. Installing it removes `cmddeck` and keeps your shortcut. Pins, notes, recipes and settings are copied the first time you open it.

### Optional Shell History Hook

To automatically record argument-stripped command structures as you work in Bash or Zsh, add this line to `~/.bashrc` or `~/.zshrc`:

```bash
source /usr/share/doc/deck-for-cmd/shell-hook.sh
```

Commands prefixed with a leading space or matching sensitive patterns are never recorded.
