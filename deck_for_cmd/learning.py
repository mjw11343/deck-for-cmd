"""Beginner-friendly teaching helpers for deck-for-cmd.

Provides:
- Plain-English "I Want To..." Starter Packs
- Interactive token/flag-by-flag command breakdown
- "Before You Run This" safety impact advisories & safe dry-run alternatives
- Beginner Linux glossary & common gotcha callouts
- Curated essential command set for Beginner Mode (progressive disclosure)
"""

from __future__ import annotations

import os
import re
import shlex
from typing import Any, Dict, FrozenSet, Iterable, List, NamedTuple, Optional

from .indexer import is_destructive_command
from .manpages import FlagEntry


ESSENTIAL_COMMANDS = {
    "apt",
    "cat",
    "cd",
    "chmod",
    "chown",
    "clear",
    "cp",
    "curl",
    "date",
    "df",
    "diff",
    "dpkg",
    "du",
    "echo",
    "exit",
    "find",
    "free",
    "git",
    "grep",
    "head",
    "history",
    "htop",
    "ip",
    "journalctl",
    "kill",
    "less",
    "ln",
    "ls",
    "man",
    "mkdir",
    "mv",
    "nano",
    "ping",
    "pkill",
    "pgrep",
    "ps",
    "pwd",
    "python3",
    "rm",
    "rmdir",
    "rsync",
    "scp",
    "sort",
    "ss",
    "ssh",
    "sudo",
    "systemctl",
    "tail",
    "tar",
    "tldr",
    "top",
    "touch",
    "uname",
    "unzip",
    "uptime",
    "wc",
    "wget",
    "which",
    "whoami",
    "zip",
}


STARTER_PACKS: List[Dict[str, Any]] = [
    {
        "category": "Files & Folders",
        "subtitle": "Navigate, find, read, and organize files safely",
        "items": [
            {
                "goal": "List all files including hidden ones & permissions",
                "template": "ls -la <target_dir>",
                "note": "Shows file sizes, permissions, owners, and hidden dotfiles starting with '.'",
            },
            {
                "goal": "Find a file by name inside a folder",
                "template": "find <search_dir> -iname '*<filename>*'",
                "note": "Case-insensitive search (-iname) across subfolders.",
            },
            {
                "goal": "Search for text inside files",
                "template": "grep -rn '<search_text>' <search_dir>",
                "note": "Searches recursively (-r) and shows matching line numbers (-n).",
            },
            {
                "goal": "Create a compressed .tar.gz backup",
                "template": "tar -czvf <archive_name>.tar.gz <target_dir>",
                "note": "Bundles a folder into a single compressed file.",
            },
            {
                "goal": "Extract a .tar.gz archive",
                "template": "tar -xzvf <archive_name>.tar.gz",
                "note": "Unpacks an archive into the current folder.",
            },
        ],
    },
    {
        "category": "Disk Space & Cleanup",
        "subtitle": "Figure out why your drive is full",
        "items": [
            {
                "goal": "Why is my disk full? (Show drive usage)",
                "template": "df -h",
                "note": "Displays free and used space on mounted drives in human-readable sizes (GB/MB).",
            },
            {
                "goal": "See which folders in a directory are largest",
                "template": "du -sh <target_dir>/* | sort -h",
                "note": "Summarizes each item's size and sorts smallest to largest.",
            },
            {
                "goal": "Find large files over 100 MB",
                "template": "find <search_dir> -type f -size +100M -exec ls -lh {} +",
                "note": "Read-only search that lists oversized files with readable sizes.",
            },
        ],
    },
    {
        "category": "Programs & System Health",
        "subtitle": "See what is running, check memory, and inspect logs",
        "items": [
            {
                "goal": "Check memory (RAM) & swap usage",
                "template": "free -h",
                "note": "Shows total, used, and available RAM cleanly.",
            },
            {
                "goal": "Find a running program by name",
                "template": "pgrep -af <program_name>",
                "note": "Lists matching process IDs and full commands without stopping anything.",
            },
            {
                "goal": "See top memory-using processes",
                "template": "ps aux --sort=-%mem | head -n 15",
                "note": "Snapshots running apps sorted from highest RAM use down.",
            },
            {
                "goal": "Stop a program that is stuck or frozen",
                "template": "kill <process_id>",
                "note": "Politely asks one program to quit. Find its process ID with 'pgrep -af' first.",
            },
            {
                "goal": "Check logs for a system service",
                "template": "journalctl -u <service_name> -n 50 --no-pager",
                "note": "Shows the last 50 log lines for a systemd service.",
            },
        ],
    },
    {
        "category": "Networking & Connectivity",
        "subtitle": "Test internet reachability, IPs, and open ports",
        "items": [
            {
                "goal": "Test if a host or website responds",
                "template": "ping -c 4 <host>",
                "note": "Sends 4 test packets (-c 4) and stops automatically.",
            },
            {
                "goal": "Show my IP addresses cleanly",
                "template": "ip -brief addr",
                "note": "Compact summary of network interfaces and IPs.",
            },
            {
                "goal": "See which apps are listening on network ports",
                "template": "ss -tulnp",
                "note": "Lists open TCP/UDP listening sockets and process names.",
            },
        ],
    },
    {
        "category": "Permissions & Packages (Debian)",
        "subtitle": "Fix file permissions and inspect installed .deb software",
        "items": [
            {
                "goal": "Why do I get 'Permission denied'?",
                "template": "ls -l <file>",
                "note": "Shows who owns the file and who may read (r), write (w) or run (x) it.",
            },
            {
                "goal": "Make a script executable",
                "template": "chmod +x <script_file>",
                "note": "Grants execute (+x) permission so you can run ./script.sh.",
            },
            {
                "goal": "Search Debian packages for a tool or keyword",
                "template": "apt search <keyword>",
                "note": "Read-only search across configured apt repositories.",
            },
            {
                "goal": "Check available package updates safely (no changes)",
                "template": "apt list --upgradable",
                "note": "Shows packages that have newer versions available.",
            },
            {
                "goal": "See which package owns a command or file",
                "template": "dpkg -S <file_or_command_path>",
                "note": "Maps a file path back to the .deb package that installed it.",
            },
        ],
    },
]


GLOSSARY_ITEMS: List[Dict[str, str]] = [
    {
        "term": "What is sudo?",
        "summary": "Runs a single command as the administrator (root). Only use it when modifying system files, installing packages, or managing system services.",
    },
    {
        "term": "Absolute vs. Relative Paths",
        "summary": "Paths starting with '/' (like /etc/hosts) always start from the root of the filesystem. Paths without '/' (like docs/notes.txt or ./run.sh) start from your current folder (shown by pwd).",
    },
    {
        "term": "Hidden Files (Dotfiles)",
        "summary": "Any file or folder starting with '.' (like .bashrc) is hidden in normal 'ls' output. Use 'ls -la' to see them.",
    },
    {
        "term": "Flags (-l vs --long & -la)",
        "summary": "Short flags use one dash (-l) and can often be combined (-la means -l and -a together). Long flags use two dashes (--human-readable) and are easier to read in scripts.",
    },
    {
        "term": "Pipes (|) & Redirection (> and >>)",
        "summary": "'|' sends the output of one command into the next (e.g., ls | grep log). '>' saves output to a file (overwriting it!), while '>>' appends to the end.",
    },
    {
        "term": "Quotes ('single' vs \"double\")",
        "summary": "Always wrap filenames containing spaces in quotes. Single quotes keep text literal; double quotes allow $VARIABLES to expand.",
    },
]


COMMAND_SUMMARIES: Dict[str, str] = {
    "apt": "Debian/Ubuntu package manager (search, install, update)",
    "cat": "Print file contents to the terminal",
    "cd": "Change your current working directory",
    "chmod": "Change file or folder permissions (read/write/execute)",
    "chown": "Change file owner and group",
    "cp": "Copy files or folders",
    "curl": "Transfer data from or to a URL (HTTP/API requests)",
    "df": "Show free and used disk space on mounted drives",
    "dpkg": "Low-level Debian (.deb) package inspector & installer",
    "du": "Estimate file and folder disk space usage",
    "echo": "Print text or variables to output",
    "find": "Search directory trees for files matching criteria",
    "free": "Display RAM and swap memory usage",
    "git": "Version control system for tracking code/files",
    "grep": "Search for matching text lines inside files or output",
    "head": "Show the first lines of a file or output",
    "ip": "Show or change network settings and IP addresses",
    "journalctl": "View systemd system and service logs",
    "kill": "Stop a running program, using its process ID number",
    "ls": "List directory contents",
    "mkdir": "Create new directories",
    "mv": "Move or rename files and directories",
    "pgrep": "Find process IDs matching a name or pattern",
    "ping": "Test network reachability to a host",
    "pkill": "Stop running programs by name",
    "ps": "Snapshot currently running processes",
    "rm": "Permanently delete files or folders (no Trash)",
    "rsync": "Fast incremental file copy & synchronization",
    "sort": "Sort lines of text",
    "ss": "Show which programs are using the network",
    "sudo": "Execute a command with administrator (root) privileges",
    "systemctl": "Inspect and control systemd background services",
    "tail": "Show the last lines of a file or stream live updates",
    "tar": "Create or extract .tar / .tar.gz archive bundles",
    "clear": "Clear the terminal screen",
    "date": "Show the current date and time",
    "diff": "Show the differences between two files",
    "exit": "Close the terminal or end the session",
    "history": "List commands you typed before",
    "htop": "Interactive, colorful view of running programs",
    "less": "Read a long file one screen at a time (press q to quit)",
    "ln": "Create a link (shortcut) to a file or folder",
    "man": "Open the manual page for a command (press q to quit)",
    "nano": "Simple text editor inside the terminal",
    "pwd": "Show which folder you are in right now",
    "python3": "Run Python programs or an interactive Python prompt",
    "rmdir": "Delete a folder, but only if it is empty",
    "scp": "Copy files to or from another computer over SSH",
    "ssh": "Log in to another computer securely",
    "tldr": "Show short, practical examples for a command",
    "top": "Live view of running programs, CPU and memory",
    "touch": "Create an empty file or update its timestamp",
    "uname": "Show system and kernel information",
    "unzip": "Extract a .zip archive",
    "uptime": "Show how long the computer has been running",
    "wc": "Count lines, words and characters",
    "wget": "Download files from the web",
    "which": "Show where a command's program file lives",
    "whoami": "Show the name of the current user",
    "zip": "Create a .zip archive",
}


# A typical invocation for each essential, used when the user has no template.
EXAMPLE_COMMANDS: Dict[str, str] = {
    "apt": "apt search <keyword>",
    "cat": "cat <file>",
    "cd": "cd <folder>",
    "chmod": "chmod +x <script_file>",
    "chown": "sudo chown <user> <file>",
    "clear": "clear",
    "cp": "cp -i <source> <destination>",
    "curl": "curl -O <url>",
    "date": "date",
    "df": "df -h",
    "diff": "diff -u <old_file> <new_file>",
    "dpkg": "dpkg -L <package>",
    "du": "du -sh <folder>",
    "echo": "echo <text>",
    "exit": "exit",
    "find": "find <folder> -iname '*<name>*'",
    "free": "free -h",
    "git": "git status",
    "grep": "grep -rn '<text>' <folder>",
    "head": "head -n 20 <file>",
    "history": "history | grep <text>",
    "htop": "htop",
    "ip": "ip -brief addr",
    "journalctl": "journalctl -u <service_name> -n 50 --no-pager",
    "kill": "kill <process_id>",
    "less": "less <file>",
    "ln": "ln -s <target> <link_name>",
    "ls": "ls -la <folder>",
    "man": "man <command>",
    "mkdir": "mkdir -p <folder>",
    "mv": "mv -i <source> <destination>",
    "nano": "nano <file>",
    "pgrep": "pgrep -af <program_name>",
    "ping": "ping -c 4 <host>",
    "pkill": "pkill <program_name>",
    "ps": "ps aux",
    "pwd": "pwd",
    "python3": "python3 <script>",
    "rm": "rm -i <file>",
    "rmdir": "rmdir <empty_folder>",
    "rsync": "rsync -av --dry-run <source> <destination>",
    "scp": "scp <file> <user>@<host>:<remote_path>",
    "sort": "sort <file>",
    "ss": "ss -tulnp",
    "ssh": "ssh <user>@<host>",
    "sudo": "sudo apt update",
    "systemctl": "systemctl status <service_name>",
    "tail": "tail -f <file>",
    "tar": "tar -xzvf <archive_file>",
    "tldr": "tldr <command>",
    "top": "top",
    "touch": "touch <new_file>",
    "uname": "uname -a",
    "unzip": "unzip -l <archive>",
    "uptime": "uptime",
    "wc": "wc -l <file>",
    "wget": "wget <url>",
    "which": "which <command>",
    "whoami": "whoami",
    "zip": "zip -r <archive_name>.zip <folder>",
}


# First words that are actions rather than files or values.
SUBCOMMANDS: Dict[str, Dict[str, str]] = {
    "apt": {
        "search": "Look for packages matching a word",
        "list": "List packages",
        "show": "Show details about a package",
        "update": "Refresh the list of available packages (installs nothing)",
        "upgrade": "Install newer versions of your packages",
        "install": "Download and install a package",
        "remove": "Uninstall a package but keep its settings",
        "purge": "Uninstall a package and delete its settings",
        "autoremove": "Uninstall packages nothing needs any more",
    },
    "git": {
        "status": "Show which files have changed",
        "log": "Show the history of commits",
        "diff": "Show line-by-line changes",
        "clone": "Download a copy of a project",
        "add": "Mark changes to go into the next commit",
        "commit": "Save the marked changes to history",
        "pull": "Download and merge changes from the server",
        "push": "Upload your commits to the server",
    },
    "ip": {
        "addr": "Show network addresses",
        "link": "Show network devices",
        "route": "Show where network traffic is sent",
    },
    "systemctl": {
        "status": "Show whether a service is running",
        "start": "Start a service now",
        "stop": "Stop a service now",
        "restart": "Stop a service and start it again",
        "enable": "Start a service automatically at boot",
        "disable": "Do not start a service at boot",
        "daemon-reload": "Re-read service files after they were edited",
    },
    "ufw": {
        "status": "Show whether the firewall is on, and its rules",
        "verbose": "Include extra detail",
        "allow": "Let traffic through",
        "deny": "Block traffic",
        "enable": "Turn the firewall on",
        "disable": "Turn the firewall off",
    },
}


# Flags whose next word is their value, so it is not mistaken for a target.
FLAGS_WITH_VALUES: Dict[str, tuple] = {
    "sudo": ("-u", "-g", "-p", "-C", "-r", "-t", "-h"),
    "tar": ("-f", "-C"),
    "find": ("-name", "-iname", "-type", "-size", "-maxdepth", "-mtime"),
    "journalctl": ("-u", "-n", "-p"),
    "head": ("-n",),
    "tail": ("-n",),
    "ping": ("-c",),
    "curl": ("-o",),
    "ssh": ("-p", "-i"),
    "scp": ("-P", "-i"),
    "sort": ("-k",),
}


# These use whole words after one dash (-name), so never split them by letter.
SINGLE_DASH_WORD_COMMANDS = ("find", "ip", "java", "openssl", "ffmpeg")


COMMAND_FLAGS: Dict[str, Dict[str, str]] = {
    "ls": {
        "-l": "Long format (permissions, owner, size, modified date)",
        "-a": "Include hidden files starting with '.'",
        "-h": "Human-readable sizes (KB, MB, GB)",
        "-t": "Sort by newest modified time first",
        "-d": "Show the folder itself, not what is inside it",
        "-R": "Also list everything inside subfolders",
    },
    "tar": {
        "-c": "Create a new archive",
        "-x": "Extract files from an archive",
        "-t": "List the contents without extracting",
        "-J": "Compress or decompress with xz (.xz)",
        "-z": "Compress or decompress with gzip (.gz)",
        "-j": "Compress or decompress with bzip2 (.bz2)",
        "-v": "Verbose: list each file processed",
        "-f": "Next argument is the archive filename",
        "-C": "Change into target directory before extracting",
    },
    "grep": {
        "-r": "Search folders recursively",
        "-n": "Show line numbers alongside matches",
        "-i": "Ignore uppercase/lowercase differences",
        "-E": "Use extended regular expressions",
        "-v": "Invert match (show lines that do NOT match)",
    },
    "find": {
        "-iname": "Match filename ignoring uppercase/lowercase",
        "-name": "Match exact filename pattern (case-sensitive)",
        "-type": "Filter by entry type (f = file, d = directory)",
        "-size": "Filter by file size (e.g., +100M = over 100 MB)",
        "-exec": "Run a command on the found files",
        "-delete": "Delete every file found (cannot be undone)",
        "-maxdepth": "How many folder levels deep to search",
        "-mtime": "Filter by days since last change (e.g., -7 = past week)",
    },
    "rm": {
        "-r": "Recursive: delete folders and everything inside them",
        "-R": "Recursive: delete folders and everything inside them",
        "-f": "Force: ignore missing files and skip confirmation prompts",
        "-i": "Interactive: ask yes/no before deleting each file",
    },
    "cp": {
        "-r": "Recursive: copy folders and all contents",
        "-i": "Interactive: ask before overwriting existing files",
        "-v": "Verbose: show each file copied",
        "-a": "Archive: preserve permissions, links, and timestamps",
    },
    "mv": {
        "-i": "Interactive: ask before overwriting an existing file",
        "-n": "No-clobber: never overwrite an existing file",
        "-v": "Verbose: show each file moved or renamed",
    },
    "df": {
        "-h": "Human-readable sizes (GB/MB instead of raw blocks)",
        "-T": "Show filesystem type (ext4, btrfs, tmpfs, etc.)",
    },
    "du": {
        "-s": "Summary only (total size per argument, not every subfolder)",
        "-h": "Human-readable sizes (KB, MB, GB)",
        "--max-depth": "Limit how many subfolder levels to display",
    },
    "journalctl": {
        "-u": "Filter logs for a specific systemd service unit",
        "-n": "Show the N most recent log lines",
        "-f": "Follow live log output as new entries arrive",
        "--no-pager": "Print directly instead of opening a pager",
        "-p": "Filter by priority (e.g., err, warning)",
    },
    "ss": {
        "-t": "Show TCP sockets",
        "-u": "Show UDP sockets",
        "-l": "Show only listening sockets (servers waiting for connections)",
        "-n": "Show numeric ports/IPs instead of looking up hostnames",
        "-p": "Show the process name/PID using each socket",
    },
    "ping": {
        "-c": "Stop after sending N ping packets",
    },
    "pgrep": {
        "-a": "Show full command line alongside PID",
        "-f": "Match against the full command line, not just binary name",
    },
    "ps": {
        "aux": "Show all users' processes with CPU/RAM details",
        "--sort": "Sort output by a column (e.g., -%mem for highest RAM)",
    },
    "rsync": {
        "-a": "Archive mode (recursive + preserve permissions/timestamps)",
        "-v": "Verbose: list transferred files",
        "-z": "Compress data during transfer",
        "--dry-run": "Simulate what would change without modifying any files",
        "--delete": "Delete destination files that are missing from the source",
        "-n": "Dry-run: simulate without making changes",
    },
    "chmod": {
        "+x": "Add execute permission so the file can run as a program/script",
        "-R": "Recursive: apply changes to a folder and everything inside",
    },
    "dpkg": {
        "-S": "Find which package owns a file path",
        "-L": "List all files installed by a package",
        "-l": "List installed packages matching a pattern",
    },
    "apt": {
        "--upgradable": "List packages that have newer versions available",
        "-s": "Simulate action without installing or removing anything",
        "-y": "Automatically answer 'yes' to confirmation prompts",
    },
    "free": {
        "-h": "Human-readable units (GiB/MiB)",
    },
    "head": {
        "-n": "Number of lines to display from the top",
    },
    "tail": {
        "-n": "Number of lines to display from the end",
        "-f": "Follow file updates in real time",
    },
    "sudo": {
        "-u": "Run as a different user instead of root",
        "-i": "Open a full administrator shell",
        "-s": "Open a shell as administrator",
    },
    "ip": {
        "-brief": "Short, one-line-per-device output",
    },
    "mkdir": {
        "-p": "Create missing parent folders too; no error if it already exists",
    },
    "ln": {
        "-s": "Symbolic link: a shortcut that points to the target's path",
    },
    "diff": {
        "-u": "Unified format: show changes with surrounding lines",
    },
    "curl": {
        "-O": "Save to a file with the same name as in the URL",
        "-o": "Save to the filename that comes next",
        "-L": "Follow redirects to the final address",
        "-I": "Show only the response headers",
        "-s": "Silent: hide the progress display",
        "-S": "Still show errors when silent",
        "-f": "Fail on server errors instead of saving the error page",
    },
    "ssh": {
        "-p": "Connect to this port number",
        "-i": "Use this private key file",
    },
    "scp": {
        "-r": "Copy folders and their contents",
        "-P": "Connect to this port number",
        "-i": "Use this private key file",
    },
    "wc": {
        "-l": "Count lines",
        "-w": "Count words",
        "-c": "Count bytes",
    },
    "uname": {
        "-a": "Show all available information",
        "-r": "Show the kernel version",
    },
    "unzip": {
        "-l": "List the contents without extracting",
        "-d": "Extract into this folder",
    },
    "zip": {
        "-r": "Include folders and everything inside them",
    },
    "kill": {
        "-9": "Force-stop immediately (last resort: no chance to save)",
        "-15": "Ask the program to quit cleanly (the default)",
    },
    "sort": {
        "-h": "Sort human-readable sizes (e.g., 10K < 2M < 1G)",
        "-r": "Reverse sort order",
        "-n": "Sort numerically",
    },
}


GENERIC_FLAGS: Dict[str, str] = {
    "-v": "Verbose output (show more details)",
    "--verbose": "Verbose output (show more details)",
    "-q": "Quiet mode (suppress normal output)",
    "--quiet": "Quiet mode (suppress normal output)",
    "-h": "Help or human-readable output (depends on command)",
    "--help": "Print usage help and exit",
    "--version": "Print version information and exit",
    "-n": "Dry-run or count limit (depends on command)",
    "--dry-run": "Simulate without making changes",
    "-r": "Recursive (include subdirectories)",
    "-R": "Recursive (include subdirectories)",
    "--recursive": "Recursive (include subdirectories)",
    "-f": "Force action or specify file",
    "--force": "Force operation without prompts",
    "-i": "Interactive confirmation or case-insensitive match",
    "-y": "Assume 'yes' to prompts",
    "--yes": "Assume 'yes' to prompts",
    "-a": "Include all items (including hidden entries)",
    "--all": "Include all items",
}


GOTCHA_TIPS: Dict[str, str] = {
    "rm": "Terminal deletions bypass the Trash/Recycle Bin. Check the path with 'ls' first, and double-check spaces before running 'rm -rf'.",
    "tar": "Keep '-f' right before the archive filename (e.g., 'tar -czvf backup.tar.gz folder'), otherwise tar treats the next flag letter as the filename.",
    "find": "Always list the starting folder BEFORE options (e.g., 'find /path -iname ...'), and quote wildcards like '*.log' so the shell doesn't expand them early.",
    "mv": "If the target filename already exists, 'mv' overwrites it silently unless you add '-i' (prompt) or '-n' (no overwrite).",
    "cp": "Copying a folder requires '-r' (recursive). Add '-i' if you want a prompt before overwriting existing files.",
    "chmod": "Folders need execute (+x) permission to 'cd' into them. Avoid 'chmod 777'—it lets every local user modify your files.",
    "dd": "Verify 'of=' (output device) carefully—writing to the wrong /dev/sdX or /dev/nvmeXnY erases that entire drive immediately.",
    "grep": "Wrap search text containing spaces or regex symbols in quotes, and pass '-r' when searching a directory.",
    "chown": "Changing file ownership usually requires 'sudo' and affects access for services or users.",
}


# ---------------------------------------------------------------------------
# Shell text parsing
#
# Tokens keep their original quoting. Suggested commands are rebuilt from these
# tokens, so `rm "my file"` must never turn into `ls my file`.
# ---------------------------------------------------------------------------

PLACEHOLDER_RE = re.compile(r"<([a-zA-Z0-9_-]+)>")

_OPERATOR = r"\|\||&&|&>>?|\d*>>|\d*>&\d|\d*>|<(?![a-zA-Z0-9_-]+>)|[|;&]"
_WORD = (
    r"(?:<[a-zA-Z0-9_-]+>"
    r"|'[^']*'"
    r'|"(?:\\.|[^"\\])*"'
    r"|\\."
    r"|[^\s|&;<>'\"\\])+"
)
_TOKEN_RE = re.compile(rf"(?P<op>{_OPERATOR})|(?P<word>{_WORD})|(?P<other>\S)")
_OPERATOR_RE = re.compile(rf"(?:{_OPERATOR})\Z")
_ENV_ASSIGN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")

_SEPARATORS = ("|", "||", "&&", ";", "&")

_OPERATOR_MEANINGS = {
    "|": "Pipe: sends the output of the command on the left into the command on the right",
    "||": "Or: runs the next command only if the previous one failed",
    "&&": "And: runs the next command only if the previous one succeeded",
    ";": "Separator: runs the next command afterwards, whether or not this one worked",
    "&": "Background: starts the command and gives you the prompt back immediately",
    ">": "Redirect: saves output to a file, replacing anything already in it",
    ">>": "Append: adds output to the end of a file",
    "<": "Reads input from a file",
    "2>": "Redirects error messages (not normal output)",
    "2>&1": "Sends error messages to the same place as normal output",
    "&>": "Redirects both normal output and error messages",
}


def _tokenize(text: str) -> List[str]:
    return [m.group(0) for m in _TOKEN_RE.finditer(text)]


def _is_operator(token: str) -> bool:
    return bool(_OPERATOR_RE.match(token))


def _unquote(token: str) -> str:
    try:
        parts = shlex.split(token, comments=False, posix=True)
    except ValueError:
        return token
    return parts[0] if len(parts) == 1 else token


def _command_name(token: str) -> str:
    return os.path.basename(_unquote(token).lstrip("({"))


class _Segment:
    """One simple command out of a pipeline or && chain."""

    def __init__(self, operator: str, tokens: List[str], preceding: str) -> None:
        self.operator = operator  # the separator before this command ("" if first)
        self.preceding = preceding  # text of the commands before that separator
        self.overwrites: List[str] = []

        words: List[str] = []
        i = 0
        while i < len(tokens):
            tok = tokens[i]
            if _is_operator(tok):
                takes_target = ">&" not in tok
                if takes_target and i + 1 < len(tokens):
                    target = tokens[i + 1]
                    if ">" in tok and ">>" not in tok and not _unquote(target).startswith("/dev/"):
                        self.overwrites.append(target)
                    i += 1
            else:
                words.append(tok)
            i += 1

        while words and _ENV_ASSIGN_RE.match(words[0]):
            words.pop(0)

        self.sudo: List[str] = []
        if words and _command_name(words[0]) == "sudo":
            self.sudo.append(words.pop(0))
            while words and words[0].startswith("-"):
                flag = words.pop(0)
                self.sudo.append(flag)
                if flag in FLAGS_WITH_VALUES["sudo"] and words:
                    self.sudo.append(words.pop(0))

        self.base = _command_name(words[0]) if words else ""
        self.args = words[1:]

    @property
    def targets(self) -> List[str]:
        """Arguments that are not options, with their original quoting."""
        if "--" in self.args:
            cut = self.args.index("--")
            before = [a for a in self.args[:cut] if not a.startswith("-")]
            return before + self.args[cut + 1 :]
        return [a for a in self.args if not a.startswith("-")]

    def has_flag(self, short: str = "", *long_names: str) -> bool:
        for arg in self.args:
            if arg == "--":
                break
            if arg.split("=", 1)[0] in long_names:
                return True
            if short and re.match(rf"-[A-Za-z]*{short}", arg) and not arg.startswith("--"):
                return True
        return False


def _segments(text: str) -> List[_Segment]:
    result: List[_Segment] = []
    operator, current, start = "", [], 0
    for m in _TOKEN_RE.finditer(text):
        tok = m.group(0)
        if tok in _SEPARATORS:
            if current:
                result.append(_Segment(operator, current, text[:start].strip()))
            operator, current, start = tok, [], m.start()
        else:
            current.append(tok)
    if current:
        result.append(_Segment(operator, current, text[:start].strip()))
    return [s for s in result if s.base or s.sudo or s.overwrites]


# ---------------------------------------------------------------------------
# Beginner Mode
# ---------------------------------------------------------------------------


def is_beginner_friendly_command(item: Dict[str, Any]) -> bool:
    """Return True if a command belongs in Beginner Mode (progressive disclosure).

    Anything the user pinned, has used, or aliased stays visible.
    """
    if item.get("pinned") or int(item.get("use_count") or 0) > 0:
        return True
    return item.get("scope") == "alias" or item.get("name", "") in ESSENTIAL_COMMANDS


def get_plain_summary(name: str) -> Optional[str]:
    """Return the jargon-free one-line summary for an everyday command."""
    return COMMAND_SUMMARIES.get(name)


def get_example_command(name: str) -> Optional[str]:
    """Return a typical invocation, for commands with no template of their own."""
    return EXAMPLE_COMMANDS.get(name)


def search_starters(query: str) -> List[Dict[str, str]]:
    """Return starter goals matching every word of the query (all when empty)."""
    words = re.findall(r"[\w.-]+", query.lower())
    found: List[Dict[str, str]] = []
    for pack in STARTER_PACKS:
        for item in pack["items"]:
            hay = " ".join(
                (pack["category"], item["goal"], item["template"], item["note"])
            ).lower()
            if all(w in hay for w in words):
                found.append({**item, "category": pack["category"]})
    return found


# ---------------------------------------------------------------------------
# Flag-by-flag breakdown
# ---------------------------------------------------------------------------


def _placeholder_label(token: str) -> Optional[str]:
    names = [n.replace("_", " ").replace("-", " ") for n in PLACEHOLDER_RE.findall(token)]
    return " and ".join(names) if names else None


def _flag_meaning(cmd: str, flag: str) -> Optional[str]:
    known = COMMAND_FLAGS.get(cmd, {}).get(flag)
    if known:
        return known
    generic = GENERIC_FLAGS.get(flag)
    if generic:
        return generic if flag.startswith("--") else f"Often: {generic} (check 'man {cmd}')"
    return None


def _value_meaning(token: str, cmd: str, flag: str) -> Dict[str, str]:
    label = _placeholder_label(token)
    text = f"Value for {flag}"
    if label:
        text += f": replace with your {label}"
    return {"token": token, "kind": "placeholder" if label else "arg", "meaning": text}


def _explain_flag(cmd: str, token: str) -> List[Dict[str, str]]:
    """Explain one option token, giving bundled short flags (-xzvf) a pill each."""

    def pill(text: str, meaning: str) -> Dict[str, str]:
        return {"token": text, "kind": "flag", "meaning": meaning}

    known = COMMAND_FLAGS.get(cmd, {})
    if token in known:
        return [pill(token, known[token])]

    if token.startswith("--"):
        name, _, value = token.partition("=")
        meaning = _flag_meaning(cmd, name) or f"Long option (see 'man {cmd}')"
        return [pill(token, f"{meaning}; set to {value}" if value else meaning)]

    if re.match(r"-\d+\Z", token):
        if cmd in ("kill", "pkill", "killall"):
            return [pill(token, f"Sends signal number {token[1:]}")]
        if cmd in ("head", "tail"):
            return [pill(token, f"Show {token[1:]} lines")]

    letters = token[1:]
    if len(letters) > 1 and letters.isalpha() and cmd not in SINGLE_DASH_WORD_COMMANDS:
        # Only split when at least one letter is documented for this command;
        # otherwise it may be a single word-style option and splitting misleads.
        if any(f"-{ch}" in known for ch in letters):
            return [
                pill(f"-{ch}", _flag_meaning(cmd, f"-{ch}") or f"Short option (see 'man {cmd}')")
                for ch in letters
            ]
        return [pill(token, f"Option for {cmd} (see 'man {cmd}')")]
    return [pill(token, _flag_meaning(cmd, token) or f"Option for {cmd} (see 'man {cmd}')")]


def explain_command_tokens(cmd_text: str) -> List[Dict[str, str]]:
    """Break a command or template into ordered {token, kind, meaning} pills."""
    out: List[Dict[str, str]] = []
    cmd: Optional[str] = None
    pending_flag: Optional[str] = None  # flag whose value is the next token
    redirect = False
    first_arg = False
    inside_exec = False

    for tok in _tokenize(cmd_text):
        if _is_operator(tok):
            meaning = _OPERATOR_MEANINGS.get(tok, "Redirects input or output")
            out.append({"token": tok, "kind": "operator", "meaning": meaning})
            if tok in _SEPARATORS:
                cmd, pending_flag, inside_exec = None, None, False
            else:
                redirect = ">&" not in tok
            continue

        label = _placeholder_label(tok)

        if redirect:
            redirect = False
            extra = f": replace with your {label}" if label else ""
            out.append({
                "token": tok,
                "kind": "placeholder" if label else "arg",
                "meaning": f"File used by the redirection{extra}",
            })
            continue

        if pending_flag and cmd:
            out.append(_value_meaning(tok, cmd, pending_flag))
            pending_flag = None
            continue

        # `sudo` and `find -exec` are followed by options, then another command.
        if cmd is None or (cmd == "sudo" and not tok.startswith("-")):
            if cmd is None and _ENV_ASSIGN_RE.match(tok):
                out.append({
                    "token": tok,
                    "kind": "arg",
                    "meaning": "Sets an environment variable just for this command",
                })
                continue
            cmd = _command_name(tok)
            first_arg = True
            out.append({
                "token": tok,
                "kind": "sudo" if cmd == "sudo" else "command",
                "meaning": COMMAND_SUMMARIES.get(cmd, f"The program to run: {cmd}"),
            })
            continue

        was_first, first_arg = first_arg, False

        if inside_exec and tok == "{}":
            out.append({"token": tok, "kind": "arg", "meaning": "Stands for each file that was found"})
            continue
        if inside_exec and tok in ("+", "\\;", "';'"):
            how = "with as many files at once as possible" if tok == "+" else "once per file"
            out.append({"token": tok, "kind": "arg", "meaning": f"Ends -exec: run the command {how}"})
            cmd, inside_exec = "find", False
            continue

        is_old_tar = (
            cmd == "tar" and was_first and re.match(r"[cxtzjvfJ]+\Z", tok) is not None
        )
        if is_old_tar or (tok.startswith("-") and len(tok) > 1) or tok in COMMAND_FLAGS.get(cmd, {}):
            pills = _explain_flag(cmd, f"-{tok}" if is_old_tar else tok)
            out.extend(pills)
            last = pills[-1]["token"]
            if cmd == "find" and tok in ("-exec", "-execdir", "-ok", "-okdir"):
                cmd, inside_exec = None, True
            elif last in FLAGS_WITH_VALUES.get(cmd, ()):
                pending_flag = last
            continue

        if label:
            out.append({
                "token": tok,
                "kind": "placeholder",
                "meaning": f"Fill this in: replace with your {label}",
            })
            continue

        sub = SUBCOMMANDS.get(cmd, {}).get(tok)
        out.append({
            "token": tok,
            "kind": "arg",
            "meaning": sub or f"What {cmd} should act on (a file, folder, name or value)",
        })

    return out


# ---------------------------------------------------------------------------
# "Before You Run This" impact and safe counterparts
# ---------------------------------------------------------------------------

_SEVERITY = {"info": 0, "caution": 1, "danger": 2}


def _impact(level: str, impact: str, label: str, command: str) -> Dict[str, str]:
    return {"level": level, "impact": impact, "safe_label": label, "safe_command": command}


def _ls(flags: str, targets: List[str]) -> str:
    return " ".join(["ls", flags, "--", *targets]) if targets else f"ls {flags}"


def _segment_impact(seg: _Segment, previous: Optional[_Segment]) -> Optional[Dict[str, str]]:
    base, args, targets = seg.base, seg.args, seg.targets
    words = [_unquote(a) for a in args]

    if base == "rm":
        what = "folders and everything inside them" if seg.has_flag("[rR]", "--recursive") else "files"
        return _impact(
            "danger",
            f"Deletes {what} permanently, without using the Trash. There is no undo.",
            "See exactly what would be deleted",
            _ls("-la", targets),
        )
    if base == "shred":
        return _impact(
            "danger",
            "Overwrites files with random data so they can never be recovered.",
            "See which files would be destroyed",
            _ls("-la", targets),
        )
    if base == "find":
        for i, word in enumerate(words):
            runs = word in ("-exec", "-execdir", "-ok", "-okdir") and i + 1 < len(words)
            if word == "-delete" or (runs and is_destructive_command(words[i + 1])):
                return _impact(
                    "danger",
                    "Changes or deletes every file the search matches, including in subfolders.",
                    "Run only the search, to list what matches",
                    " ".join(["find", *args[:i]]),
                )
        return None
    if base == "xargs" and any(is_destructive_command(w) for w in words) and seg.operator == "|":
        return _impact(
            "danger",
            "Runs a destructive command on every item the previous command outputs.",
            "Run only the first part, to list the items",
            seg.preceding,
        )
    if (
        base in ("sh", "bash", "zsh", "dash", "python3")
        and seg.operator == "|"
        and previous is not None
        and previous.base in ("curl", "wget")
    ):
        return _impact(
            "danger",
            "Downloads a script and runs it immediately, before you can read it.",
            "Read the script first instead of running it",
            f"{seg.preceding} | less",
        )
    if base == "dd":
        return _impact(
            "danger",
            "Writes raw data straight to a file or drive. The wrong of= target wipes a disk.",
            "List your drives to check the target",
            "lsblk -f",
        )
    if base.startswith("mkfs") or base in (
        "fdisk", "parted", "gdisk", "wipefs", "lvremove", "vgremove", "pvremove",
    ):
        if any(w in ("-l", "--list") for w in words):
            return None
        return _impact(
            "danger",
            "Formats, repartitions or removes disk storage. Existing data can be lost.",
            "List your drives and what is on them",
            "lsblk -f",
        )
    if base in ("chmod", "chown"):
        # The first non-option is the mode/owner. `chmod -x file` looks like an option.
        symbolic_minus = base == "chmod" and any(re.match(r"-[rwxXst]+\Z", w) for w in words)
        files = targets if symbolic_minus or seg.has_flag("", "--reference") else targets[1:]
        what = "who owns" if base == "chown" else "who can read, change or run"
        scope = "files, including everything in subfolders" if seg.has_flag("R", "--recursive") else "files"
        return _impact(
            "danger" if seg.has_flag("R", "--recursive") else "caution",
            f"Changes {what} these {scope}. Mistakes can lock you out or expose private files.",
            "Check the current owner and permissions",
            _ls("-ld", files),
        )
    if base in ("mv", "cp"):
        if seg.has_flag("[in]", "--interactive", "--no-clobber"):
            return None
        verb = "Moves or renames" if base == "mv" else "Copies"
        return _impact(
            "caution",
            f"{verb} files, silently replacing any file of the same name. Adding -i makes it ask first.",
            "Check what already exists (an error means no file is there)",
            _ls("-ld", targets),
        )
    if base == "rsync":
        if seg.has_flag("n", "--dry-run"):
            return None
        deletes = any(w.startswith("--del") for w in words)
        return _impact(
            "danger" if deletes else "caution",
            "Updates files at the destination"
            + (", and deletes files there that are missing from the source." if deletes
               else " and can replace existing ones."),
            "List what would change without changing it",
            " ".join([*seg.sudo, "rsync", "--dry-run", "-v", *args]),
        )
    if base == "kill":
        if any(w in ("-l", "-L", "-0", "--list") for w in words):
            return None
        pids = [t for t in targets if _unquote(t).isdigit() or PLACEHOLDER_RE.search(t)]
        return _impact(
            "caution",
            "Stops a running program. Unsaved work in it is lost.",
            "Check which program has that process ID",
            f"ps -o pid,user,args -p {','.join(pids)}" if pids else "ps aux",
        )
    if base in ("pkill", "killall"):
        full = " -f" if base == "pkill" and seg.has_flag("f", "--full") else ""
        return _impact(
            "caution",
            "Stops every program whose name matches. Unsaved work in them is lost.",
            "List the programs that match",
            f"pgrep -a{full} {targets[-1]}" if targets else "ps aux",
        )
    if base in ("shutdown", "reboot", "poweroff", "halt") or (
        base == "systemctl" and any(w in ("reboot", "poweroff", "halt") for w in words)
    ):
        return _impact(
            "danger",
            "Turns off or restarts the computer. Unsaved work is lost and everyone is disconnected.",
            "See who is logged in and what is up",
            "who && uptime",
        )
    if base in ("ufw", "iptables", "nft"):
        read_only = {
            "ufw": ("status", "version", "--dry-run"),
            "iptables": ("-L", "-S", "--list", "--list-rules"),
            "nft": ("list",),
        }[base]
        if any(w in read_only for w in words):
            return None
        return _impact(
            "caution",
            "Modifies system firewall rules. A wrong rule can cut off your network or SSH access.",
            "Show the current rules",
            {
                "ufw": "sudo ufw status verbose",
                "iptables": "sudo iptables -L -n -v",
                "nft": "sudo nft list ruleset",
            }[base],
        )
    if base == "systemctl":
        verbs = ("start", "stop", "restart", "reload", "enable", "disable", "mask", "unmask")
        verb = next((w for w in words if w in verbs), None)
        if verb is None:
            return None
        services = targets[[_unquote(t) for t in targets].index(verb) + 1 :]
        effect = {
            "enable": "Makes a background service start automatically at boot.",
            "disable": "Stops a background service from starting at boot.",
            "mask": "Blocks a background service from being started at all.",
            "unmask": "Allows a blocked background service to be started again.",
        }.get(verb, f"Will {verb} a background service; programs relying on it may be interrupted.")
        user_flag = ["--user"] if "--user" in words else []
        return _impact(
            "caution",
            effect,
            "Check the service's current state",
            " ".join(["systemctl", *user_flag, "status", *services, "--no-pager"]),
        )
    if base in ("apt", "apt-get"):
        verbs = (
            "install", "remove", "purge", "upgrade", "full-upgrade", "dist-upgrade", "autoremove",
        )
        if seg.has_flag("s", "--simulate", "--dry-run") or not any(w in verbs for w in words):
            return None
        return _impact(
            "caution",
            "Installs, upgrades or removes software for everyone on this computer.",
            "Simulate it: list the changes without making them",
            " ".join([base, "-s", *args]),
        )
    return None


def get_print_only_command(cmd_text: str) -> str:
    """Return an `echo` version that prints the command instead of running it.

    Simple commands stay unquoted so wildcards expand and the user sees the
    real file list. Anything the shell would act on is quoted whole.
    """
    raw = cmd_text.strip()
    if re.search(r"[|&;<>()$`\\\n#]", raw):
        return f"echo {shlex.quote(raw)}"
    return f"echo {raw}"


def get_impact_and_safe_alternative(
    cmd_text: str, scope: str = "user", flagged: bool = False
) -> Optional[Dict[str, str]]:
    """Return what a command could change, plus a read-only counterpart.

    Every command in a pipeline or && chain is checked and the most serious
    finding wins. `scope` is the catalog scope ("sudo" needs root even when the
    text has no sudo prefix) and `flagged` is the catalog's [caution] mark.
    """
    raw = cmd_text.strip()
    segments = _segments(raw)
    if not segments:
        return None

    worst: Optional[Dict[str, str]] = None
    previous: Optional[_Segment] = None
    for seg in segments:
        candidates = [_segment_impact(seg, previous)]
        if seg.overwrites:
            candidates.append(_impact(
                "caution",
                "Replaces the entire contents of the file after '>'. Use '>>' to add to it instead.",
                "Check whether that file already exists",
                _ls("-l", seg.overwrites),
            ))
        for found in candidates:
            if found and (worst is None or _SEVERITY[found["level"]] > _SEVERITY[worst["level"]]):
                worst = found
        previous = seg

    as_root = scope == "sudo" or any(s.sudo for s in segments)
    print_only = get_print_only_command(raw)
    if worst is None and flagged:
        worst = _impact(
            "caution",
            "Can change or remove things on your system. Check every path and flag.",
            "Print the command instead of running it",
            print_only,
        )
    if worst is None:
        if not as_root:
            return None
        return _impact(
            "info",
            "Runs as administrator (root), so it can affect the whole system.",
            "Print the command instead of running it",
            print_only,
        )

    if as_root:
        worst["impact"] += " Runs as administrator (root), so nothing will stop a mistake."
    # $(...) and backticks would still execute inside a "safe" command, and a
    # reused pipeline prefix could itself be destructive: fall back to printing.
    reused = _segments(worst["safe_command"])
    unsafe = any(_segment_impact(s, None) or s.overwrites for s in reused)
    if unsafe or "$(" in raw or "`" in raw:
        worst["safe_label"] = "Print the command instead of running it"
        worst["safe_command"] = print_only
    return worst


# ---------------------------------------------------------------------------
# Gotchas
# ---------------------------------------------------------------------------


def get_gotcha_tips(cmd_text: str) -> List[str]:
    """Return the common-mistake note for each distinct command in the text."""
    tips: List[str] = []
    for seg in _segments(cmd_text):
        tip = GOTCHA_TIPS.get(seg.base)
        if tip and tip not in tips:
            tips.append(tip)
    return tips


def get_value_hint(template: str, key: str, value: str) -> Optional[str]:
    """Warn when a placeholder value has spaces but would not be quoted."""
    value = value.strip()
    if not re.search(r"\s", value) or value[0] in "'\"" or "\\ " in value:
        return None
    for tok in _tokenize(template):
        if f"<{key}>" in tok and not re.search(r"['\"]", tok):
            return f'"{value}" contains spaces. Put quotes around it, or it is read as separate items.'
    return None


# ---------------------------------------------------------------------------
# All flags
# ---------------------------------------------------------------------------


class FlagTarget(NamedTuple):
    """A command whose full flag list can be shown."""

    command: str
    subcommand: Optional[str]
    used: FrozenSet[str]  # flags present in the text being explained


class FlagInfo(NamedTuple):
    header: str
    summary: str  # plain English when we have it, else the manual's first sentence
    details: str
    group: str  # "used" | "everyday" | "more"


def get_flag_targets(cmd_text: str) -> List[FlagTarget]:
    """List each distinct command in the text, in order."""
    targets: Dict[str, FlagTarget] = {}

    def add(name: str, args: List[str]) -> None:
        if not name or PLACEHOLDER_RE.search(name):
            return
        pills = explain_command_tokens(" ".join([name, *args]))
        used = {p["token"].split("=", 1)[0] for p in pills if p["kind"] == "flag"}
        first = args[0] if args and re.match(r"[a-z][a-z-]*\Z", args[0]) else None
        if name in targets:
            used |= targets[name].used
            first = targets[name].subcommand
        targets[name] = FlagTarget(name, first, frozenset(used))

    for seg in _segments(cmd_text):
        if seg.sudo:
            add("sudo", seg.sudo[1:])
        add(seg.base, seg.args)
    return list(targets.values())


def build_flag_list(target: FlagTarget, manual: Iterable[FlagEntry]) -> List[FlagInfo]:
    """Merge manual entries with our plain-English notes, most relevant first."""
    plain = COMMAND_FLAGS.get(target.command, {})
    infos: List[FlagInfo] = []
    covered = set()
    for entry in manual:
        notes = [plain[n] for n in entry.names if n in plain]
        covered.update(entry.names)
        first_sentence = re.split(r"(?<=[a-z)])\.\s|\n", entry.text, maxsplit=1)[0]
        group = "more"
        if target.used.intersection(entry.names):
            group = "used"
        elif notes:
            group = "everyday"
        summary = notes[0] if notes else first_sentence or "No description in the manual."
        infos.append(FlagInfo(entry.header, summary, entry.text, group))
    # Notes the manual lacks, or every note when the manual is not installed.
    for flag, note in plain.items():
        if flag not in covered:
            infos.append(FlagInfo(flag, note, "", "used" if flag in target.used else "everyday"))
    order = {"used": 0, "everyday": 1, "more": 2}
    return sorted(infos, key=lambda info: order[info.group])
