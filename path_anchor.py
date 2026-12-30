#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""path-anchor-ai — one-time workspace path anchor for AI coding sessions.

Zero-dependency Python 3.9+ CLI.

The idea: instead of letting every new AI session spend credits re-discovering
your project layout (and sometimes running commands from the wrong folder),
scan the project ONCE, freeze the result into two small files at the project
root, and give every new session a compact "path anchor" prompt block.

Files written at the project root:
  * .path-anchor.json   machine-readable anchor (schema: path-anchor/v1)
  * WORKSPACE_MAP.md    compact human/AI-readable map of folders, entry points,
                        package managers, virtualenvs and resolved runtime paths

Security defaults:
  * .env files, key files and credential-like file names are never listed or opened.
  * The user's home directory in absolute paths is masked as `~` (--mask-home,
    on by default) so the anchor files are safe to commit.
  * No network calls, no telemetry, no third-party dependencies.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

TOOL_NAME = "path-anchor-ai"
VERSION = "1.0.0"
SCHEMA = "path-anchor/v1"
ANCHOR_FILE = ".path-anchor.json"
MAP_FILE = "WORKSPACE_MAP.md"
DEFAULT_MAX_DEPTH = 6
DEFAULT_MAX_FILES = 50000

# ---------------------------------------------------------------------------
# Static knowledge tables
# ---------------------------------------------------------------------------

# Code file extensions -> language display name. Docs/config formats such as
# .md/.json/.yaml are intentionally NOT counted as programming languages.
CODE_LANG: Dict[str, str] = {
    ".py": "Python",
    ".pyi": "Python",
    ".ipynb": "Python (notebook)",
    ".js": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".jsx": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".mts": "TypeScript",
    ".cts": "TypeScript",
    ".java": "Java",
    ".kt": "Kotlin",
    ".kts": "Kotlin",
    ".go": "Go",
    ".rs": "Rust",
    ".rb": "Ruby",
    ".php": "PHP",
    ".cs": "C#",
    ".c": "C",
    ".h": "C/C++ header",
    ".cpp": "C++",
    ".cc": "C++",
    ".cxx": "C++",
    ".hpp": "C++",
    ".swift": "Swift",
    ".dart": "Dart",
    ".sh": "Shell",
    ".bash": "Shell",
    ".zsh": "Shell",
    ".ps1": "PowerShell",
    ".sql": "SQL",
    ".html": "HTML",
    ".htm": "HTML",
    ".css": "CSS",
    ".scss": "SCSS",
    ".sass": "SCSS",
    ".less": "CSS",
    ".vue": "Vue",
    ".svelte": "Svelte",
    ".lua": "Lua",
    ".r": "R",
    ".scala": "Scala",
    ".ex": "Elixir",
    ".exs": "Elixir",
    ".erl": "Erlang",
    ".hs": "Haskell",
    ".clj": "Clojure",
    ".groovy": "Groovy",
    ".pl": "Perl",
    ".fs": "F#",
    ".vb": "Visual Basic",
    ".mm": "Objective-C++",
    ".zig": "Zig",
    ".nim": "Nim",
    ".jl": "Julia",
}

# Directories that are never walked (dependencies, caches, build output,
# VCS metadata, virtualenvs, IDE state, secret directories).
EXCLUDED_DIRS = {
    ".git", ".hg", ".svn",
    "node_modules", "bower_components", "vendor",
    ".venv", "venv", "env", ".virtualenv", "virtualenv",
    "__pycache__", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".tox", ".nox", ".eggs",
    ".next", ".nuxt", ".svelte-kit", ".parcel-cache", ".turbo", ".cache",
    "dist", "build", "target", "out", "coverage", "htmlcov",
    ".idea", ".vscode",
    ".gradle", ".dart_tool", ".pub-cache",
    ".ssh", ".aws", ".gnupg", ".kube", ".docker",
    "site-packages",
}

# Hidden helper dirs that are still useful to record (CI workflows).
ALLOWED_HIDDEN_DIRS = {".github"}

# Hidden manifest files worth recording by name only.
HIDDEN_MANIFESTS = {
    ".python-version", ".nvmrc", ".node-version", ".ruby-version", ".tool-versions",
}

MANIFEST_NAMES = {
    "package.json", "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lockb", "bun.lock",
    "requirements.txt", "pyproject.toml", "poetry.lock", "Pipfile", "Pipfile.lock",
    "setup.py", "setup.cfg", "environment.yml", "environment.yaml", "conda.yaml",
    "uv.lock", ".python-version",
    "go.mod", "go.sum", "Cargo.toml", "Cargo.lock",
    "Gemfile", "Gemfile.lock", "composer.json", "composer.lock",
    "build.gradle", "build.gradle.kts", "pom.xml", "pubspec.yaml", "mix.exs", "Package.swift",
    "Dockerfile", "docker-compose.yml", "docker-compose.yaml", "compose.yml",
    "Makefile", "justfile", ".nvmrc", ".node-version", ".ruby-version", "rust-toolchain.toml",
}

# Files that are never listed, counted or opened.
SENSITIVE_EXACT = {
    ".env", ".netrc", ".npmrc", ".pypirc", ".pgpass", ".htpasswd", ".ds_store",
    "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519",
    "credentials", "credentials.json", "secrets.json", "secrets.yaml", "secrets.yml",
}
SENSITIVE_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".jks", ".keystore", ".secret", ".env")
SENSITIVE_STEMS = {
    "secret", "secrets", "credential", "credentials", "apikey", "api_key",
    "token", "tokens", "passwd", "password", "private", "service_account", "service-account",
}
SENSITIVE_TOKENS = (
    "secret", "credential", "apikey", "api_key", "access_key", "private_key",
    "token", "password", "passwd", "passphrase", "service_account", "serviceaccount",
)
SENSITIVE_DATA_EXTS = {"json", "yml", "yaml", "toml", "txt", "ini", "cfg", "conf", "env", "xml", "key", "pem"}

# Directory name -> probable role.
ROLE_HINTS: Dict[str, str] = {
    "src": "source",
    "app": "source/app",
    "lib": "library",
    "pkg": "package",
    "packages": "monorepo packages",
    "apps": "monorepo apps",
    "tests": "tests",
    "test": "tests",
    "__tests__": "tests",
    "spec": "tests",
    "docs": "documentation",
    "doc": "documentation",
    "scripts": "scripts",
    "bin": "scripts/executables",
    "tools": "tools",
    "config": "config",
    "configs": "config",
    ".github": "CI workflows",
    "data": "data",
    "datasets": "data",
    "assets": "assets",
    "public": "static assets",
    "static": "static assets",
    "images": "assets",
    "templates": "templates",
    "examples": "examples",
    "notebooks": "notebooks",
    "api": "API/routes",
    "routes": "API/routes",
    "server": "backend/server",
    "backend": "backend",
    "client": "frontend/client",
    "frontend": "frontend",
    "web": "frontend/web",
    "mobile": "mobile app",
    "components": "UI components",
    "pages": "UI pages",
    "styles": "styles",
    "hooks": "UI hooks",
    "utils": "utilities",
    "helpers": "utilities",
    "models": "models",
    "migrations": "DB migrations",
    "db": "DB",
    "database": "DB",
    "infra": "infrastructure",
    "deploy": "deployment",
    "docker": "deployment",
    "k8s": "deployment",
    "ci": "CI",
    "benchmarks": "benchmarks",
    "bench": "benchmarks",
    "fixtures": "test fixtures",
    "mocks": "test mocks",
    "locales": "i18n",
    "i18n": "i18n",
}

# Candidate entry-point files, checked at the project root and a few common
# sub-folders. Only files that actually exist are recorded.
PY_ENTRY_CANDIDATES = [
    "main.py", "app.py", "run.py", "cli.py", "manage.py", "server.py", "bot.py",
    "src/main.py", "src/app.py", "src/cli.py", "src/__main__.py", "app/main.py",
]
JS_ENTRY_CANDIDATES = [
    "index.js", "server.js", "app.js", "main.js", "index.mjs", "index.cjs",
    "index.ts", "server.ts", "app.ts", "main.ts",
    "src/index.js", "src/index.ts", "src/main.js", "src/main.ts",
    "src/server.js", "src/server.ts", "src/app.js", "src/app.tsx", "src/main.tsx",
]
OTHER_ENTRY_CANDIDATES: Dict[str, str] = {
    "main.go": "go",
    "src/main.rs": "rust",
    "src/lib.rs": "rust",
    "app.rb": "ruby",
    "config.ru": "ruby",
    "index.php": "php",
    "Program.cs": "dotnet",
}

# Runtime tools resolved via PATH (the running Python interpreter is recorded
# separately under the key "python").
TOOL_NAMES = [
    "python3", "pip", "pip3", "uv", "poetry", "pipenv",
    "node", "npm", "npx", "pnpm", "yarn", "bun",
    "go", "cargo", "rustc", "java", "ruby", "php", "dotnet",
    "git", "docker", "make",
]

VENV_NAMES = [".venv", "venv", "env", ".virtualenv"]

# Cost-note defaults — these are ASSUMPTIONS, not measurements.
DEFAULT_COST_ASSUMPTIONS = {
    "sessions": 20,
    "recon_tokens": 4000,
    "prompt_tokens": 250,
    "scan_tokens": 1500,
    "price_per_mtok": 3.0,
}
COST_SCENARIOS = [
    ("small", 1500),
    ("medium", 4000),
    ("large", 8000),
]

# Matches a home-directory path only at an absolute-path position (start of
# text or after whitespace/quote/separator), not a "/home" or "/Users" segment
# buried inside another path such as /tmp/home/demo-app or /srv/Users/x.
HOME_LEAK_RE = re.compile(
    r"(?:^|(?<=[\s\"'=:(,]))(?:[A-Za-z]:)?[\\/](?:Users|home)[\\/][^\\/\s\"']+"
)
ROOT_DIR_LEAK_RE = re.compile(r"(?:^|[^\w])/root(?:[\\/]|$)")


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def iso_now() -> str:
    """Local time with UTC offset, second precision (ISO 8601)."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


def parse_iso(text: str) -> Optional[datetime]:
    if not isinstance(text, str) or not text.strip():
        return None
    raw = text.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _ext_of(path: str) -> str:
    return os.path.splitext(path)[1].lower()


def _basename(rel: str) -> str:
    return rel.rsplit("/", 1)[-1]


def is_sensitive_file(name: str) -> bool:
    """True for file names that must never be listed, counted or opened.

    The credential-word check looks anywhere in the name part (everything
    before the *last* extension) and compares against the last extension, so
    names like ``secrets.local.json``, ``auth_token.json``,
    ``credentials-prod.json``, ``db_password.txt`` and ``private_key.json``
    are caught as well as ``secrets.json`` and ``token.json``.
    """
    low = name.lower()
    if low == ".env" or low.startswith(".env.") or low.endswith(".env"):
        return True
    if low in SENSITIVE_EXACT:
        return True
    if low.startswith(("id_rsa", "id_dsa", "id_ecdsa", "id_ed25519")):
        return True
    if any(low.endswith(sfx) for sfx in SENSITIVE_SUFFIXES):
        return True
    if "." in low:
        base, last_ext = low.rsplit(".", 1)
        if last_ext in SENSITIVE_DATA_EXTS:
            normalized = base.replace("-", "_")
            if any(tok in normalized for tok in SENSITIVE_TOKENS):
                return True
    return False


def mask_path(path_str: Any) -> str:
    """Mask the user's home directory in an absolute path as `~`.

    Handles the real home directory (from the environment) plus generic
    /Users/<name>, /home/<name> and C:\\Users\\<name> prefixes so paths stay
    readable while never exposing a personal username.
    """
    if path_str is None:
        return ""
    s = str(path_str)
    if not s:
        return s
    try:
        home = os.path.expanduser("~")
    except Exception:  # pragma: no cover - extremely rare
        home = ""
    if home and home not in ("~", "/", "\\"):
        candidates = {home, home.replace("\\", "/"), home.replace("/", "\\")}
        for h in sorted(candidates, key=len, reverse=True):
            if not h:
                continue
            if s == h:
                return "~"
            if s.startswith(h + "/") or s.startswith(h + "\\"):
                s = "~" + s[len(h):]
                break
    m = re.match(r"^(?:[A-Za-z]:)?[\\/](?:Users|home)[\\/][^\\/]+", s)
    if m:
        s = "~" + s[m.end():]
    return s


def mask_text(text: Any) -> str:
    """Mask home-directory-looking substrings anywhere in a text value."""
    if text is None:
        return ""
    s = str(text)
    if not s:
        return s
    try:
        home = os.path.expanduser("~")
    except Exception:  # pragma: no cover
        home = ""
    if home and home not in ("~", "/", "\\"):
        s = s.replace(home, "~")
    s = HOME_LEAK_RE.sub("~", s)
    s = re.sub(r"/root(?=[\\/]|$|\s)", "~", s)
    return s


def _versions_match(a: Any, b: Any) -> bool:
    """Compare version strings loosely (e.g. '3.12.16' vs 'Python 3.12.16')."""
    sa = "" if a is None else str(a).strip()
    sb = "" if b is None else str(b).strip()
    if sa == sb:
        return True
    nums_a = re.findall(r"\d+(?:\.\d+)+", sa)
    nums_b = re.findall(r"\d+(?:\.\d+)+", sb)
    if nums_a and nums_b:
        return nums_a[0] == nums_b[0]
    return False


def _norm_compare_path(p: Any) -> str:
    s = str(p or "").strip()
    if not s:
        return ""
    s = os.path.normcase(s.replace("\\", "/") if os.name == "nt" else s)
    while len(s) > 1 and s.endswith(("/", os.sep)):
        s = s[:-1]
    return s


def _md_cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ").strip()


def _iter_strings(obj: Any) -> Iterable[str]:
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _iter_strings(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from _iter_strings(v)


def find_unmasked_home_paths(obj: Any) -> List[str]:
    """Return sample strings that still contain an absolute home-like path."""
    hits: List[str] = []
    for s in _iter_strings(obj):
        if HOME_LEAK_RE.search(s) or ROOT_DIR_LEAK_RE.search(s):
            hits.append(s)
    return hits


def find_unmasked_home_paths_in_text(text: str) -> List[str]:
    hits: List[str] = []
    if not text:
        return hits
    for m in HOME_LEAK_RE.finditer(text):
        hits.append(m.group(0))
    for m in ROOT_DIR_LEAK_RE.finditer(text):
        hits.append("/root")
    return hits


# ---------------------------------------------------------------------------
# Scanning
# ---------------------------------------------------------------------------

def walk_project(
    root: Path,
    max_depth: int = DEFAULT_MAX_DEPTH,
    max_files: int = DEFAULT_MAX_FILES,
) -> Dict[str, Any]:
    """Walk the project, skipping excluded dirs and sensitive files.

    Returns {"files": [...], "dirs": [...], "truncated": bool,
             "skipped_sensitive": int}. All paths are POSIX-relative strings.
    """
    files: List[str] = []
    dirs: List[str] = []
    truncated = False
    skipped_sensitive = 0

    stack: List[Tuple[str, int]] = [("", 0)]
    while stack and not truncated:
        rel, depth = stack.pop()
        cur = root / rel if rel else root
        try:
            entries = sorted(os.scandir(cur), key=lambda e: e.name)
        except OSError:
            continue
        subdirs: List[Tuple[str, int]] = []
        for entry in entries:
            name = entry.name
            relpath = f"{rel}/{name}" if rel else name
            try:
                if entry.is_dir(follow_symlinks=False):
                    if name in EXCLUDED_DIRS:
                        continue
                    if name.startswith(".") and name not in ALLOWED_HIDDEN_DIRS:
                        continue
                    dirs.append(relpath)
                    if depth + 1 < max_depth:
                        subdirs.append((relpath, depth + 1))
                elif entry.is_file(follow_symlinks=False):
                    if relpath in (ANCHOR_FILE, MAP_FILE):
                        continue
                    if is_sensitive_file(name):
                        skipped_sensitive += 1
                        continue
                    if name.startswith(".") and name not in HIDDEN_MANIFESTS:
                        continue
                    files.append(relpath)
                    if len(files) >= max_files:
                        truncated = True
                        break
            except OSError:
                continue
        if truncated:
            break
        # Push in reverse so the DFS visits directories in sorted order.
        for item in reversed(subdirs):
            stack.append(item)

    files.sort()
    dirs.sort()
    return {
        "files": files,
        "dirs": dirs,
        "truncated": truncated,
        "skipped_sensitive": skipped_sensitive,
    }


def read_package_json(root: Path, rel: str) -> Optional[Dict[str, Any]]:
    """Read only safe metadata keys from a package.json (never raw contents)."""
    p = root / rel
    try:
        if not p.is_file() or p.stat().st_size > 512 * 1024:
            return None
        with open(p, "r", encoding="utf-8", errors="replace") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            return None
        scripts_raw = data.get("scripts")
        scripts = sorted(k for k in scripts_raw if isinstance(k, str)) if isinstance(scripts_raw, dict) else []
        return {
            "name": data.get("name") if isinstance(data.get("name"), str) else None,
            "main": data.get("main") if isinstance(data.get("main"), str) else None,
            "scripts": scripts,
            "packageManager": data.get("packageManager") if isinstance(data.get("packageManager"), str) else None,
        }
    except (OSError, ValueError):
        return None


def detect_package_managers(
    manifests: List[str],
    pkg_infos: Dict[str, Dict[str, Any]],
) -> List[Dict[str, Any]]:
    found: Dict[str, Dict[str, Any]] = {}

    def add(name: str, ecosystem: str, evidence: str) -> None:
        item = found.setdefault(name, {"ecosystem": ecosystem, "evidence": set()})
        item["evidence"].add(evidence)

    names = {_basename(m) for m in manifests}

    for m in manifests:
        b = _basename(m)
        if b == "package-lock.json":
            add("npm", "node", m)
        elif b == "yarn.lock":
            add("yarn", "node", m)
        elif b == "pnpm-lock.yaml":
            add("pnpm", "node", m)
        elif b in ("bun.lockb", "bun.lock"):
            add("bun", "node", m)
        elif b == "requirements.txt" or (b.startswith("requirements-") and b.endswith(".txt")) or b in ("setup.py", "setup.cfg"):
            add("pip", "python", m)
        elif b == "pyproject.toml":
            if not ({"poetry.lock", "uv.lock", "Pipfile"} & names):
                add("pip", "python", m)
        elif b == "poetry.lock":
            add("poetry", "python", m)
        elif b == "Pipfile":
            add("pipenv", "python", m)
        elif b == "uv.lock":
            add("uv", "python", m)
        elif b in ("environment.yml", "environment.yaml", "conda.yaml"):
            add("conda", "python", m)
        elif b == "go.mod":
            add("go modules", "go", m)
        elif b == "Cargo.toml":
            add("cargo", "rust", m)
        elif b == "Gemfile":
            add("bundler", "ruby", m)
        elif b == "composer.json":
            add("composer", "php", m)
        elif b == "pubspec.yaml":
            add("pub", "dart", m)
        elif b in ("build.gradle", "build.gradle.kts"):
            add("gradle", "java/kotlin", m)
        elif b == "pom.xml":
            add("maven", "java/kotlin", m)
        elif b == "mix.exs":
            add("mix", "elixir", m)
        elif b == "Package.swift":
            add("swiftpm", "swift", m)

    node_pms = {n for n, v in found.items() if v["ecosystem"] == "node"}
    for rel, info in sorted(pkg_infos.items()):
        if not info:
            continue
        pm_field = info.get("packageManager")
        if isinstance(pm_field, str) and pm_field.strip():
            pm = pm_field.split("@")[0].strip().lower()
            if pm in {"npm", "yarn", "pnpm", "bun"}:
                add(pm, "node", f"{rel}#packageManager")
                continue
        if rel.endswith("package.json"):
            if not node_pms:
                add("npm", "node", f"{rel} (default, no lockfile)")
            elif "npm" in found:
                found["npm"]["evidence"].add(rel)

    return [
        {"name": n, "ecosystem": v["ecosystem"], "evidence": sorted(v["evidence"])}
        for n, v in sorted(found.items(), key=lambda kv: (kv[1]["ecosystem"], kv[0]))
    ]


def _primary_node_pm(package_managers: List[Dict[str, Any]]) -> str:
    for pm in package_managers:
        if pm.get("ecosystem") == "node" and pm.get("name") in {"npm", "yarn", "pnpm", "bun"}:
            return pm["name"]
    return "npm"


def _node_script_cmd(pm: str, script: str) -> str:
    if script in ("start", "test"):
        return f"{pm} {script}"
    if pm == "npm":
        return f"npm run {script}"
    if pm == "bun":
        return f"bun run {script}"
    return f"{pm} {script}"


def _node_run_hint(rel: str) -> str:
    ext = _ext_of(rel)
    if ext in (".ts", ".tsx", ".mts", ".cts"):
        return f"npx tsx {rel}"
    return f"node {rel}"


def detect_entry_points(
    files: List[str],
    manifests: List[str],
    pkg_infos: Dict[str, Dict[str, Any]],
    package_managers: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    files_set = set(files)
    entries: List[Dict[str, Any]] = []
    seen_keys = set()

    def add_entry(entry: Dict[str, Any]) -> None:
        key = (entry.get("kind"), entry.get("path"), entry.get("name"))
        if key in seen_keys:
            return
        seen_keys.add(key)
        entries.append(entry)

    for p in PY_ENTRY_CANDIDATES:
        if p in files_set:
            add_entry({"path": p, "kind": "python", "source": "filename", "hint": f"python3 {p}"})
    for p in JS_ENTRY_CANDIDATES:
        if p in files_set:
            add_entry({"path": p, "kind": "node", "source": "filename", "hint": _node_run_hint(p)})
    for p, kind in OTHER_ENTRY_CANDIDATES.items():
        if p in files_set:
            if kind == "go":
                hint = "go run ."
            elif kind == "rust":
                hint = "cargo run"
            elif kind == "ruby":
                hint = "bundle exec rackup" if p == "config.ru" else f"ruby {p}"
            elif kind == "php":
                hint = "php -S localhost:8000"
            elif kind == "dotnet":
                hint = "dotnet run"
            else:
                hint = p
            add_entry({"path": p, "kind": kind, "source": "filename", "hint": hint})
    for rel in sorted(f for f in files if re.fullmatch(r"cmd/[^/]+/main\.go", f)):
        add_entry({"path": rel, "kind": "go", "source": "filename", "hint": f"go run ./{rel.split('/')[1]}"})

    pm = _primary_node_pm(package_managers)
    for pkg_rel, info in sorted(pkg_infos.items()):
        if not info:
            continue
        main = info.get("main")
        if isinstance(main, str) and main.strip():
            base_dir = pkg_rel.rsplit("/", 1)[0] if "/" in pkg_rel else ""
            rel_main = os.path.normpath(os.path.join(base_dir, main)).replace("\\", "/")
            if rel_main.startswith("./"):
                rel_main = rel_main[2:]
            if rel_main in files_set:
                add_entry({"path": rel_main, "kind": "node", "source": f"{pkg_rel}:main", "hint": _node_run_hint(rel_main)})
        for script in (info.get("scripts") or [])[:20]:
            add_entry({
                "path": pkg_rel,
                "kind": "node-script",
                "name": script,
                "source": f"{pkg_rel}:scripts",
                "hint": _node_script_cmd(pm, script),
            })

    return entries


def detect_venvs(root: Path) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    active = os.environ.get("VIRTUAL_ENV")
    active_norm = os.path.normcase(os.path.normpath(os.path.abspath(active))) if active else None
    for name in VENV_NAMES:
        vdir = root / name
        if not vdir.is_dir():
            continue
        if os.name == "nt":
            rel_candidates = [f"{name}/Scripts/python.exe", f"{name}/Scripts/python3.exe"]
        else:
            rel_candidates = [f"{name}/bin/python", f"{name}/bin/python3"]
        chosen = None
        exists = False
        for rc in rel_candidates:
            if (root / rc).exists():
                chosen = rc
                exists = True
                break
        if chosen is None:
            chosen = rel_candidates[0]
        vdir_norm = os.path.normcase(os.path.normpath(str(vdir)))
        out.append({
            "path": name,
            "python": chosen,
            "python_exists": exists,
            "pyvenv_cfg": (vdir / "pyvenv.cfg").is_file(),
            "active": bool(active_norm and vdir_norm == active_norm),
        })
    return out


def _probe_version(cmd_path: str, timeout: float = 2.0) -> Optional[str]:
    try:
        if os.name == "nt" and cmd_path.lower().endswith((".cmd", ".bat")):
            proc = subprocess.run(
                f'"{cmd_path}" --version',
                shell=True,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        else:
            proc = subprocess.run(
                [cmd_path, "--version"],
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        out = (proc.stdout or "") + "\n" + (proc.stderr or "")
        for line in out.splitlines():
            line = " ".join(line.strip().split())
            if line:
                return line[:60]
    except Exception:
        return None
    return None


def detect_tools(mask_home: bool = True, collect_versions: bool = True) -> Dict[str, Dict[str, Any]]:
    def mp(p: str) -> str:
        return mask_path(p) if mask_home else p

    tools: Dict[str, Dict[str, Any]] = {
        "python": {
            "path": mp(sys.executable),
            "version": platform.python_version(),
            "source": "interpreter",
        }
    }
    for name in TOOL_NAMES:
        w = shutil.which(name)
        if not w:
            continue
        ver = _probe_version(w) if collect_versions else None
        if ver and mask_home:
            ver = mask_text(ver)
        tools[name] = {"path": mp(w), "version": ver}
    return tools


def detect_git(root: Path) -> Dict[str, Any]:
    g = root / ".git"
    if not g.exists():
        return {"is_repo": False, "branch": None}
    branch = None
    head = g / "HEAD"
    if head.is_file():
        try:
            with open(head, "r", encoding="utf-8", errors="replace") as fh:
                text = fh.read().strip()
            if text.startswith("ref:"):
                branch = text.split("/")[-1].strip() or None
            elif re.fullmatch(r"[0-9a-f]{7,40}", text):
                branch = "detached@" + text[:7]
        except OSError:
            pass
    return {"is_repo": True, "branch": branch}


def build_key_folders(
    dirs: List[str],
    files: List[str],
    max_folders: int = 60,
) -> List[Dict[str, Any]]:
    top_dirs = [d for d in dirs if "/" not in d]
    out: List[Dict[str, Any]] = []
    for d in top_dirs[:max_folders]:
        prefix = d + "/"
        dfiles = [f for f in files if f.startswith(prefix)]
        code = [f for f in dfiles if _ext_of(f) in CODE_LANG]
        lang_counts = Counter(CODE_LANG[_ext_of(f)] for f in code)
        top_langs = [
            {"language": k, "files": v}
            for k, v in sorted(lang_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
        ]
        out.append({
            "path": d,
            "role": ROLE_HINTS.get(d.lower(), "folder"),
            "files": len(dfiles),
            "code_files": len(code),
            "languages": top_langs,
        })
    return out


def build_commands(
    entries: List[Dict[str, Any]],
    manifests: List[str],
    files: List[str],
) -> Dict[str, str]:
    cmds: Dict[str, str] = {}
    scripts = {e.get("name"): e for e in entries if e.get("kind") == "node-script"}

    for pref in ("dev", "start"):
        if pref in scripts and scripts[pref].get("hint"):
            cmds["run"] = scripts[pref]["hint"]
            break
    if "run" not in cmds:
        for e in entries:
            if e.get("kind") != "node-script" and e.get("hint"):
                cmds["run"] = e["hint"]
                break

    manifest_names = {_basename(m) for m in manifests}
    if "test" in scripts and scripts["test"].get("hint"):
        cmds["test"] = scripts["test"]["hint"]
    elif any(f.startswith("tests/") and f.endswith(".py") for f in files) or any(
        _basename(f).startswith("test_") and f.endswith(".py") for f in files
    ):
        cmds["test"] = "python3 -m unittest discover -s tests"
    elif "go.mod" in manifest_names:
        cmds["test"] = "go test ./..."
    elif "Cargo.toml" in manifest_names:
        cmds["test"] = "cargo test"

    cmds["verify"] = "python3 path_anchor.py verify"
    cmds["refresh"] = "python3 path_anchor.py scan"
    return cmds


def build_anchor(
    root: Any,
    *,
    max_depth: int = DEFAULT_MAX_DEPTH,
    mask_home: bool = True,
    collect_versions: bool = True,
    max_files: int = DEFAULT_MAX_FILES,
) -> Dict[str, Any]:
    """Scan a project and return the anchor dictionary (nothing is written)."""
    root_path = Path(root).resolve()
    if not root_path.exists():
        raise FileNotFoundError(f"프로젝트 폴더를 찾을 수 없습니다: {root_path}")
    if not root_path.is_dir():
        raise NotADirectoryError(f"프로젝트 경로가 폴더가 아닙니다: {root_path}")

    walk = walk_project(root_path, max_depth=max_depth, max_files=max_files)
    files = walk["files"]
    dirs = walk["dirs"]

    manifests = sorted(
        f for f in files
        if _basename(f) in MANIFEST_NAMES and f.count("/") <= 2
    )

    pkg_infos: Dict[str, Dict[str, Any]] = {}
    for m in manifests:
        if _basename(m) == "package.json":
            info = read_package_json(root_path, m)
            if info:
                pkg_infos[m] = info

    package_managers = detect_package_managers(manifests, pkg_infos)
    entry_points = detect_entry_points(files, manifests, pkg_infos, package_managers)
    commands = build_commands(entry_points, manifests, files)
    venvs = detect_venvs(root_path)
    key_folders = build_key_folders(dirs, files)
    tools = detect_tools(mask_home=mask_home, collect_versions=collect_versions)
    git = detect_git(root_path)

    lang_counter: Counter = Counter()
    for f in files:
        ext = _ext_of(f)
        if ext in CODE_LANG:
            lang_counter[CODE_LANG[ext]] += 1
    languages = [
        {"language": lang, "files": count}
        for lang, count in sorted(lang_counter.items(), key=lambda kv: (-kv[1], kv[0]))
    ]

    root_display = mask_path(str(root_path)) if mask_home else str(root_path)
    project_name = root_path.name or "project"
    if mask_home:
        # mask_path already masked the home prefix; do NOT run mask_text over it
        # again, or a path like /tmp/home/demo-app would be mangled to /tmp~.
        project_name = mask_text(project_name)

    anchor: Dict[str, Any] = {
        "schema": SCHEMA,
        "tool": TOOL_NAME,
        "tool_version": VERSION,
        "generated_at": iso_now(),
        "masked": bool(mask_home),
        "project": {
            "name": project_name,
            "root": root_display,
        },
        "platform": {
            "os": platform.system(),
            "python": platform.python_version(),
        },
        "commands": commands,
        "entry_points": entry_points,
        "package_managers": package_managers,
        "manifests": manifests,
        "venvs": venvs,
        "key_folders": key_folders,
        "languages": languages,
        "tools": tools,
        "git": git,
        "counts": {
            "files": len(files),
            "directories": len(dirs),
            "truncated": walk["truncated"],
            "skipped_sensitive": walk["skipped_sensitive"],
            "max_depth": max_depth,
        },
    }
    return anchor


# ---------------------------------------------------------------------------
# WORKSPACE_MAP.md rendering
# ---------------------------------------------------------------------------

def render_workspace_map(anchor: Dict[str, Any]) -> str:
    project = anchor.get("project", {})
    platform_info = anchor.get("platform", {})
    commands = anchor.get("commands", {}) or {}
    tools = anchor.get("tools", {}) or {}
    entry_points = anchor.get("entry_points", []) or []
    key_folders = anchor.get("key_folders", []) or []
    languages = anchor.get("languages", []) or []
    manifests = anchor.get("manifests", []) or []
    package_managers = anchor.get("package_managers", []) or []
    venvs = anchor.get("venvs", []) or []
    git = anchor.get("git", {}) or {}
    counts = anchor.get("counts", {}) or {}

    masked = bool(anchor.get("masked", True))
    lines: List[str] = []
    lines.append(f"# Workspace Map — {project.get('name', 'project')}")
    lines.append("")
    lines.append(
        f"> Auto-generated by **{TOOL_NAME}** v{anchor.get('tool_version', VERSION)} "
        f"at `{anchor.get('generated_at', '')}`. Do not edit by hand."
    )
    lines.append(
        "> Refresh: `python3 path_anchor.py scan` · Check: `python3 path_anchor.py verify` · "
        "Session prompt: `python3 path_anchor.py prompt`"
    )
    if masked:
        lines.append("> Paths: your home directory is masked as `~` — these files are safe to commit.")
    else:
        lines.append("> Paths: **absolute paths included (`--no-mask-home`)** — review before sharing or committing.")
    lines.append("")

    lines.append("## Quick anchor")
    lines.append("")
    lines.append("| Item | Value |")
    lines.append("|---|---|")
    lines.append(f"| Project root | `{_md_cell(project.get('root', '.'))}` |")
    os_py = f"{platform_info.get('os', '?')} / Python {platform_info.get('python', '?')}"
    lines.append(f"| OS / Python | {_md_cell(os_py)} |")
    if commands.get("run"):
        lines.append(f"| Run | `{_md_cell(commands['run'])}` |")
    if commands.get("test"):
        lines.append(f"| Test | `{_md_cell(commands['test'])}` |")
    if package_managers:
        pm_text = ", ".join(
            f"{pm.get('name')} ({', '.join(pm.get('evidence', [])[:2])})" for pm in package_managers
        )
        lines.append(f"| Package managers | {_md_cell(pm_text)} |")
    if venvs:
        venv_text = "; ".join(
            f"`{v.get('path')}` -> `{v.get('python')}`" + ("" if v.get("python_exists") else " (python missing!)")
            for v in venvs
        )
        lines.append(f"| Virtual env | {_md_cell(venv_text)} |")
    if git.get("is_repo"):
        branch = git.get("branch") or "(detached)"
        lines.append(f"| Git | repo, branch `{_md_cell(branch)}` |")
    lines.append(
        f"| Files scanned | {counts.get('files', 0)} files, {counts.get('directories', 0)} dirs"
        + (" (truncated)" if counts.get("truncated") else "")
        + " |"
    )
    lines.append("")

    lines.append("## Entry points")
    lines.append("")
    if entry_points:
        lines.append("| Path | Kind | Run hint |")
        lines.append("|---|---|---|")
        for e in entry_points:
            path = e.get("path", "")
            if e.get("kind") == "node-script" and e.get("name"):
                path = f"{path} [{e['name']}]"
            lines.append(
                f"| `{_md_cell(path)}` | {_md_cell(e.get('kind', ''))} | `{_md_cell(e.get('hint', ''))}` |"
            )
    else:
        lines.append("_No runnable entry point detected — add one manually if you know it._")
    lines.append("")

    lines.append("## Folder map")
    lines.append("")
    if key_folders:
        lines.append("| Folder | Role | Files | Languages |")
        lines.append("|---|---|---|---|")
        for f in key_folders:
            langs = ", ".join(
                f"{lang.get('language')} ({lang.get('files')})" for lang in (f.get("languages") or [])
            ) or "-"
            lines.append(
                f"| `{_md_cell(f.get('path', ''))}/` | {_md_cell(f.get('role', ''))} | "
                f"{f.get('files', 0)} | {_md_cell(langs)} |"
            )
    else:
        lines.append("_No sub-folders detected._")
    lines.append("")

    lines.append("## Languages (code files only)")
    lines.append("")
    if languages:
        lines.append("| Language | Files |")
        lines.append("|---|---|")
        for lang in languages:
            lines.append(f"| {_md_cell(lang.get('language', ''))} | {lang.get('files', 0)} |")
    else:
        lines.append("_No code files detected._")
    lines.append("")

    lines.append("## Manifests")
    lines.append("")
    if manifests:
        for m in manifests:
            lines.append(f"- `{m}`")
    else:
        lines.append("_No package/build manifests detected._")
    lines.append("")

    lines.append("## Package managers")
    lines.append("")
    if package_managers:
        lines.append("| Manager | Ecosystem | Evidence |")
        lines.append("|---|---|---|")
        for pm in package_managers:
            lines.append(
                f"| {_md_cell(pm.get('name', ''))} | {_md_cell(pm.get('ecosystem', ''))} | "
                f"{_md_cell(', '.join(pm.get('evidence', [])))} |"
            )
    else:
        lines.append("_No package manager detected._")
    lines.append("")

    lines.append("## Runtimes & tools (resolved via PATH)")
    lines.append("")
    if tools:
        lines.append("| Tool | Path | Version |")
        lines.append("|---|---|---|")
        for name in sorted(tools):
            info = tools[name] or {}
            lines.append(
                f"| `{_md_cell(name)}` | `{_md_cell(info.get('path', ''))}` | "
                f"{_md_cell(info.get('version') or '-')} |"
            )
    else:
        lines.append("_No runtime tools recorded._")
    lines.append("")

    lines.append("## Rules for AI sessions")
    lines.append("")
    lines.append("1. Use the paths in this file first — do not re-scan the whole tree every session.")
    lines.append("2. Before exploring, run `python3 path_anchor.py verify`. If a path is missing, trust the error instead of guessing.")
    lines.append("3. After adding, moving or removing top-level folders, entry points, manifests or runtimes, run `python3 path_anchor.py scan`.")
    lines.append("4. Never read or print `.env`, key files or other secrets — this tool never records them.")
    lines.append("")
    return "\n".join(lines)


def write_anchor_files(root: Path, anchor: Dict[str, Any]) -> Tuple[Path, Path]:
    anchor_path = root / ANCHOR_FILE
    map_path = root / MAP_FILE
    with open(anchor_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(anchor, ensure_ascii=False, indent=2) + "\n")
    with open(map_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render_workspace_map(anchor))
    return anchor_path, map_path


def load_anchor(root: Path) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    p = root / ANCHOR_FILE
    if not p.is_file():
        return None, (
            f"앵커 파일이 없습니다: {ANCHOR_FILE} — 먼저 `python3 path_anchor.py init` 을 실행하세요."
        )
    try:
        with open(p, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        return None, f"앵커 파일을 읽을 수 없습니다 ({ANCHOR_FILE}): {exc}"
    if not isinstance(data, dict):
        return None, f"앵커 파일 형식이 올바르지 않습니다 ({ANCHOR_FILE}: JSON 객체가 아님)."
    return data, None


# ---------------------------------------------------------------------------
# verify
# ---------------------------------------------------------------------------

def _check(level: str, message: str, hint: str = "") -> Dict[str, str]:
    return {"level": level, "message": message, "hint": hint}


def _is_absolute_like(p: str) -> bool:
    if not isinstance(p, str):
        return False
    if p.startswith(("/", "\\", "~")):
        return True
    if re.match(r"^[A-Za-z]:[\\/]", p):
        return True
    return os.path.isabs(p)


def _collect_relative_paths(anchor: Dict[str, Any]) -> List[Tuple[str, str]]:
    out: List[Tuple[str, str]] = []
    for f in anchor.get("key_folders", []) or []:
        out.append(("폴더", f.get("path") if isinstance(f, dict) else None))
    for e in anchor.get("entry_points", []) or []:
        out.append(("진입점", e.get("path") if isinstance(e, dict) else None))
    for m in anchor.get("manifests", []) or []:
        out.append(("매니페스트", m))
    for v in anchor.get("venvs", []) or []:
        if isinstance(v, dict):
            out.append(("가상환경", v.get("path")))
            if v.get("python"):
                out.append(("가상환경 파이썬", v.get("python")))
    return out


def verify_anchor(root: Path, anchor: Dict[str, Any]) -> List[Dict[str, str]]:
    checks: List[Dict[str, str]] = []

    if anchor.get("schema") != SCHEMA:
        checks.append(_check(
            "error",
            f"지원하지 않는 앵커 스키마: {anchor.get('schema')!r} (기대: {SCHEMA})",
            "`python3 path_anchor.py scan` 으로 앵커를 다시 생성하세요.",
        ))
        return checks

    masked = bool(anchor.get("masked", True))

    # --- project root match ------------------------------------------------
    project = anchor.get("project", {}) if isinstance(anchor.get("project"), dict) else {}
    recorded_root = project.get("root", "")
    current_root_display = mask_path(str(root)) if masked else str(root)
    if recorded_root and _norm_compare_path(recorded_root) != _norm_compare_path(current_root_display):
        checks.append(_check(
            "warn",
            f"앵커의 루트 경로가 현재와 다릅니다 (기록: {recorded_root} · 현재: {current_root_display}) — 폴더를 이동/이름 변경했나요?",
            "맞는 폴더라면 `python3 path_anchor.py scan` 으로 갱신하세요.",
        ))
    else:
        checks.append(_check("ok", f"프로젝트 루트 일치: {current_root_display}"))

    # --- privacy: unmasked home paths --------------------------------------
    leaked = find_unmasked_home_paths(anchor)
    if leaked:
        sample = leaked[0][:100]
        if masked:
            checks.append(_check(
                "error",
                f"마스킹이 켜졌다고 기록됐지만 개인 홈 경로가 남아 있습니다: {sample}",
                "커밋/공유하지 말고 `python3 path_anchor.py scan` (기본 마스킹)으로 재생성하세요.",
            ))
        else:
            checks.append(_check(
                "warn",
                f"홈 경로가 그대로 기록됨 (--no-mask-home): {sample}",
                "공유·커밋 전에 `python3 path_anchor.py scan` (기본 마스킹)으로 재생성하세요.",
            ))
    else:
        checks.append(_check(
            "ok",
            "개인 홈 경로 마스킹 확인" + (" (홈 경로를 `~`로 가림)" if masked else ""),
        ))

    map_path = root / MAP_FILE
    if map_path.is_file():
        try:
            with open(map_path, "r", encoding="utf-8", errors="replace") as fh:
                map_text = fh.read()
            map_leaks = find_unmasked_home_paths_in_text(map_text)
            if map_leaks:
                if masked:
                    checks.append(_check(
                        "error",
                        f"{MAP_FILE} 에 개인 홈 경로가 남아 있습니다: {map_leaks[0][:100]}",
                        "커밋/공유하지 말고 `python3 path_anchor.py scan` 으로 재생성하세요.",
                    ))
                else:
                    checks.append(_check(
                        "warn",
                        f"{MAP_FILE} 에 홈 경로가 그대로 있습니다 (--no-mask-home)",
                        "공유·커밋 전에 기본 마스킹으로 재생성하세요.",
                    ))
        except OSError:
            checks.append(_check("warn", f"{MAP_FILE} 을 읽을 수 없습니다"))
    else:
        checks.append(_check(
            "error",
            f"{MAP_FILE} 파일 누락",
            "`python3 path_anchor.py scan` 으로 다시 생성하세요.",
        ))

    # --- path hygiene: relative only, no escaping --------------------------
    hygiene_errors: List[Dict[str, str]] = []
    for label, p in _collect_relative_paths(anchor):
        if not isinstance(p, str) or not p.strip():
            hygiene_errors.append(_check("error", f"{label} 경로 값이 비어 있거나 잘못됐습니다: {p!r}"))
            continue
        if _is_absolute_like(p):
            hygiene_errors.append(_check(
                "error",
                f"{label}에 절대 경로가 기록됨: {p}",
                "프로젝트 경로는 상대 경로여야 합니다. `python3 path_anchor.py scan` 으로 재생성하세요.",
            ))
            continue
        norm = os.path.normpath(p).replace("\\", "/")
        parts = [part for part in p.replace("\\", "/").split("/") if part]
        if ".." in parts or norm == ".." or norm.startswith("../"):
            hygiene_errors.append(_check(
                "error",
                f"{label} 경로가 프로젝트 밖을 가리킵니다: {p}",
                "`python3 path_anchor.py scan` 으로 재생성하세요.",
            ))
    if hygiene_errors:
        checks.extend(hygiene_errors)
    else:
        checks.append(_check("ok", "모든 경로가 프로젝트 상대 경로 (절대 경로·상위 경로 탈출 없음)"))

    # --- key folders -------------------------------------------------------
    folders = [f for f in (anchor.get("key_folders", []) or []) if isinstance(f, dict) and f.get("path")]
    missing_folders = []
    wrong_type = []
    for f in folders:
        p = root / f["path"]
        if not p.exists():
            missing_folders.append(f["path"])
        elif not p.is_dir():
            wrong_type.append(f["path"])
    if missing_folders:
        checks.append(_check(
            "error",
            f"핵심 폴더 누락: {', '.join(missing_folders[:8])}"
            + (f" 외 {len(missing_folders) - 8}개" if len(missing_folders) > 8 else "")
            + " (이동·삭제·이름 변경됨)",
            "실제 위치를 확인한 뒤 `python3 path_anchor.py scan` 으로 앵커를 갱신하세요.",
        ))
    if wrong_type:
        checks.append(_check(
            "error",
            f"폴더여야 할 경로가 폴더가 아님: {', '.join(wrong_type[:8])}",
            "`python3 path_anchor.py scan` 으로 앵커를 갱신하세요.",
        ))
    if folders and not missing_folders and not wrong_type:
        checks.append(_check("ok", f"핵심 폴더 {len(folders)}개 모두 존재"))

    # --- entry points ------------------------------------------------------
    entries = [e for e in (anchor.get("entry_points", []) or []) if isinstance(e, dict)]
    missing_entries = []
    script_problems = []
    checked_files = 0
    for e in entries:
        path = e.get("path")
        if not isinstance(path, str) or not path:
            continue
        p = root / path
        if e.get("kind") == "node-script":
            if not p.is_file():
                missing_entries.append(path)
                continue
            info = read_package_json(root, path)
            if info is not None:
                name = e.get("name")
                if name and name not in (info.get("scripts") or []):
                    script_problems.append(f"{path}:{name}")
            checked_files += 1
            continue
        if not p.exists():
            missing_entries.append(path)
        elif not p.is_file():
            missing_entries.append(path + " (파일 아님)")
        else:
            checked_files += 1
    if missing_entries:
        checks.append(_check(
            "error",
            f"진입점 파일 누락: {', '.join(missing_entries[:8])} (이동·삭제됨)",
            "실제 엔트리를 확인한 뒤 `python3 path_anchor.py scan` 으로 앵커를 갱신하세요.",
        ))
    if script_problems:
        checks.append(_check(
            "warn",
            f"package.json 스크립트가 사라졌습니다: {', '.join(script_problems[:8])}",
            "스크립트를 확인하고 `python3 path_anchor.py scan` 으로 갱신하세요.",
        ))
    if entries and not missing_entries:
        checks.append(_check("ok", f"진입점 {len(entries)}개 확인 (파일 {checked_files}개 존재)"))

    # --- manifests ---------------------------------------------------------
    manifests = [m for m in (anchor.get("manifests", []) or []) if isinstance(m, str)]
    missing_manifests = [m for m in manifests if not (root / m).is_file()]
    if missing_manifests:
        checks.append(_check(
            "error",
            f"매니페스트 누락: {', '.join(missing_manifests[:8])}",
            "`python3 path_anchor.py scan` 으로 앵커를 갱신하세요.",
        ))
    elif manifests:
        checks.append(_check("ok", f"매니페스트 {len(manifests)}개 확인"))

    # --- virtualenvs -------------------------------------------------------
    venvs = [v for v in (anchor.get("venvs", []) or []) if isinstance(v, dict)]
    for v in venvs:
        vpath = v.get("path")
        vpython = v.get("python")
        problems = []
        if not vpath or not (root / vpath).is_dir():
            problems.append(f"가상환경 폴더 누락: {vpath}")
        if not vpython or not (root / vpython).is_file():
            problems.append(f"가상환경 파이썬 실행 파일 누락: {vpython}")
        if problems:
            checks.append(_check(
                "error",
                "; ".join(problems),
                "가상환경을 다시 만들거나 `python3 path_anchor.py scan` 으로 갱신하세요.",
            ))
        else:
            checks.append(_check("ok", f"가상환경 확인: {vpath} -> {vpython}"))

    # --- runtime tool paths ------------------------------------------------
    tools = anchor.get("tools", {}) if isinstance(anchor.get("tools"), dict) else {}
    tool_warns = []
    for name, info in sorted(tools.items()):
        if not isinstance(info, dict):
            continue
        rec_path = info.get("path")
        if not rec_path:
            continue
        expanded = os.path.expanduser(rec_path) if str(rec_path).startswith("~") else str(rec_path)
        if not os.path.exists(expanded):
            tool_warns.append(_check(
                "warn",
                f"도구 경로가 사라졌거나 이동됨: {name} (기록: {rec_path})",
                "새 환경이거나 경로가 바뀌었으면 `python3 path_anchor.py scan` 으로 갱신하세요.",
            ))
            continue
        if name != "python":
            cur = shutil.which(name)
            if cur:
                cur_display = mask_path(cur) if masked else cur
                if _norm_compare_path(cur_display) != _norm_compare_path(rec_path):
                    tool_warns.append(_check(
                        "warn",
                        f"런타임 경로 변경: {name} 기록 {rec_path} -> 현재 {cur_display}",
                        "`python3 path_anchor.py scan` 으로 갱신하세요.",
                    ))
    if tool_warns:
        checks.extend(tool_warns)
    elif tools:
        checks.append(_check("ok", f"런타임 도구 경로 {len(tools)}개 확인"))

    # --- git ---------------------------------------------------------------
    git = anchor.get("git", {}) if isinstance(anchor.get("git"), dict) else {}
    if git.get("is_repo"):
        cur_git = detect_git(root)
        if not cur_git.get("is_repo"):
            checks.append(_check(
                "warn",
                "git 저장소가 아닙니다 (앵커 생성 당시: git 저장소)",
                "`.git` 폴더가 삭제되었는지 확인하고 `scan` 으로 갱신하세요.",
            ))
        elif git.get("branch") and cur_git.get("branch") and git.get("branch") != cur_git.get("branch"):
            checks.append(_check(
                "warn",
                f"브랜치 변경: {git.get('branch')} -> {cur_git.get('branch')}",
                "브랜치가 자주 바뀌면 정보일 뿐입니다. 필요 시 `scan` 으로 갱신하세요.",
            ))
        else:
            checks.append(_check("ok", f"git 저장소 확인 (브랜치: {cur_git.get('branch') or '-'})"))

    return checks


# ---------------------------------------------------------------------------
# doctor
# ---------------------------------------------------------------------------

def run_doctor(root: Path, anchor: Optional[Dict[str, Any]], anchor_err: Optional[str]) -> List[Dict[str, str]]:
    checks: List[Dict[str, str]] = []

    if anchor_err:
        checks.append(_check("error", anchor_err, "`python3 path_anchor.py init` 으로 앵커를 만드세요."))
    elif anchor is not None:
        checks.extend(verify_anchor(root, anchor))

        # Freshness
        gen = parse_iso(anchor.get("generated_at", ""))
        if gen is None:
            checks.append(_check("warn", "generated_at 시각을 해석할 수 없습니다", "`scan` 으로 재생성하세요."))
        else:
            now = datetime.now(timezone.utc)
            age_days = (now - gen.astimezone(timezone.utc)).total_seconds() / 86400.0
            if age_days > 30:
                checks.append(_check(
                    "warn",
                    f"앵커를 만든 뒤 {age_days:.1f}일 지났습니다",
                    "프로젝트가 바뀌었다면 `python3 path_anchor.py scan` 으로 갱신하세요.",
                ))
            else:
                checks.append(_check("ok", f"앵커 신선도: {max(age_days, 0):.1f}일 전 생성"))

        # Masking state note
        if bool(anchor.get("masked", True)):
            checks.append(_check("ok", "마스킹 ON (홈 경로를 `~`로 가림)"))
        else:
            checks.append(_check(
                "warn",
                "마스킹 OFF (--no-mask-home) — 앵커 파일에 절대 경로가 포함됩니다",
                "공유·커밋 전에 `python3 path_anchor.py scan` (기본 마스킹)으로 재생성하세요.",
            ))

        # Virtualenv activation
        venvs = [v for v in (anchor.get("venvs", []) or []) if isinstance(v, dict)]
        if venvs:
            active = sys.prefix != sys.base_prefix
            if active:
                checks.append(_check(
                    "ok",
                    f"가상환경 활성됨: {mask_path(sys.prefix) if anchor.get('masked', True) else sys.prefix}",
                ))
            else:
                vname = venvs[0].get("path", ".venv")
                activate = (
                    f".{os.sep}{vname}{os.sep}Scripts{os.sep}activate"
                    if os.name == "nt"
                    else f"source {vname}/bin/activate"
                )
                checks.append(_check(
                    "warn",
                    f"프로젝트에 가상환경이 있지만 현재 활성화되어 있지 않습니다 ({vname})",
                    f"`{activate}` 후 실행하세요 (PowerShell: `{vname}{os.sep}Scripts{os.sep}Activate.ps1`).",
                ))

        # Runtime tools: path + version drift
        tools = anchor.get("tools", {}) if isinstance(anchor.get("tools"), dict) else {}
        masked = bool(anchor.get("masked", True))
        drift_count = 0
        for name, info in sorted(tools.items()):
            if not isinstance(info, dict):
                continue
            rec_path = info.get("path")
            rec_ver = info.get("version")
            cur_which = sys.executable if name == "python" else shutil.which(name)
            if not cur_which:
                drift_count += 1
                checks.append(_check(
                    "warn",
                    f"런타임 도구를 PATH에서 찾을 수 없음: {name} (기록: {rec_path})",
                    "도구를 설치했는지 확인하고 `python3 path_anchor.py scan` 으로 갱신하세요.",
                ))
                continue
            cur_display = mask_path(cur_which) if masked else cur_which
            if rec_path and _norm_compare_path(rec_path) != _norm_compare_path(cur_display):
                drift_count += 1
                checks.append(_check(
                    "warn",
                    f"런타임 경로 변경: {name} 기록 {rec_path} -> 현재 {cur_display}",
                    "`python3 path_anchor.py scan` 으로 갱신하세요.",
                ))
                continue
            if rec_ver:
                cur_ver = _probe_version(cur_which)
                if cur_ver:
                    if masked:
                        cur_ver = mask_text(cur_ver)
                    if not _versions_match(rec_ver, cur_ver):
                        drift_count += 1
                        checks.append(_check(
                            "warn",
                            f"런타임 버전 변경: {name} 기록 {rec_ver} -> 현재 {cur_ver}",
                            "의도한 업그레이드면 `python3 path_anchor.py scan` 으로 갱신하세요.",
                        ))
        if tools and drift_count == 0:
            checks.append(_check("ok", f"런타임 도구 {len(tools)}개 경로·버전 드리프트 없음"))

    # --- environment checks (always run) -----------------------------------
    if sys.version_info >= (3, 9):
        checks.append(_check("ok", f"Python {platform.python_version()} (3.9+ 요구 충족)"))
    else:
        checks.append(_check("error", f"Python {platform.python_version()} — 3.9 이상이 필요합니다"))

    path_env = os.environ.get("PATH", "")
    path_entries = [e for e in path_env.split(os.pathsep) if e]
    masked_display = bool(anchor.get("masked", True)) if anchor else True
    if not path_entries:
        checks.append(_check("error", "PATH 환경변수가 비어 있습니다", "셸 설정에서 PATH를 복구하세요."))
    else:
        missing = [e for e in path_entries if not os.path.isdir(e)]
        if missing:
            shown = ", ".join(mask_path(e) if masked_display else e for e in missing[:3])
            checks.append(_check(
                "warn",
                f"PATH에 존재하지 않는 폴더 {len(missing)}개: {shown}"
                + (" 외" if len(missing) > 3 else ""),
                "셸 설정(.bashrc/.zshrc 등)에서 오래된 PATH 항목을 정리하세요.",
            ))
        else:
            checks.append(_check("ok", f"PATH 항목 {len(path_entries)}개 모두 존재"))
        seen = set()
        dups = []
        for e in path_entries:
            key = os.path.normcase(os.path.normpath(e))
            if key in seen and e not in dups:
                dups.append(e)
            seen.add(key)
        if dups:
            checks.append(_check("warn", f"PATH에 중복 항목 {len(dups)}개"))

    git_info = detect_git(root)
    if git_info.get("is_repo"):
        checks.append(_check("ok", f"git 저장소: 브랜치 {git_info.get('branch') or '(detached)'}"))
    else:
        checks.append(_check("ok", "git 저장소 아님"))

    if os.access(root, os.W_OK) and os.access(root, os.X_OK):
        checks.append(_check("ok", "프로젝트 폴더에 쓰기 가능 (앵커 갱신 가능)"))
    else:
        checks.append(_check(
            "error",
            "프로젝트 폴더에 쓸 수 없습니다 — 앵커 갱신 불가",
            "폴더 권한을 확인하세요.",
        ))

    return checks


# ---------------------------------------------------------------------------
# prompt
# ---------------------------------------------------------------------------

def build_prompt_block(anchor: Dict[str, Any], lang: str = "ko", max_chars: int = 1400) -> str:
    ko = (lang or "ko").lower() != "en"
    max_chars = max(1, int(max_chars))

    project = anchor.get("project", {}) if isinstance(anchor.get("project"), dict) else {}
    root_disp = project.get("root", ".")
    commands = anchor.get("commands", {}) if isinstance(anchor.get("commands"), dict) else {}
    package_managers = anchor.get("package_managers", []) or []
    venvs = anchor.get("venvs", []) or []
    entry_points = anchor.get("entry_points", []) or []
    key_folders = anchor.get("key_folders", []) or []

    if ko:
        header = "[PATH ANCHOR] 새 세션 경로 고정 블록 — 전체 재탐색 금지"
        root_line = f"루트: {root_disp}"
        run_label, test_label = "실행", "테스트"
        folders_label, entries_label = "주요 폴더", "진입점"
        rules = (
            "규칙: 경로는 WORKSPACE_MAP.md를 따르라. 파일·폴더가 없거나 다르면 전체 탐색 전에 "
            "verify를 먼저 실행하라."
        )
        verify_line = "점검: python3 path_anchor.py verify · 갱신: python3 path_anchor.py scan"
    else:
        header = "[PATH ANCHOR] first-message path block — do not re-scan the whole tree"
        root_line = f"Root: {root_disp}"
        run_label, test_label = "Run", "Test"
        folders_label, entries_label = "Key folders", "Entry"
        rules = (
            "Rules: follow WORKSPACE_MAP.md. If a path is missing or differs, run verify before "
            "exploring the tree."
        )
        verify_line = "Check: python3 path_anchor.py verify · Refresh: python3 path_anchor.py scan"

    header_lines = [header, root_line]

    mid_lines: List[str] = []
    if commands.get("run"):
        mid_lines.append(f"{run_label}: {commands['run']}")
    if commands.get("test"):
        mid_lines.append(f"{test_label}: {commands['test']}")

    meta_parts = []
    if package_managers:
        meta_parts.append("Pkg: " + ", ".join(pm.get("name", "") for pm in package_managers[:3]))
    if venvs:
        v = venvs[0]
        py = v.get("python", "")
        meta_parts.append(("가상환경: " if ko else "Venv: ") + py)
    if meta_parts:
        mid_lines.append(" · ".join(meta_parts))

    sorted_folders = sorted(
        [f for f in key_folders if isinstance(f, dict) and f.get("path")],
        key=lambda f: (-(f.get("code_files", 0) or 0), -(f.get("files", 0) or 0), f.get("path", "")),
    )
    folders_items = [
        f"{f.get('path')}/ ({f.get('role', 'folder')}, {f.get('files', 0)})"
        for f in sorted_folders[:6]
    ]

    entries_items: List[str] = []
    for e in entry_points:
        if not isinstance(e, dict):
            continue
        if e.get("kind") == "node-script" and e.get("name"):
            entries_items.append(f"{e.get('path')}:{e.get('name')}")
        elif e.get("path"):
            entries_items.append(str(e.get("path")))
    entries_items = entries_items[:6]

    tail_lines = [rules, verify_line]

    def render() -> str:
        lines = list(header_lines)
        lines.extend(mid_lines)
        if folders_items:
            lines.append(f"{folders_label}: " + ", ".join(folders_items))
        if entries_items:
            lines.append(f"{entries_label}: " + ", ".join(entries_items))
        lines.extend(tail_lines)
        return "\n".join(lines)

    text = render()
    while len(text) > max_chars and folders_items:
        folders_items.pop()
        text = render()
    while len(text) > max_chars and entries_items:
        entries_items.pop()
        text = render()
    while len(text) > max_chars and mid_lines:
        mid_lines.pop()
        text = render()
    while len(text) > max_chars and len(tail_lines) > 1:
        tail_lines.pop()
        text = render()
    if len(text) > max_chars:
        if max_chars == 1:
            return "…"
        text = text[: max_chars - 1].rstrip() + "…"
    return text


# ---------------------------------------------------------------------------
# diff
# ---------------------------------------------------------------------------

def compute_diff(
    root: Path,
    anchor: Dict[str, Any],
    *,
    collect_versions: bool = True,
) -> Dict[str, Any]:
    masked = bool(anchor.get("masked", True))
    counts = anchor.get("counts", {}) if isinstance(anchor.get("counts"), dict) else {}
    max_depth = counts.get("max_depth", DEFAULT_MAX_DEPTH)
    try:
        max_depth = int(max_depth)
    except (TypeError, ValueError):
        max_depth = DEFAULT_MAX_DEPTH

    fresh = build_anchor(
        root,
        max_depth=max_depth,
        mask_home=masked,
        collect_versions=collect_versions,
    )

    added: Dict[str, List[str]] = {
        "folders": [], "entry_points": [], "manifests": [],
        "venvs": [], "package_managers": [], "tools": [],
    }
    removed: Dict[str, List[str]] = {
        "folders": [], "entry_points": [], "manifests": [],
        "venvs": [], "package_managers": [], "tools": [],
    }
    changed: List[str] = []

    # folders
    a_fold = {f.get("path") for f in (anchor.get("key_folders", []) or []) if isinstance(f, dict) and f.get("path")}
    f_fold = {f.get("path") for f in (fresh.get("key_folders", []) or []) if isinstance(f, dict) and f.get("path")}
    added["folders"] = sorted(f_fold - a_fold)
    removed["folders"] = sorted(a_fold - f_fold)

    # entry points
    def _entry_key(e: Dict[str, Any]) -> str:
        path = e.get("path", "")
        if e.get("kind") == "node-script" and e.get("name"):
            return f"{path}:{e.get('name')}"
        return str(path)

    a_entries = {_entry_key(e) for e in (anchor.get("entry_points", []) or []) if isinstance(e, dict)}
    f_entries = {_entry_key(e) for e in (fresh.get("entry_points", []) or []) if isinstance(e, dict)}
    added["entry_points"] = sorted(f_entries - a_entries)
    removed["entry_points"] = sorted(a_entries - f_entries)

    # manifests
    a_man = set(anchor.get("manifests", []) or [])
    f_man = set(fresh.get("manifests", []) or [])
    added["manifests"] = sorted(f_man - a_man)
    removed["manifests"] = sorted(a_man - f_man)

    # venvs
    a_venv = {v.get("path"): v for v in (anchor.get("venvs", []) or []) if isinstance(v, dict) and v.get("path")}
    f_venv = {v.get("path"): v for v in (fresh.get("venvs", []) or []) if isinstance(v, dict) and v.get("path")}
    added["venvs"] = sorted(set(f_venv) - set(a_venv))
    removed["venvs"] = sorted(set(a_venv) - set(f_venv))
    for name in sorted(set(a_venv) & set(f_venv)):
        av, fv = a_venv[name], f_venv[name]
        if av.get("python") != fv.get("python"):
            changed.append(f"가상환경 파이썬 경로: {name}: {av.get('python')} -> {fv.get('python')}")
        if bool(av.get("python_exists")) != bool(fv.get("python_exists")):
            changed.append(
                f"가상환경 파이썬 존재: {name}: {av.get('python_exists')} -> {fv.get('python_exists')}"
            )

    # package managers
    a_pm = {pm.get("name"): pm for pm in (anchor.get("package_managers", []) or []) if isinstance(pm, dict)}
    f_pm = {pm.get("name"): pm for pm in (fresh.get("package_managers", []) or []) if isinstance(pm, dict)}
    added["package_managers"] = sorted(set(f_pm) - set(a_pm))
    removed["package_managers"] = sorted(set(a_pm) - set(f_pm))
    for name in sorted(set(a_pm) & set(f_pm)):
        if sorted(a_pm[name].get("evidence", [])) != sorted(f_pm[name].get("evidence", [])):
            changed.append(
                f"패키지 매니저 근거: {name}: {a_pm[name].get('evidence')} -> {f_pm[name].get('evidence')}"
            )

    # tools
    a_tools = anchor.get("tools", {}) if isinstance(anchor.get("tools"), dict) else {}
    f_tools = fresh.get("tools", {}) if isinstance(fresh.get("tools"), dict) else {}
    added["tools"] = sorted(set(f_tools) - set(a_tools))
    removed["tools"] = sorted(set(a_tools) - set(f_tools))
    for name in sorted(set(a_tools) & set(f_tools)):
        at = a_tools[name] if isinstance(a_tools[name], dict) else {}
        ft = f_tools[name] if isinstance(f_tools[name], dict) else {}
        if at.get("path") != ft.get("path"):
            changed.append(f"도구 경로: {name}: {at.get('path')} -> {ft.get('path')}")
        if at.get("version") != ft.get("version"):
            changed.append(f"도구 버전: {name}: {at.get('version')} -> {ft.get('version')}")

    # git
    a_git = anchor.get("git", {}) if isinstance(anchor.get("git"), dict) else {}
    f_git = fresh.get("git", {}) if isinstance(fresh.get("git"), dict) else {}
    if bool(a_git.get("is_repo")) != bool(f_git.get("is_repo")):
        changed.append(f"git 저장소 여부: {a_git.get('is_repo')} -> {f_git.get('is_repo')}")
    elif a_git.get("branch") != f_git.get("branch"):
        changed.append(f"git 브랜치: {a_git.get('branch')} -> {f_git.get('branch')}")

    # project name
    a_proj = anchor.get("project", {}) if isinstance(anchor.get("project"), dict) else {}
    f_proj = fresh.get("project", {}) if isinstance(fresh.get("project"), dict) else {}
    if a_proj.get("root") != f_proj.get("root"):
        changed.append(f"프로젝트 루트: {a_proj.get('root')} -> {f_proj.get('root')}")

    a_count = counts.get("files", 0)
    f_count = (fresh.get("counts", {}) or {}).get("files", 0)

    drift = any(added.values()) or any(removed.values()) or bool(changed)
    return {
        "root": f_proj.get("root", ""),
        "drift": drift,
        "added": added,
        "removed": removed,
        "changed": changed,
        "file_count": {
            "before": a_count,
            "after": f_count,
            "delta": (f_count - a_count) if isinstance(a_count, int) and isinstance(f_count, int) else None,
        },
    }


# ---------------------------------------------------------------------------
# cost-note
# ---------------------------------------------------------------------------

def _break_even(scan_tokens: float, recon_tokens: float, prompt_tokens: float) -> Optional[float]:
    saving = recon_tokens - prompt_tokens
    if saving <= 0:
        return None
    return scan_tokens / saving


def compute_cost_note(
    sessions: int,
    recon_tokens: float,
    prompt_tokens: float,
    scan_tokens: float,
    price_per_mtok: float,
) -> Dict[str, Any]:
    per_session_saving = recon_tokens - prompt_tokens
    break_even = _break_even(scan_tokens, recon_tokens, prompt_tokens)
    break_even_sessions = None if break_even is None else math.ceil(break_even)

    horizon_set = {1, 5, 10, 20, 50, 100, int(sessions)}
    horizons = []
    for h in sorted(horizon_set):
        without = h * recon_tokens
        with_anchor = scan_tokens + h * prompt_tokens
        saved = without - with_anchor
        horizons.append({
            "sessions": h,
            "without_tokens": without,
            "with_tokens": with_anchor,
            "saved_tokens": saved,
            "saved_usd": saved / 1_000_000.0 * price_per_mtok,
        })

    scenarios = []
    for name, recon in COST_SCENARIOS:
        be = _break_even(scan_tokens, recon, prompt_tokens)
        saved = sessions * recon - (scan_tokens + sessions * prompt_tokens)
        scenarios.append({
            "name": name,
            "recon_tokens": recon,
            "break_even_sessions": None if be is None else math.ceil(be),
            "saved_tokens_at_sessions": saved,
            "saved_usd_at_sessions": saved / 1_000_000.0 * price_per_mtok,
            "net_negative": saved < 0,
        })

    return {
        "assumptions": {
            "sessions": sessions,
            "recon_tokens": recon_tokens,
            "prompt_tokens": prompt_tokens,
            "scan_tokens": scan_tokens,
            "price_per_mtok": price_per_mtok,
        },
        "per_session_saving_tokens": per_session_saving,
        "break_even_sessions_exact": break_even,
        "break_even_sessions": break_even_sessions,
        "horizons": horizons,
        "scenarios": scenarios,
    }


def render_cost_note(data: Dict[str, Any], lang: str = "ko") -> str:
    ko = (lang or "ko").lower() != "en"
    a = data["assumptions"]
    lines: List[str] = []

    def fnum(x: float) -> str:
        return f"{x:,.0f}"

    def usd(x: float) -> str:
        return f"${x:,.4f}"

    if ko:
        lines.append("== path-anchor-ai cost-note: 앵커 미사용 vs 사용 (토큰 트레이드오프 예시) ==")
        lines.append("")
        lines.append("가정 (ASSUMPTIONS — 측정값이 아니며 옵션으로 바꿀 수 있음):")
        lines.append(f"  - 세션 수: {fnum(a['sessions'])}회")
        lines.append(f"  - 앵커 없이 세션당 재탐색 토큰: {fnum(a['recon_tokens'])}")
        lines.append(f"  - 앵커 프롬프트 블록 토큰/세션: {fnum(a['prompt_tokens'])}")
        lines.append(f"  - 1회 스캔(맵 읽기) 토큰: {fnum(a['scan_tokens'])}")
        lines.append(f"  - 입력 토큰 단가: ${a['price_per_mtok']:g} / 100만 토큰 (USD)")
        lines.append("")
        be = data["break_even_sessions"]
        if be is None:
            lines.append(
                "손익분기: 없음 — 가정상 세션당 앵커 비용이 재탐색 비용보다 크거나 같아 절감이 없습니다."
            )
        else:
            exact = data["break_even_sessions_exact"]
            lines.append(f"손익분기: 약 {exact:.1f}세션 (정수 기준 {be}세션째부터 누적 절감)")
            if a["sessions"] < be:
                lines.append(
                    f"  주의: 현재 세션 수({a['sessions']}회)에서는 아직 1회 스캔 비용을 회수하지 못합니다(순손해)."
                )
        lines.append("")
        lines.append("세션 수별 비교:")
        lines.append("| 세션 | 앵커 없음(토큰) | 앵커 사용(토큰) | 절감(토큰) | 절감(USD) |")
        lines.append("|---:|---:|---:|---:|---:|")
        for h in data["horizons"]:
            lines.append(
                f"| {h['sessions']} | {fnum(h['without_tokens'])} | {fnum(h['with_tokens'])} | "
                f"{fnum(h['saved_tokens'])} | {usd(h['saved_usd'])} |"
            )
        lines.append("")
        lines.append(f"민감도 (세션 {a['sessions']}회 기준, 재탐색 비용 가정만 변경):")
        lines.append("| 시나리오 | 재탐색 토큰/세션 | 손익분기 세션 | 절감(토큰) | 절감(USD) |")
        lines.append("|---|---:|---:|---:|---:|")
        labels = {"small": "작은 프로젝트", "medium": "중간", "large": "큰 프로젝트"}
        for s in data["scenarios"]:
            b = "없음" if s["break_even_sessions"] is None else str(s["break_even_sessions"])
            lines.append(
                f"| {labels.get(s['name'], s['name'])} | {fnum(s['recon_tokens'])} | {b} | "
                f"{fnum(s['saved_tokens_at_sessions'])} | {usd(s['saved_usd_at_sessions'])} |"
            )
        lines.append("")
        lines.append("정직한 한계:")
        lines.append("  - 위 수치는 모두 가정이며 측정값이 아닙니다. 실제 절감은 프로젝트 크기, AI 도구의 캐시·자동 인덱싱, 모델 가격에 따라 크게 달라집니다.")
        lines.append("  - 스캔 비용은 1회성입니다. AI가 이미 작업 폴더를 자동으로 인덱싱/캐시한다면 재탐색 비용은 더 작아져 절감이 줄거나 없을 수 있습니다.")
        lines.append("  - 작은 프로젝트에서는 앵커 프롬프트 비용이 재탐색 비용보다 커질 수 있습니다(위 민감도 표의 '작은 프로젝트' 행).")
        lines.append("  - 입력 토큰 기준 예시 단가이며 캐시 할인·출력 토큰·구독제 요금은 반영하지 않았습니다.")
    else:
        lines.append("== path-anchor-ai cost-note: without anchor vs with anchor (illustrative token trade-off) ==")
        lines.append("")
        lines.append("ASSUMPTIONS (not measurements — change them with options):")
        lines.append(f"  - sessions: {fnum(a['sessions'])}")
        lines.append(f"  - re-exploration tokens per session without anchor: {fnum(a['recon_tokens'])}")
        lines.append(f"  - anchor prompt-block tokens per session: {fnum(a['prompt_tokens'])}")
        lines.append(f"  - one-time scan (reading the map) tokens: {fnum(a['scan_tokens'])}")
        lines.append(f"  - input token price: ${a['price_per_mtok']:g} / 1M tokens (USD)")
        lines.append("")
        be = data["break_even_sessions"]
        if be is None:
            lines.append(
                "Break-even: none — under these assumptions the per-session anchor cost is >= the re-exploration cost."
            )
        else:
            exact = data["break_even_sessions_exact"]
            unit = "session" if be == 1 else "sessions"
            lines.append(f"Break-even: ~{exact:.1f} sessions ({be} {unit} to start saving cumulatively)")
            if a["sessions"] < be:
                lines.append(
                    f"  Note: at {a['sessions']} sessions the one-time scan cost is not recovered yet (net loss)."
                )
        lines.append("")
        lines.append("Comparison by number of sessions:")
        lines.append("| Sessions | Without anchor (tokens) | With anchor (tokens) | Saved (tokens) | Saved (USD) |")
        lines.append("|---:|---:|---:|---:|---:|")
        for h in data["horizons"]:
            lines.append(
                f"| {h['sessions']} | {fnum(h['without_tokens'])} | {fnum(h['with_tokens'])} | "
                f"{fnum(h['saved_tokens'])} | {usd(h['saved_usd'])} |"
            )
        lines.append("")
        lines.append(f"Sensitivity (at {a['sessions']} sessions, varying only the re-exploration assumption):")
        lines.append("| Scenario | Re-exploration tokens/session | Break-even sessions | Saved (tokens) | Saved (USD) |")
        lines.append("|---|---:|---:|---:|---:|")
        for s in data["scenarios"]:
            b = "none" if s["break_even_sessions"] is None else str(s["break_even_sessions"])
            lines.append(
                f"| {s['name']} | {fnum(s['recon_tokens'])} | {b} | "
                f"{fnum(s['saved_tokens_at_sessions'])} | {usd(s['saved_usd_at_sessions'])} |"
            )
        lines.append("")
        lines.append("Honest limits:")
        lines.append("  - Every number above is an assumption, not a measurement. Real savings depend on project size, your AI tool's caching/indexing and model pricing.")
        lines.append("  - The scan cost is one-time. If your AI tool already indexes or caches the workspace, the re-exploration cost is smaller and savings shrink or vanish.")
        lines.append("  - On small projects the anchor prompt block can cost more than re-exploration (see the 'small' sensitivity row).")
        lines.append("  - USD figures use an illustrative input-token price; cache discounts, output tokens and flat-rate plans are not included.")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI handlers
# ---------------------------------------------------------------------------

def resolve_root(arg: str) -> Optional[Path]:
    p = Path(arg).expanduser()
    try:
        resolved = p.resolve()
    except OSError as exc:
        print(f"[FAIL] 경로를 확인할 수 없습니다: {arg} ({exc})", file=sys.stderr)
        return None
    if not resolved.exists():
        print(f"[FAIL] 폴더를 찾을 수 없습니다: {arg}", file=sys.stderr)
        return None
    if not resolved.is_dir():
        print(f"[FAIL] 폴더가 아닙니다: {arg}", file=sys.stderr)
        return None
    return resolved


def _print_scan_summary(root: Path, anchor: Dict[str, Any], written: bool) -> None:
    project = anchor.get("project", {})
    counts = anchor.get("counts", {})
    languages = anchor.get("languages", [])
    entries = anchor.get("entry_points", [])
    pms = anchor.get("package_managers", [])
    venvs = anchor.get("venvs", [])
    masked = anchor.get("masked", True)

    title = "앵커 생성 완료" if written else "스캔 결과 (dry-run — 파일 쓰지 않음)"
    print(f"[OK] {title}: {project.get('root', root)}")
    if written:
        print(f"  파일: {ANCHOR_FILE} (기계 판독용) · {MAP_FILE} (AI·사람용 지도)")
    print(
        f"  프로젝트: {project.get('name', '')} · OS: {anchor.get('platform', {}).get('os', '?')} · "
        f"Python {anchor.get('platform', {}).get('python', '?')}"
    )
    print(
        f"  폴더 {counts.get('directories', 0)}개 · 파일 {counts.get('files', 0)}개"
        + (" (파일 상한으로 잘림)" if counts.get("truncated") else "")
        + f" · 민감 파일 {counts.get('skipped_sensitive', 0)}개 건너뜀"
    )
    if languages:
        print("  언어: " + ", ".join(f"{l['language']}({l['files']})" for l in languages[:5]))
    else:
        print("  언어: (코드 파일 감지 없음)")
    if entries:
        shown = []
        for e in entries[:4]:
            if e.get("kind") == "node-script":
                shown.append(f"{e.get('path')}:{e.get('name')}")
            else:
                shown.append(str(e.get("path")))
        print("  진입점: " + ", ".join(shown) + (f" 외 {len(entries) - 4}개" if len(entries) > 4 else ""))
    if pms:
        print("  패키지 매니저: " + ", ".join(pm.get("name", "") for pm in pms))
    if venvs:
        print("  가상환경: " + ", ".join(f"{v.get('path')} -> {v.get('python')}" for v in venvs))
    if masked:
        print("  마스킹: ON — 홈 경로를 `~`로 가려 커밋해도 안전")
    else:
        print("  마스킹: OFF (--no-mask-home) — 절대 경로가 포함됩니다. 공유·커밋 주의!")
    print("다음 단계:")
    print("  1) python3 path_anchor.py verify")
    print("  2) python3 path_anchor.py prompt        # 새 AI 세션 첫 줄에 붙여넣기")


def _cmd_scan_like(args: argparse.Namespace, is_init: bool) -> int:
    if not (1 <= args.max_depth <= 20):
        print("[FAIL] --max-depth 는 1~20 사이여야 합니다.", file=sys.stderr)
        return 2
    root = resolve_root(args.root)
    if root is None:
        return 1

    if is_init:
        existing = [n for n in (ANCHOR_FILE, MAP_FILE) if (root / n).exists()]
        if existing and not args.force:
            print(
                f"[FAIL] 이미 앵커 파일이 있습니다: {', '.join(existing)} — "
                "갱신하려면 `python3 path_anchor.py scan` 또는 `init --force` 를 사용하세요.",
                file=sys.stderr,
            )
            return 1

    anchor = build_anchor(
        root,
        max_depth=args.max_depth,
        mask_home=args.mask_home,
        collect_versions=not args.no_versions,
    )

    dry_run = bool(getattr(args, "dry_run", False))
    if dry_run:
        if args.json:
            print(json.dumps(anchor, ensure_ascii=False, indent=2))
        else:
            _print_scan_summary(root, anchor, written=False)
        return 0

    write_anchor_files(root, anchor)
    if args.json:
        print(json.dumps(anchor, ensure_ascii=False, indent=2))
    else:
        _print_scan_summary(root, anchor, written=True)
    return 0


def _print_checks(checks: List[Dict[str, str]]) -> Dict[str, int]:
    counts = {"ok": 0, "warn": 0, "error": 0}
    tags = {"ok": "[OK]  ", "warn": "[WARN]", "error": "[FAIL]"}
    for c in checks:
        counts[c["level"]] = counts.get(c["level"], 0) + 1
        print(f"{tags.get(c['level'], '[INFO]')} {c['message']}")
        if c.get("hint") and c["level"] != "ok":
            print(f"       -> {c['hint']}")
    return counts


def cmd_verify(args: argparse.Namespace) -> int:
    root = resolve_root(args.root)
    if root is None:
        return 1
    anchor, err = load_anchor(root)
    if err:
        print(f"[FAIL] {err}", file=sys.stderr)
        return 1
    checks = verify_anchor(root, anchor)
    counts = {"ok": 0, "warn": 0, "error": 0}
    for c in checks:
        counts[c["level"]] = counts.get(c["level"], 0) + 1
    ok = counts["error"] == 0 and not (args.strict and counts["warn"] > 0)
    if args.json:
        print(json.dumps({
            "root": mask_path(str(root)) if anchor.get("masked", True) else str(root),
            "ok": ok,
            "strict": bool(args.strict),
            "summary": counts,
            "checks": checks,
        }, ensure_ascii=False, indent=2))
    else:
        print(f"== path-anchor-ai verify — {anchor.get('project', {}).get('root', root)} ==")
        _print_checks(checks)
        print("")
        print(
            f"검증 결과: OK {counts['ok']} · WARN {counts['warn']} · FAIL {counts['error']}"
            + (" (strict: 경고도 실패 처리)" if args.strict else "")
        )
        if ok:
            print("상태 양호 — 새 세션에 `python3 path_anchor.py prompt` 블록을 붙여넣으세요.")
        else:
            print("문제가 있습니다. 위 FAIL/WARN 항목의 안내를 따르고, 경로가 바뀌었으면 `python3 path_anchor.py scan`.")
    return 0 if ok else 1


def cmd_doctor(args: argparse.Namespace) -> int:
    root = resolve_root(args.root)
    if root is None:
        return 1
    anchor, err = load_anchor(root)
    checks = run_doctor(root, anchor, err)
    counts = {"ok": 0, "warn": 0, "error": 0}
    for c in checks:
        counts[c["level"]] = counts.get(c["level"], 0) + 1
    ok = counts["error"] == 0
    if args.json:
        print(json.dumps({
            "root": mask_path(str(root)) if (anchor or {}).get("masked", True) else str(root),
            "ok": ok,
            "summary": counts,
            "checks": checks,
        }, ensure_ascii=False, indent=2))
    else:
        print(f"== path-anchor-ai doctor — {root.name or str(root)} ==")
        _print_checks(checks)
        print("")
        print(f"요약: OK {counts['ok']} · WARN {counts['warn']} · FAIL {counts['error']}")
        if ok and counts["warn"] == 0:
            print("상태 양호 — 새 세션에 `python3 path_anchor.py prompt` 블록을 붙여넣으세요.")
        elif ok:
            print("경고 항목을 확인하세요. 경로·런타임이 바뀌었으면 `python3 path_anchor.py scan` 으로 갱신하세요.")
        else:
            print("FAIL 항목을 먼저 해결한 뒤 필요하면 `python3 path_anchor.py scan` 으로 앵커를 갱신하세요.")
    return 0 if ok else 1


def cmd_prompt(args: argparse.Namespace) -> int:
    root = resolve_root(args.root)
    if root is None:
        return 1
    if args.max_chars < 20:
        print("[FAIL] --max-chars 는 20 이상이어야 합니다.", file=sys.stderr)
        return 2
    anchor, err = load_anchor(root)
    if err:
        print(f"[FAIL] {err}", file=sys.stderr)
        return 1
    text = build_prompt_block(anchor, lang=args.lang, max_chars=args.max_chars)
    print(text)
    if args.stats:
        approx_tokens = max(1, len(text) // 4)
        print(
            f"[stats] chars={len(text)} lines={len(text.splitlines())} "
            f"approx_tokens~{approx_tokens} (rough chars/4 heuristic only)",
            file=sys.stderr,
        )
    return 0


def cmd_diff(args: argparse.Namespace) -> int:
    root = resolve_root(args.root)
    if root is None:
        return 1
    anchor, err = load_anchor(root)
    if err:
        print(f"[FAIL] {err}", file=sys.stderr)
        return 1
    if anchor.get("schema") != SCHEMA:
        print(
            f"[FAIL] 지원하지 않는 앵커 스키마: {anchor.get('schema')!r} — `python3 path_anchor.py scan` 으로 재생성하세요.",
            file=sys.stderr,
        )
        return 1
    result = compute_diff(root, anchor)
    exit_code = 1 if (args.fail_on_drift and result["drift"]) else 0
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return exit_code

    print(f"== path-anchor-ai diff (앵커 vs 현재 상태) — {result.get('root', root)} ==")
    labels = [
        ("folders", "폴더"),
        ("entry_points", "진입점"),
        ("manifests", "매니페스트"),
        ("venvs", "가상환경"),
        ("package_managers", "패키지 매니저"),
        ("tools", "도구"),
    ]
    for key, label in labels:
        if result["added"][key]:
            print(f"+ 추가된 {label} ({len(result['added'][key])}): {', '.join(result['added'][key])}")
        if result["removed"][key]:
            print(f"- 사라진 {label} ({len(result['removed'][key])}): {', '.join(result['removed'][key])}")
    for ch in result["changed"]:
        print(f"~ 변경: {ch}")
    fc = result["file_count"]
    if fc["delta"] is not None:
        delta = fc["delta"]
        sign = "+" if delta > 0 else ""
        print(f"정보: 파일 수 {fc['before']} -> {fc['after']} ({sign}{delta})")
    print("")
    if result["drift"]:
        print("구조 변경 있음 (폴더·진입점·매니페스트·가상환경·패키지 매니저·도구·git 기준).")
        print("갱신하려면: python3 path_anchor.py scan")
    else:
        print("구조 변경 없음 (폴더·진입점·매니페스트·가상환경·패키지 매니저·도구·git 기준).")
    return exit_code


def cmd_cost_note(args: argparse.Namespace) -> int:
    if args.sessions < 1:
        print("[FAIL] --sessions 는 1 이상이어야 합니다.", file=sys.stderr)
        return 2
    for name in ("recon_tokens", "prompt_tokens", "scan_tokens", "price_per_mtok"):
        if getattr(args, name) < 0:
            print(f"[FAIL] --{name.replace('_', '-')} 는 0 이상이어야 합니다.", file=sys.stderr)
            return 2
    data = compute_cost_note(
        sessions=args.sessions,
        recon_tokens=args.recon_tokens,
        prompt_tokens=args.prompt_tokens,
        scan_tokens=args.scan_tokens,
        price_per_mtok=args.price_per_mtok,
    )
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(render_cost_note(data, lang=args.lang))
    return 0


# ---------------------------------------------------------------------------
# argparse
# ---------------------------------------------------------------------------

def _positive_int(value: str) -> int:
    try:
        iv = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("정수가 아닙니다")
    return iv


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="path_anchor.py",
        description=(
            "path-anchor-ai — AI 작업 폴더·설치 경로를 1회 스캔해 고정하는 초경량 앵커. "
            "매 세션마다 AI가 경로를 다시 찾느라 크레딧을 태우는 문제를 줄입니다."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "예)\n"
            "  python3 path_anchor.py init                 # 1회 스캔 -> .path-anchor.json + WORKSPACE_MAP.md\n"
            "  python3 path_anchor.py verify               # 경로 이동/삭제/가상환경 누락 즉시 검사\n"
            "  python3 path_anchor.py prompt               # 새 AI 세션 첫 줄에 붙여넣을 블록\n"
            "  python3 path_anchor.py diff                 # 앵커와 현재 파일시스템 차이\n"
            "  python3 path_anchor.py cost-note            # 토큰 트레이드오프 예시 계산 (가정 명시)\n"
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"{TOOL_NAME} {VERSION}",
    )
    sub = parser.add_subparsers(dest="command", required=True, metavar="<command>")

    def add_scan_common(p: argparse.ArgumentParser) -> None:
        p.add_argument("root", nargs="?", default=".", help="프로젝트 루트 (기본: 현재 폴더)")
        p.add_argument(
            "--mask-home",
            action=argparse.BooleanOptionalAction,
            default=True,
            help="홈 디렉터리를 ~로 가림 (기본: 켜짐. --no-mask-home 으로 끄기)",
        )
        p.add_argument("--max-depth", type=_positive_int, default=DEFAULT_MAX_DEPTH, help="탐색 최대 깊이 (기본: 6)")
        p.add_argument("--no-versions", action="store_true", help="도구 버전 조회 생략 (더 빠름)")
        p.add_argument("--json", action="store_true", help="앵커 JSON을 그대로 출력")

    p_init = sub.add_parser("init", help="1회 스캔으로 앵커 파일 2개 생성")
    add_scan_common(p_init)
    p_init.add_argument("--force", action="store_true", help="기존 앵커 파일을 덮어쓰기")
    p_init.set_defaults(func=lambda a: _cmd_scan_like(a, is_init=True))

    p_scan = sub.add_parser("scan", help="다시 스캔해 앵커 파일 갱신")
    add_scan_common(p_scan)
    p_scan.add_argument("--dry-run", action="store_true", help="파일을 쓰지 않고 결과만 보기")
    p_scan.set_defaults(func=lambda a: _cmd_scan_like(a, is_init=False))

    p_verify = sub.add_parser("verify", help="기록된 경로·가상환경 존재 여부 즉시 검사")
    p_verify.add_argument("root", nargs="?", default=".")
    p_verify.add_argument("--strict", action="store_true", help="경고(WARN)도 실패로 처리")
    p_verify.add_argument("--json", action="store_true")
    p_verify.set_defaults(func=cmd_verify)

    p_doctor = sub.add_parser("doctor", help="환경 종합 진단 (검증 + PATH + 가상환경 + 도구 버전)")
    p_doctor.add_argument("root", nargs="?", default=".")
    p_doctor.add_argument("--json", action="store_true")
    p_doctor.set_defaults(func=cmd_doctor)

    p_prompt = sub.add_parser("prompt", help="새 AI 세션 첫 줄에 붙여넣을 초압축 컨텍스트 블록 출력")
    p_prompt.add_argument("root", nargs="?", default=".")
    p_prompt.add_argument("--lang", choices=["ko", "en"], default="ko", help="블록 언어 (기본: ko)")
    p_prompt.add_argument("--max-chars", type=_positive_int, default=1400, help="최대 글자 수 (기본: 1400)")
    p_prompt.add_argument("--stats", action="store_true", help="글자 수·대략 토큰 수를 stderr로 출력")
    p_prompt.set_defaults(func=cmd_prompt)

    p_diff = sub.add_parser("diff", help="앵커와 현재 파일시스템 상태 비교")
    p_diff.add_argument("root", nargs="?", default=".")
    p_diff.add_argument("--json", action="store_true")
    p_diff.add_argument("--fail-on-drift", action="store_true", help="구조 변경이 있으면 종료 코드 1")
    p_diff.set_defaults(func=cmd_diff)

    p_cost = sub.add_parser("cost-note", help="앵커 미사용 vs 사용 토큰 트레이드오프 예시 계산")
    p_cost.add_argument("--sessions", type=_positive_int, default=DEFAULT_COST_ASSUMPTIONS["sessions"])
    p_cost.add_argument("--recon-tokens", type=float, default=DEFAULT_COST_ASSUMPTIONS["recon_tokens"])
    p_cost.add_argument("--prompt-tokens", type=float, default=DEFAULT_COST_ASSUMPTIONS["prompt_tokens"])
    p_cost.add_argument("--scan-tokens", type=float, default=DEFAULT_COST_ASSUMPTIONS["scan_tokens"])
    p_cost.add_argument("--price-per-mtok", type=float, default=DEFAULT_COST_ASSUMPTIONS["price_per_mtok"])
    p_cost.add_argument("--lang", choices=["ko", "en"], default="ko")
    p_cost.add_argument("--json", action="store_true")
    p_cost.set_defaults(func=cmd_cost_note)

    return parser


def _safe_stdio() -> None:
    """Make stdout/stderr UTF-8 friendly on Windows consoles where possible."""
    for stream in (sys.stdout, sys.stderr):
        try:
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # pragma: no cover
            pass


def main(argv: Optional[List[str]] = None) -> int:
    _safe_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (FileNotFoundError, NotADirectoryError) as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1
    except PermissionError as exc:
        print(f"[FAIL] 권한 오류: {exc}", file=sys.stderr)
        return 1
    except BrokenPipeError:  # e.g. `path_anchor.py prompt | head`
        return 0


if __name__ == "__main__":
    sys.exit(main())
