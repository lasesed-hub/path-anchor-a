#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Automatic tests for path-anchor-ai (path_anchor.py).

Run:
    python3 -m unittest discover -s tests -v
    python3 tests/test_path_anchor.py

No third-party dependencies. Tests build throw-away projects in temp dirs and
exercise both the library functions and the CLI via subprocess.
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "path_anchor.py"
sys.path.insert(0, str(REPO_ROOT))

import path_anchor as pa  # noqa: E402


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

FIXTURE_FILES = {
    "main.py": "print('hello')\n",
    "index.js": "console.log('hello');\n",
    "package.json": json.dumps(
        {
            "name": "demo-app",
            "version": "1.0.0",
            "main": "index.js",
            "scripts": {
                "start": "node index.js",
                "dev": "node index.js",
                "test": "echo test",
                "build": "echo build",
            },
        },
        indent=2,
    ) + "\n",
    "package-lock.json": "{}\n",
    "requirements.txt": "requests==2.0.0\n",
    "README.md": "# demo\n",
    "docs/guide.md": "# guide\n",
    "src/app.py": "def run():\n    return 1\n",
    "src/utils.py": "def helper():\n    return 2\n",
    "src/components/Button.jsx": "export default function Button() { return null; }\n",
    "tests/test_main.py": "import unittest\n",
    "assets/logo.txt": "logo\n",
    ".github/workflows/ci.yml": "name: ci\n",
    ".venv/bin/python": "#!/bin/sh\necho fake python\n",
    ".venv/pyvenv.cfg": "home = /usr/bin\n",
    ".git/HEAD": "ref: refs/heads/main\n",
}

SECRET_FILES = {
    ".env": "SECRET_TOKEN=supersecret123\n",
    ".env.local": "OTHER=leakme\n",
    "secrets.json": '{"api_key": "sk-test-secret"}\n',
    "private.pem": "-----BEGIN PRIVATE KEY-----\nabc\n",
    "node_modules/left-pad/index.js": "module.exports = 1;\n",
}

# Visible, non-excluded files in FIXTURE_FILES (anchor files excluded).
FIXTURE_FILE_COUNT = 13
FIXTURE_DIR_COUNT = 7  # src, src/components, tests, docs, assets, .github, .github/workflows


def run_cli(args, cwd, env_extra=None):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [sys.executable, str(SCRIPT)] + [str(a) for a in args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )


class BaseCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="path-anchor-test-")
        self.tmp = Path(self._tmp.name).resolve()
        self.proj = self.make_project(self.tmp / "projects" / "demo")

    def tearDown(self):
        self._tmp.cleanup()

    def make_project(self, path: Path, files=None) -> Path:
        files = files if files is not None else {**FIXTURE_FILES, **SECRET_FILES}
        path.mkdir(parents=True, exist_ok=True)
        for rel, content in files.items():
            p = path / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
        return path

    def anchor_path(self, proj: Path = None) -> Path:
        return (proj or self.proj) / pa.ANCHOR_FILE

    def load_anchor(self, proj: Path = None):
        return json.loads(self.anchor_path(proj).read_text(encoding="utf-8"))

    def save_anchor(self, anchor, proj: Path = None):
        self.anchor_path(proj).write_text(
            json.dumps(anchor, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    def init_project(self, proj: Path = None):
        r = run_cli(["init"], cwd=proj or self.proj)
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        return r


# ---------------------------------------------------------------------------
# 1. CLI basics
# ---------------------------------------------------------------------------

class TestCliBasics(BaseCase):
    def test_version_flag(self):
        r = run_cli(["--version"], cwd=self.proj)
        self.assertEqual(r.returncode, 0)
        self.assertIn("path-anchor-ai", r.stdout)
        self.assertIn(pa.VERSION, r.stdout)

    def test_unknown_command_fails(self):
        r = run_cli(["frobnicate"], cwd=self.proj)
        self.assertNotEqual(r.returncode, 0)

    def test_init_creates_files(self):
        r = self.init_project()
        self.assertTrue(self.anchor_path().is_file())
        self.assertTrue((self.proj / pa.MAP_FILE).is_file())
        self.assertIn(".path-anchor.json", r.stdout)
        self.assertIn("WORKSPACE_MAP.md", r.stdout)

    def test_init_refuses_to_overwrite_without_force(self):
        self.init_project()
        r = run_cli(["init"], cwd=self.proj)
        self.assertEqual(r.returncode, 1)
        self.assertIn("이미 앵커 파일", r.stderr)

    def test_init_force_overwrites(self):
        self.init_project()
        (self.proj / "new_file.py").write_text("x = 1\n", encoding="utf-8")
        r = run_cli(["init", "--force", "--no-versions"], cwd=self.proj)
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        anchor = self.load_anchor()
        self.assertEqual(anchor["counts"]["files"], FIXTURE_FILE_COUNT + 1)

    def test_scan_dry_run_writes_nothing(self):
        r = run_cli(["scan", "--dry-run"], cwd=self.proj)
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        self.assertIn("dry-run", r.stdout)
        self.assertFalse(self.anchor_path().exists())
        self.assertFalse((self.proj / pa.MAP_FILE).exists())

    def test_scan_refreshes_after_new_file(self):
        self.init_project()
        (self.proj / "lib").mkdir()
        (self.proj / "lib" / "new.py").write_text("x = 1\n", encoding="utf-8")
        r = run_cli(["scan", "--no-versions"], cwd=self.proj)
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        anchor = self.load_anchor()
        self.assertEqual(anchor["counts"]["files"], FIXTURE_FILE_COUNT + 1)
        self.assertIn("lib", [f["path"] for f in anchor["key_folders"]])

    def test_scan_json_output_is_parseable(self):
        r = run_cli(["scan", "--json", "--no-versions"], cwd=self.proj)
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        data = json.loads(r.stdout)
        self.assertEqual(data["schema"], pa.SCHEMA)
        self.assertEqual(data["tool"], pa.TOOL_NAME)

    def test_init_root_missing(self):
        r = run_cli(["init", self.tmp / "nope"], cwd=self.proj)
        self.assertEqual(r.returncode, 1)
        self.assertIn("찾을 수 없습니다", r.stderr)

    def test_init_root_is_a_file(self):
        f = self.tmp / "afile.txt"
        f.write_text("hi", encoding="utf-8")
        r = run_cli(["init", f], cwd=self.proj)
        self.assertEqual(r.returncode, 1)
        self.assertIn("폴더가 아닙니다", r.stderr)

    def test_max_depth_out_of_range_rejected(self):
        r = run_cli(["scan", "--max-depth", "0"], cwd=self.proj)
        self.assertEqual(r.returncode, 2)
        r = run_cli(["scan", "--max-depth", "21"], cwd=self.proj)
        self.assertEqual(r.returncode, 2)

    def test_max_depth_one_limits_scan(self):
        r = run_cli(["scan", "--max-depth", "1", "--no-versions", "--json"], cwd=self.proj)
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        anchor = json.loads(r.stdout)
        # Only root-level files and depth-1 folders are seen.
        self.assertEqual(anchor["counts"]["files"], 6)
        self.assertEqual(anchor["counts"]["directories"], 5)


# ---------------------------------------------------------------------------
# 2. Scan content
# ---------------------------------------------------------------------------

class TestScanContent(BaseCase):
    def setUp(self):
        super().setUp()
        self.anchor = pa.build_anchor(self.proj, collect_versions=False)

    def test_schema_and_top_level_fields(self):
        a = self.anchor
        self.assertEqual(a["schema"], pa.SCHEMA)
        self.assertEqual(a["tool"], pa.TOOL_NAME)
        self.assertEqual(a["tool_version"], pa.VERSION)
        self.assertTrue(a["masked"])
        self.assertIsNotNone(pa.parse_iso(a["generated_at"]))
        for key in (
            "project", "platform", "commands", "entry_points", "package_managers",
            "manifests", "venvs", "key_folders", "languages", "tools", "git", "counts",
        ):
            self.assertIn(key, a, msg=f"missing key {key}")

    def test_project_name_and_root(self):
        self.assertEqual(self.anchor["project"]["name"], "demo")
        self.assertEqual(self.anchor["project"]["root"], str(self.proj))

    def test_key_folders_detected(self):
        names = {f["path"] for f in self.anchor["key_folders"]}
        self.assertEqual(names, {".github", "assets", "docs", "src", "tests"})
        roles = {f["path"]: f["role"] for f in self.anchor["key_folders"]}
        self.assertEqual(roles["src"], "source")
        self.assertEqual(roles["tests"], "tests")
        self.assertEqual(roles["docs"], "documentation")
        self.assertEqual(roles[".github"], "CI workflows")

    def test_excluded_dirs_never_listed(self):
        names = {f["path"] for f in self.anchor["key_folders"]}
        all_paths = list(names)
        for f in self.anchor["key_folders"]:
            all_paths.extend(f.get("languages", []))
        for excluded in ("node_modules", ".venv", ".git"):
            self.assertNotIn(excluded, names)
        anchor_text = json.dumps(self.anchor, ensure_ascii=False)
        self.assertNotIn("node_modules", anchor_text)
        self.assertNotIn("left-pad", anchor_text)

    def test_sensitive_files_never_listed_or_opened(self):
        text = json.dumps(self.anchor, ensure_ascii=False)
        self.assertNotIn(".env", text)
        self.assertNotIn("secrets.json", text)
        self.assertNotIn("private.pem", text)
        self.assertNotIn("supersecret123", text)
        self.assertNotIn("sk-test-secret", text)
        self.assertNotIn("BEGIN PRIVATE KEY", text)
        self.assertNotIn("leakme", text)
        self.assertEqual(self.anchor["counts"]["skipped_sensitive"], 4)

    def test_sensitive_name_variants_are_skipped(self):
        # 5-A: credential words with prefixes, hyphens or multi-part stems must
        # also match, based on substring + last extension.
        extra = {
            "secrets.local.json": "{}\n",
            "secrets.prod.yaml": "x: 1\n",
            "credentials-prod.json": "{}\n",
            "client_secret.json": "{}\n",
            "auth_token.json": "{}\n",
            "github_token.txt": "ghp_x\n",
            "db_password.txt": "pw\n",
            "private_key.json": "{}\n",
            "my_secret.json": "{}\n",
            "service-account.json": "{}\n",
        }
        proj = self.make_project(self.tmp / "projects" / "sensitive-variants", {**FIXTURE_FILES, **extra})
        anchor = pa.build_anchor(proj, collect_versions=False)
        self.assertEqual(anchor["counts"]["skipped_sensitive"], 10)
        self.assertEqual(anchor["counts"]["files"], FIXTURE_FILE_COUNT)
        text = json.dumps(anchor, ensure_ascii=False)
        for name in extra:
            self.assertNotIn(name, text)
        self.assertFalse(pa.is_sensitive_file("package.json"))
        self.assertFalse(pa.is_sensitive_file("data/config.json"))

    def test_map_file_never_contains_secrets(self):
        pa.write_anchor_files(self.proj, self.anchor)
        text = (self.proj / pa.MAP_FILE).read_text(encoding="utf-8")
        self.assertNotIn("supersecret123", text)
        self.assertNotIn("sk-test-secret", text)
        self.assertNotIn("private.pem", text)
        self.assertNotIn("node_modules", text)

    def test_languages_counted(self):
        langs = {l["language"]: l["files"] for l in self.anchor["languages"]}
        self.assertEqual(langs.get("Python"), 4)
        self.assertEqual(langs.get("JavaScript"), 2)
        self.assertNotIn("Markdown", langs)
        self.assertNotIn("JSON", langs)

    def test_manifests_detected(self):
        self.assertEqual(
            self.anchor["manifests"],
            ["package-lock.json", "package.json", "requirements.txt"],
        )

    def test_package_managers_detected(self):
        pms = {pm["name"]: pm for pm in self.anchor["package_managers"]}
        self.assertIn("npm", pms)
        self.assertIn("pip", pms)
        self.assertEqual(pms["npm"]["ecosystem"], "node")
        self.assertIn("package-lock.json", pms["npm"]["evidence"])
        self.assertIn("package.json", pms["npm"]["evidence"])
        self.assertEqual(pms["pip"]["ecosystem"], "python")
        self.assertIn("requirements.txt", pms["pip"]["evidence"])

    def test_entry_points_detected(self):
        entries = {(e["kind"], e["path"], e.get("name")): e for e in self.anchor["entry_points"]}
        self.assertIn(("python", "main.py", None), entries)
        self.assertIn(("python", "src/app.py", None), entries)
        self.assertIn(("node", "index.js", None), entries)
        for script in ("dev", "start", "test", "build"):
            self.assertIn(("node-script", "package.json", script), entries)
        self.assertEqual(entries[("node-script", "package.json", "start")]["hint"], "npm start")
        self.assertEqual(entries[("node-script", "package.json", "test")]["hint"], "npm test")
        self.assertEqual(entries[("node-script", "package.json", "dev")]["hint"], "npm run dev")

    def test_commands(self):
        cmds = self.anchor["commands"]
        self.assertEqual(cmds["run"], "npm run dev")
        self.assertEqual(cmds["test"], "npm test")
        self.assertEqual(cmds["verify"], "python3 path_anchor.py verify")
        self.assertEqual(cmds["refresh"], "python3 path_anchor.py scan")

    def test_python_only_test_command(self):
        p = self.make_project(
            self.tmp / "pyproj",
            {"main.py": "print(1)\n", "tests/test_x.py": "import unittest\n"},
        )
        a = pa.build_anchor(p, collect_versions=False)
        self.assertEqual(a["commands"]["run"], "python3 main.py")
        self.assertEqual(a["commands"]["test"], "python3 -m unittest discover -s tests")

    def test_go_project_detected(self):
        p = self.make_project(
            self.tmp / "goproj",
            {"main.go": "package main\n", "go.mod": "module demo\n"},
        )
        a = pa.build_anchor(p, collect_versions=False)
        pms = {pm["name"] for pm in a["package_managers"]}
        self.assertIn("go modules", pms)
        self.assertEqual(a["commands"]["run"], "go run .")
        self.assertEqual(a["commands"]["test"], "go test ./...")
        self.assertIn("Go", {l["language"] for l in a["languages"]})

    def test_venv_detected(self):
        venvs = self.anchor["venvs"]
        self.assertEqual(len(venvs), 1)
        v = venvs[0]
        self.assertEqual(v["path"], ".venv")
        expected = ".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python"
        self.assertEqual(v["python"], expected)
        if os.name != "nt":
            self.assertTrue(v["python_exists"])
        self.assertTrue(v["pyvenv_cfg"])

    def test_git_branch_detected(self):
        self.assertTrue(self.anchor["git"]["is_repo"])
        self.assertEqual(self.anchor["git"]["branch"], "main")

    def test_no_git_repo(self):
        p = self.make_project(self.tmp / "nogit", {"main.py": "print(1)\n"})
        a = pa.build_anchor(p, collect_versions=False)
        self.assertFalse(a["git"]["is_repo"])
        self.assertIsNone(a["git"]["branch"])

    def test_tools_include_running_python(self):
        tools = self.anchor["tools"]
        self.assertIn("python", tools)
        self.assertEqual(tools["python"]["version"], platform.python_version())
        self.assertEqual(tools["python"]["source"], "interpreter")

    def test_counts(self):
        self.assertEqual(self.anchor["counts"]["files"], FIXTURE_FILE_COUNT)
        self.assertEqual(self.anchor["counts"]["directories"], FIXTURE_DIR_COUNT)
        self.assertFalse(self.anchor["counts"]["truncated"])
        self.assertEqual(self.anchor["counts"]["max_depth"], pa.DEFAULT_MAX_DEPTH)

    def test_scan_is_deterministic_apart_from_timestamp(self):
        a1 = pa.build_anchor(self.proj, collect_versions=False)
        a2 = pa.build_anchor(self.proj, collect_versions=False)
        a1.pop("generated_at")
        a2.pop("generated_at")
        self.assertEqual(a1, a2)

    def test_scan_ignores_its_own_anchor_files(self):
        pa.write_anchor_files(self.proj, self.anchor)
        again = pa.build_anchor(self.proj, collect_versions=False)
        self.assertEqual(again["counts"]["files"], FIXTURE_FILE_COUNT)

    def test_package_json_only_safe_keys_used(self):
        info = pa.read_package_json(self.proj, "package.json")
        self.assertEqual(info["main"], "index.js")
        self.assertIn("dev", info["scripts"])
        self.assertNotIn("version", info)
        self.assertNotIn("description", info)


# ---------------------------------------------------------------------------
# 3. Masking / privacy
# ---------------------------------------------------------------------------

class TestMasking(BaseCase):
    def test_mask_path_generic_users(self):
        self.assertEqual(pa.mask_path("/Users/alice/proj"), "~/proj")
        self.assertEqual(pa.mask_path("/Users/alice"), "~")
        self.assertEqual(pa.mask_path("/home/bob/work/app"), "~/work/app")
        self.assertEqual(pa.mask_path("C:\\Users\\carol\\proj"), "~\\proj")

    def test_mask_path_leaves_other_paths(self):
        self.assertEqual(pa.mask_path("/opt/server/app"), "/opt/server/app")
        self.assertEqual(pa.mask_path("relative/path"), "relative/path")
        self.assertEqual(pa.mask_path("~/already"), "~/already")
        self.assertEqual(pa.mask_path(""), "")

    def test_mask_path_does_not_match_prefix_lookalike(self):
        home = str(Path.home())
        sibling = home + "2/sub"
        self.assertEqual(pa.mask_path(sibling), sibling)

    def test_root_below_directory_named_home_is_not_mangled(self):
        # 5-B: /.../home/demo-app uses "home" as an ordinary directory name.
        proj = self.make_project(self.tmp / "home" / "demo-app")
        anchor = pa.build_anchor(proj, collect_versions=False)
        self.assertEqual(anchor["project"]["root"], str(proj))
        self.assertEqual(anchor["project"]["name"], "demo-app")
        self.assertTrue(anchor["masked"])
        self.assertEqual(pa.find_unmasked_home_paths(anchor), [])
        pa.write_anchor_files(proj, anchor)
        checks = pa.verify_anchor(proj, anchor)
        self.assertEqual([c for c in checks if c["level"] == "error"], [])
        self.assertFalse(any("루트 경로가 현재와 다릅니다" in c["message"] for c in checks))
        # real home paths are still detected at an absolute-path position
        self.assertTrue(pa.HOME_LEAK_RE.search("/home/alice/proj"))
        self.assertTrue(pa.HOME_LEAK_RE.search("path: /Users/bob/app"))
        self.assertIsNone(pa.HOME_LEAK_RE.search("/tmp/home/demo-app"))
        self.assertEqual(pa.mask_text("/tmp/home/demo-app"), "/tmp/home/demo-app")

    def test_mask_text(self):
        self.assertEqual(pa.mask_text("node at /Users/alice/.nvm/bin/node"), "node at ~/.nvm/bin/node")
        self.assertEqual(pa.mask_text("no path here"), "no path here")

    def test_home_masked_in_scan(self):
        fake_home = self.tmp / "alice_secret"
        proj = self.make_project(fake_home / "projects" / "demo")
        with mock.patch.dict(os.environ, {"HOME": str(fake_home), "USERPROFILE": str(fake_home)}):
            anchor = pa.build_anchor(proj, collect_versions=False)
            map_text = pa.render_workspace_map(anchor)
        anchor_text = json.dumps(anchor, ensure_ascii=False)
        self.assertEqual(anchor["project"]["root"], "~/projects/demo")
        self.assertTrue(anchor["masked"])
        self.assertNotIn("alice_secret", anchor_text)
        self.assertNotIn("alice_secret", map_text)
        self.assertNotIn(str(fake_home), anchor_text)
        self.assertNotIn(str(fake_home), map_text)
        # No unmasked home-like path remains anywhere in the anchor or map.
        self.assertEqual(pa.find_unmasked_home_paths(anchor), [])
        self.assertEqual(pa.find_unmasked_home_paths_in_text(map_text), [])

    def test_home_masked_in_cli_files(self):
        fake_home = self.tmp / "bob_secret"
        proj = self.make_project(fake_home / "projects" / "demo")
        r = run_cli(["init", "--no-versions"], cwd=proj, env_extra={"HOME": str(fake_home), "USERPROFILE": str(fake_home)})
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        anchor_text = (proj / pa.ANCHOR_FILE).read_text(encoding="utf-8")
        map_text = (proj / pa.MAP_FILE).read_text(encoding="utf-8")
        self.assertIn("~/projects/demo", anchor_text)
        self.assertNotIn("bob_secret", anchor_text)
        self.assertNotIn("bob_secret", map_text)

    def test_no_mask_home_keeps_absolute_root(self):
        r = run_cli(["scan", "--no-mask-home", "--no-versions", "--json"], cwd=self.proj)
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        anchor = json.loads(r.stdout)
        self.assertFalse(anchor["masked"])
        self.assertEqual(anchor["project"]["root"], str(self.proj))

    def test_no_mask_home_map_warns(self):
        r = run_cli(["scan", "--no-mask-home", "--no-versions"], cwd=self.proj)
        self.assertEqual(r.returncode, 0)
        self.assertIn("no-mask-home", r.stdout)
        map_text = (self.proj / pa.MAP_FILE).read_text(encoding="utf-8")
        self.assertIn("--no-mask-home", map_text)


# ---------------------------------------------------------------------------
# 4. verify
# ---------------------------------------------------------------------------

class TestVerify(BaseCase):
    def setUp(self):
        super().setUp()
        self.init_project()

    def verify(self, *extra, proj=None):
        return run_cli(["verify", *extra], cwd=proj or self.proj)

    def test_fresh_anchor_passes(self):
        r = self.verify()
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        self.assertIn("FAIL 0", r.stdout)
        self.assertIn("검증 결과", r.stdout)

    def test_missing_folder_fails(self):
        shutil.rmtree(self.proj / "src")
        r = self.verify()
        self.assertEqual(r.returncode, 1)
        self.assertIn("핵심 폴더 누락", r.stdout)
        self.assertIn("src", r.stdout)

    def test_folder_replaced_by_file_fails(self):
        shutil.rmtree(self.proj / "docs")
        (self.proj / "docs").write_text("not a dir", encoding="utf-8")
        r = self.verify()
        self.assertEqual(r.returncode, 1)
        self.assertIn("폴더여야 할 경로", r.stdout)

    def test_missing_entry_point_fails(self):
        (self.proj / "main.py").unlink()
        r = self.verify()
        self.assertEqual(r.returncode, 1)
        self.assertIn("진입점 파일 누락", r.stdout)
        self.assertIn("main.py", r.stdout)

    def test_missing_manifest_fails(self):
        (self.proj / "requirements.txt").unlink()
        r = self.verify()
        self.assertEqual(r.returncode, 1)
        self.assertIn("매니페스트 누락", r.stdout)

    def test_missing_venv_python_fails(self):
        (self.proj / ".venv" / "bin" / "python").unlink()
        r = self.verify()
        self.assertEqual(r.returncode, 1)
        self.assertIn("가상환경 파이썬 실행 파일 누락", r.stdout)

    def test_missing_venv_dir_fails(self):
        shutil.rmtree(self.proj / ".venv")
        r = self.verify()
        self.assertEqual(r.returncode, 1)
        self.assertIn("가상환경 폴더 누락", r.stdout)

    def test_missing_map_file_fails(self):
        (self.proj / pa.MAP_FILE).unlink()
        r = self.verify()
        self.assertEqual(r.returncode, 1)
        self.assertIn("WORKSPACE_MAP.md", r.stdout)

    def test_missing_anchor_fails(self):
        self.anchor_path().unlink()
        r = self.verify()
        self.assertEqual(r.returncode, 1)
        self.assertIn("앵커 파일이 없습니다", r.stderr)

    def test_corrupt_anchor_fails(self):
        self.anchor_path().write_text("{not json", encoding="utf-8")
        r = self.verify()
        self.assertEqual(r.returncode, 1)
        self.assertIn("읽을 수 없습니다", r.stderr)

    def test_non_object_anchor_fails(self):
        self.anchor_path().write_text("[1, 2, 3]", encoding="utf-8")
        r = self.verify()
        self.assertEqual(r.returncode, 1)
        self.assertIn("형식이 올바르지 않습니다", r.stderr)

    def test_bad_schema_fails(self):
        anchor = self.load_anchor()
        anchor["schema"] = "path-anchor/v999"
        self.save_anchor(anchor)
        r = self.verify()
        self.assertEqual(r.returncode, 1)
        self.assertIn("스키마", r.stdout)

    def test_absolute_path_in_anchor_flagged(self):
        anchor = self.load_anchor()
        anchor["key_folders"].append({
            "path": "/abs/path/src", "role": "source", "files": 0, "code_files": 0, "languages": [],
        })
        self.save_anchor(anchor)
        r = self.verify()
        self.assertEqual(r.returncode, 1)
        self.assertIn("절대 경로", r.stdout)

    def test_parent_escape_path_flagged(self):
        anchor = self.load_anchor()
        anchor["manifests"].append("../outside/package.json")
        self.save_anchor(anchor)
        r = self.verify()
        self.assertEqual(r.returncode, 1)
        self.assertIn("프로젝트 밖", r.stdout)

    def test_home_leak_with_masked_true_is_error(self):
        anchor = self.load_anchor()
        anchor["project"]["root"] = "/Users/alice_secret/proj"
        self.save_anchor(anchor)
        r = self.verify()
        self.assertEqual(r.returncode, 1)
        self.assertIn("개인 홈 경로", r.stdout)

    def test_home_leak_in_map_with_masked_true_is_error(self):
        map_path = self.proj / pa.MAP_FILE
        map_path.write_text(map_path.read_text(encoding="utf-8") + "\nleak: /home/alice/secret\n", encoding="utf-8")
        r = self.verify()
        self.assertEqual(r.returncode, 1)
        self.assertIn("WORKSPACE_MAP.md 에 개인 홈 경로", r.stdout)

    def test_unmasked_anchor_warns_and_strict_fails(self):
        anchor = self.load_anchor()
        anchor["masked"] = False
        anchor["project"]["root"] = "/home/alice/proj"
        self.save_anchor(anchor)
        r = self.verify()
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        self.assertIn("홈 경로가 그대로", r.stdout)
        self.assertIn("WARN", r.stdout)
        r_strict = self.verify("--strict")
        self.assertEqual(r_strict.returncode, 1)

    def test_missing_tool_path_warns_and_strict_fails(self):
        anchor = self.load_anchor()
        anchor["tools"]["fake-tool-xyz"] = {"path": "/nonexistent/bin/fake-tool", "version": None}
        self.save_anchor(anchor)
        r = self.verify()
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        self.assertIn("도구 경로가 사라졌거나", r.stdout)
        self.assertEqual(self.verify("--strict").returncode, 1)

    def test_changed_tool_path_warns(self):
        other = shutil.which("sh") or "/bin/sh"
        if not os.path.exists(other):
            self.skipTest("no alternative existing executable found")
        anchor = self.load_anchor()
        anchor["tools"]["python3"] = {"path": other, "version": None}
        self.save_anchor(anchor)
        r = self.verify()
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        self.assertIn("런타임 경로 변경", r.stdout)

    def test_removed_npm_script_warns(self):
        pkg_path = self.proj / "package.json"
        pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
        del pkg["scripts"]["dev"]
        pkg_path.write_text(json.dumps(pkg), encoding="utf-8")
        r = self.verify()
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        self.assertIn("package.json 스크립트가 사라졌습니다", r.stdout)

    def test_moved_project_root_warns(self):
        moved = self.tmp / "moved" / "demo2"
        moved.parent.mkdir(parents=True)
        shutil.copytree(self.proj, moved)
        r = self.verify(proj=moved)
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        self.assertIn("루트 경로가 현재와 다릅니다", r.stdout)
        self.assertEqual(self.verify("--strict", proj=moved).returncode, 1)

    def test_verify_json_structure(self):
        r = self.verify("--json")
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        data = json.loads(r.stdout)
        self.assertTrue(data["ok"])
        self.assertFalse(data["strict"])
        self.assertIn("summary", data)
        self.assertEqual(data["summary"]["error"], 0)
        self.assertIsInstance(data["checks"], list)
        self.assertTrue(all({"level", "message"} <= set(c.keys()) for c in data["checks"]))


# ---------------------------------------------------------------------------
# 5. doctor
# ---------------------------------------------------------------------------

class TestDoctor(BaseCase):
    def make_clean_project(self) -> Path:
        p = self.make_project(self.tmp / "clean" / "mini", {"main.py": "print(1)\n"})
        r = run_cli(["init", "--no-versions"], cwd=p)
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        return p

    def test_clean_project_no_warnings(self):
        p = self.make_clean_project()
        r = run_cli(["doctor", "--json"], cwd=p)
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        data = json.loads(r.stdout)
        self.assertTrue(data["ok"])
        self.assertEqual(data["summary"]["error"], 0)
        self.assertEqual(data["summary"]["warn"], 0, msg=json.dumps(data["checks"], ensure_ascii=False, indent=2))

    def test_fixture_project_runs_with_inactive_venv_warning(self):
        self.init_project()
        r = run_cli(["doctor"], cwd=self.proj)
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        self.assertIn("가상환경", r.stdout)
        self.assertIn("요약:", r.stdout)
        self.assertIn("FAIL 0", r.stdout)

    def test_missing_anchor_fails_with_init_hint(self):
        r = run_cli(["doctor"], cwd=self.proj)
        self.assertEqual(r.returncode, 1)
        self.assertIn("path_anchor.py init", r.stdout)

    def test_stale_anchor_warns(self):
        self.init_project()
        anchor = self.load_anchor()
        anchor["generated_at"] = "2020-01-01T00:00:00+00:00"
        self.save_anchor(anchor)
        r = run_cli(["doctor", "--json"], cwd=self.proj)
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        data = json.loads(r.stdout)
        self.assertTrue(any("지났습니다" in c["message"] for c in data["checks"]))
        self.assertGreaterEqual(data["summary"]["warn"], 1)

    def test_tool_version_drift_warns(self):
        p = self.make_clean_project()
        anchor = json.loads((p / pa.ANCHOR_FILE).read_text(encoding="utf-8"))
        anchor["tools"]["python"]["version"] = "0.0.1"
        self.save_anchor(anchor, p)
        r = run_cli(["doctor", "--json"], cwd=p)
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        data = json.loads(r.stdout)
        self.assertTrue(any("버전 변경" in c["message"] for c in data["checks"]))
        self.assertEqual(data["summary"]["error"], 0)

    def test_broken_venv_fails(self):
        self.init_project()
        (self.proj / ".venv" / "bin" / "python").unlink()
        r = run_cli(["doctor"], cwd=self.proj)
        self.assertEqual(r.returncode, 1)
        self.assertIn("FAIL", r.stdout)
        self.assertIn("가상환경 파이썬", r.stdout)

    def test_path_missing_entry_warns(self):
        p = self.make_clean_project()
        env = {"PATH": os.environ.get("PATH", "") + os.pathsep + "/nonexistent_path_dir_xyz"}
        r = run_cli(["doctor", "--json"], cwd=p, env_extra=env)
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        data = json.loads(r.stdout)
        self.assertTrue(any("PATH에 존재하지 않는" in c["message"] for c in data["checks"]))
        self.assertEqual(data["summary"]["error"], 0)

    def test_doctor_json_fields(self):
        p = self.make_clean_project()
        r = run_cli(["doctor", "--json"], cwd=p)
        data = json.loads(r.stdout)
        self.assertEqual(set(data.keys()), {"root", "ok", "summary", "checks"})
        self.assertIn("ok", data["summary"])
        self.assertIn("warn", data["summary"])
        self.assertIn("error", data["summary"])
        self.assertTrue(all({"level", "message"} <= set(c.keys()) for c in data["checks"]))

    def test_masking_off_warns(self):
        r = run_cli(["scan", "--no-mask-home", "--no-versions"], cwd=self.proj)
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        r = run_cli(["doctor", "--json"], cwd=self.proj)
        data = json.loads(r.stdout)
        self.assertTrue(any("마스킹 OFF" in c["message"] for c in data["checks"]))


# ---------------------------------------------------------------------------
# 6. prompt
# ---------------------------------------------------------------------------

class TestPrompt(BaseCase):
    def setUp(self):
        super().setUp()
        self.init_project()

    def prompt(self, *extra, proj=None):
        return run_cli(["prompt", *extra], cwd=proj or self.proj)

    def test_default_korean_prompt(self):
        r = self.prompt()
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        out = r.stdout.rstrip("\n")
        self.assertTrue(out.startswith("[PATH ANCHOR]"))
        self.assertIn("루트: " + str(self.proj), out)
        self.assertIn("실행: npm run dev", out)
        self.assertIn("테스트: npm test", out)
        self.assertIn("주요 폴더:", out)
        self.assertIn("진입점:", out)
        self.assertIn("WORKSPACE_MAP.md", out)
        self.assertIn("python3 path_anchor.py verify", out)
        self.assertLessEqual(len(out), 1400)

    def test_english_prompt(self):
        r = self.prompt("--lang", "en")
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        out = r.stdout.rstrip("\n")
        self.assertIn("Root: ", out)
        self.assertIn("Run: npm run dev", out)
        self.assertIn("Test: npm test", out)
        self.assertIn("Rules:", out)
        self.assertIn("Key folders:", out)
        self.assertNotIn("루트:", out)

    def test_prompt_respects_max_chars_200(self):
        r = self.prompt("--max-chars", "200")
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        out = r.stdout.rstrip("\n")
        self.assertLessEqual(len(out), 200)
        self.assertTrue(out.startswith("[PATH ANCHOR]"))

    def test_prompt_respects_max_chars_20(self):
        r = self.prompt("--max-chars", "20")
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        out = r.stdout.rstrip("\n")
        self.assertLessEqual(len(out), 20)
        self.assertTrue(out.startswith("[PATH ANCHOR]"))

    def test_prompt_trims_optional_sections_first(self):
        # Add many folders so the default block would overflow a small budget.
        for i in range(12):
            d = self.proj / f"folder_{i:02d}"
            d.mkdir()
            (d / "code.py").write_text("x = 1\n", encoding="utf-8")
        run_cli(["scan", "--no-versions"], cwd=self.proj)
        r = self.prompt("--max-chars", "330")
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        out = r.stdout.rstrip("\n")
        self.assertLessEqual(len(out), 330)
        self.assertIn("루트:", out)
        # Either the folder line is shortened or dropped, never overflowing.
        if "주요 폴더:" in out:
            self.assertLess(out.count("folder_"), 12)

    def test_prompt_stats(self):
        r = self.prompt("--stats")
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        self.assertIn("[stats] chars=", r.stderr)

    def test_prompt_missing_anchor(self):
        self.anchor_path().unlink()
        r = self.prompt()
        self.assertEqual(r.returncode, 1)
        self.assertIn("앵커 파일이 없습니다", r.stderr)

    def test_prompt_max_chars_too_small_rejected(self):
        r = self.prompt("--max-chars", "10")
        self.assertEqual(r.returncode, 2)

    def test_prompt_minimal_empty_project(self):
        p = self.make_project(self.tmp / "emptyproj", {})
        r = run_cli(["init", "--no-versions"], cwd=p)
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        r = run_cli(["prompt"], cwd=p)
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        self.assertIn("[PATH ANCHOR]", r.stdout)
        self.assertIn("루트:", r.stdout)
        self.assertIn("WORKSPACE_MAP.md", r.stdout)


# ---------------------------------------------------------------------------
# 7. cost-note
# ---------------------------------------------------------------------------

class TestCostNote(BaseCase):
    def cost(self, *extra):
        return run_cli(["cost-note", *extra], cwd=self.proj)

    def test_default_text_contains_assumptions_and_disclaimer(self):
        r = self.cost()
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        self.assertIn("가정 (ASSUMPTIONS", r.stdout)
        self.assertIn("손익분기", r.stdout)
        self.assertIn("정직한 한계", r.stdout)
        self.assertIn("작은 프로젝트", r.stdout)
        self.assertIn("측정값이 아닙니다", r.stdout)

    def test_default_json_math(self):
        r = self.cost("--json")
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        data = json.loads(r.stdout)
        a = data["assumptions"]
        self.assertEqual(a["sessions"], 20)
        self.assertEqual(a["recon_tokens"], 4000)
        self.assertEqual(a["prompt_tokens"], 250)
        self.assertEqual(a["scan_tokens"], 1500)
        self.assertEqual(a["price_per_mtok"], 3.0)
        self.assertAlmostEqual(data["break_even_sessions_exact"], 0.4)
        self.assertEqual(data["break_even_sessions"], 1)
        h20 = next(h for h in data["horizons"] if h["sessions"] == 20)
        self.assertEqual(h20["without_tokens"], 80000)
        self.assertEqual(h20["with_tokens"], 6500)
        self.assertEqual(h20["saved_tokens"], 73500)
        self.assertAlmostEqual(h20["saved_usd"], 0.2205)
        scen = {s["name"]: s for s in data["scenarios"]}
        self.assertEqual(scen["small"]["break_even_sessions"], 2)
        self.assertEqual(scen["small"]["saved_tokens_at_sessions"], 23500)
        self.assertEqual(scen["medium"]["break_even_sessions"], 1)
        self.assertEqual(scen["large"]["saved_tokens_at_sessions"], 153500)

    def test_custom_assumptions_show_net_loss_for_one_session(self):
        r = self.cost(
            "--sessions", "1", "--recon-tokens", "1000",
            "--prompt-tokens", "500", "--scan-tokens", "3000", "--json",
        )
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        data = json.loads(r.stdout)
        self.assertEqual(data["per_session_saving_tokens"], 500)
        self.assertEqual(data["break_even_sessions_exact"], 6.0)
        self.assertEqual(data["break_even_sessions"], 6)
        h1 = next(h for h in data["horizons"] if h["sessions"] == 1)
        self.assertEqual(h1["saved_tokens"], -2500)
        self.assertLess(h1["saved_usd"], 0)
        scen = {s["name"]: s for s in data["scenarios"]}
        self.assertTrue(scen["small"]["net_negative"])
        text = self.cost(
            "--sessions", "1", "--recon-tokens", "1000",
            "--prompt-tokens", "500", "--scan-tokens", "3000",
        ).stdout
        self.assertIn("회수하지 못합니다", text)

    def test_no_break_even_when_prompt_costs_more_than_recon(self):
        r = self.cost("--recon-tokens", "200", "--prompt-tokens", "250", "--json")
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        data = json.loads(r.stdout)
        self.assertIsNone(data["break_even_sessions"])
        self.assertIsNone(data["break_even_sessions_exact"])
        text = self.cost("--recon-tokens", "200", "--prompt-tokens", "250").stdout
        self.assertIn("손익분기: 없음", text)

    def test_zero_price_is_allowed(self):
        r = self.cost("--price-per-mtok", "0", "--json")
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        data = json.loads(r.stdout)
        self.assertTrue(all(h["saved_usd"] == 0 for h in data["horizons"]))

    def test_english_output(self):
        r = self.cost("--lang", "en")
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        self.assertIn("ASSUMPTIONS", r.stdout)
        self.assertIn("Break-even", r.stdout)
        self.assertIn("Honest limits", r.stdout)

    def test_invalid_negative_args_rejected(self):
        self.assertEqual(self.cost("--sessions", "0").returncode, 2)
        self.assertEqual(self.cost("--scan-tokens", "-1").returncode, 2)
        self.assertEqual(self.cost("--price-per-mtok", "-0.5").returncode, 2)


# ---------------------------------------------------------------------------
# 8. diff
# ---------------------------------------------------------------------------

class TestDiff(BaseCase):
    def setUp(self):
        super().setUp()
        self.init_project()

    def diff(self, *extra):
        return run_cli(["diff", *extra], cwd=self.proj)

    def test_no_changes_no_drift(self):
        r = self.diff()
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        self.assertIn("구조 변경 없음", r.stdout)
        self.assertIn(f"파일 수 {FIXTURE_FILE_COUNT} -> {FIXTURE_FILE_COUNT} (0)", r.stdout)
        data = json.loads(self.diff("--json").stdout)
        self.assertFalse(data["drift"])
        self.assertEqual(data["file_count"]["delta"], 0)

    def test_added_folder_and_removed_entry(self):
        (self.proj / "main.py").unlink()
        (self.proj / "lib").mkdir()
        (self.proj / "lib" / "extra.py").write_text("x = 1\n", encoding="utf-8")
        r = self.diff("--json")
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        data = json.loads(r.stdout)
        self.assertTrue(data["drift"])
        self.assertIn("lib", data["added"]["folders"])
        self.assertIn("main.py", data["removed"]["entry_points"])
        text = self.diff().stdout
        self.assertIn("+ 추가된 폴더", text)
        self.assertIn("- 사라진 진입점", text)

    def test_fail_on_drift_exit_code(self):
        (self.proj / "lib").mkdir()
        self.assertEqual(self.diff().returncode, 0)
        self.assertEqual(self.diff("--fail-on-drift").returncode, 1)

    def test_added_package_script_is_drift(self):
        pkg_path = self.proj / "package.json"
        pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
        pkg["scripts"]["lint"] = "echo lint"
        pkg_path.write_text(json.dumps(pkg), encoding="utf-8")
        data = json.loads(self.diff("--json").stdout)
        self.assertTrue(data["drift"])
        self.assertIn("package.json:lint", data["added"]["entry_points"])
        self.assertEqual(self.diff("--fail-on-drift").returncode, 1)

    def test_file_count_only_change_is_not_structural_drift(self):
        (self.proj / "notes.txt").write_text("hello\n", encoding="utf-8")
        data = json.loads(self.diff("--json").stdout)
        self.assertFalse(data["drift"])
        self.assertEqual(data["file_count"]["before"], FIXTURE_FILE_COUNT)
        self.assertEqual(data["file_count"]["after"], FIXTURE_FILE_COUNT + 1)
        self.assertEqual(data["file_count"]["delta"], 1)
        r = self.diff("--fail-on-drift")
        self.assertEqual(r.returncode, 0)
        self.assertIn("(+1)", self.diff().stdout)
        self.assertIn("구조 변경 없음", self.diff().stdout)

    def test_git_branch_change_detected(self):
        (self.proj / ".git" / "HEAD").write_text("ref: refs/heads/feature\n", encoding="utf-8")
        data = json.loads(self.diff("--json").stdout)
        self.assertTrue(data["drift"])
        self.assertTrue(any("git 브랜치" in c for c in data["changed"]))

    def test_tool_path_change_detected(self):
        anchor = self.load_anchor()
        anchor["tools"]["python"]["path"] = "/opt/old/python"
        self.save_anchor(anchor)
        data = json.loads(self.diff("--json").stdout)
        self.assertTrue(data["drift"])
        self.assertTrue(any("도구 경로: python" in c for c in data["changed"]))

    def test_venv_python_removed_detected(self):
        (self.proj / ".venv" / "bin" / "python").unlink()
        data = json.loads(self.diff("--json").stdout)
        self.assertTrue(data["drift"])
        self.assertTrue(any("가상환경 파이썬 존재" in c for c in data["changed"]))

    def test_new_manifest_detected(self):
        (self.proj / "Dockerfile").write_text("FROM python:3.12\n", encoding="utf-8")
        data = json.loads(self.diff("--json").stdout)
        self.assertTrue(data["drift"])
        self.assertIn("Dockerfile", data["added"]["manifests"])

    def test_diff_missing_anchor(self):
        self.anchor_path().unlink()
        r = self.diff()
        self.assertEqual(r.returncode, 1)
        self.assertIn("앵커 파일이 없습니다", r.stderr)

    def test_diff_bad_schema(self):
        anchor = self.load_anchor()
        anchor["schema"] = "other/v1"
        self.save_anchor(anchor)
        r = self.diff()
        self.assertEqual(r.returncode, 1)
        self.assertIn("스키마", r.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
