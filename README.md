# 🐙 path-anchor-ai

**Fix your AI coding sessions' paths once — stop paying credits for the same folder hunt every session.**

**AI 세션마다 같은 폴더를 다시 찾느라 크레딧을 태우지 않게 — 프로젝트 경로를 1회 스캔해 고정하는 무의존성 Python 3.9+ CLI**

A zero-dependency Python 3.9+ CLI for beginners and solo builders. Scan a project **once**, freeze the layout into `WORKSPACE_MAP.md` + `.path-anchor.json`, and paste a tiny path-anchor block at the top of every new Claude / GPT / Gemini / Cursor session.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white)](#tech-stack)
[![Dependencies: 0](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](#tech-stack)
[![Tests: 101 passing](https://img.shields.io/badge/tests-101%20passing-success.svg)](#tests)

> The project/tool name is **path-anchor-ai**; the CLI file is `path_anchor.py`; the GitHub repository is **[lasesed-hub/path-anchor-a](https://github.com/lasesed-hub/path-anchor-a)** (the clone URL below uses the actual repo name).

**핵심 3줄 · Key features**
- 1회 스캔으로 `WORKSPACE_MAP.md` + `.path-anchor.json` 고정 (홈 경로 자동 마스킹)
- `verify` · `doctor` — 경로 이동/삭제, 깨진 가상환경, 런타임·스크립트 변경 즉시 검출
- `prompt` — 새 AI 세션 첫 줄에 붙여넣을 초압축 컨텍스트 블록 출력

**복붙 퀵스타트 · Quick start (30초)**
```bash
git clone https://github.com/lasesed-hub/path-anchor-a.git && cd path-anchor-a
cp path_anchor.py /path/to/your-project/ && cd /path/to/your-project
python3 path_anchor.py init && python3 path_anchor.py prompt
```

---

## English

### The problem

Each new AI session starts blind. The AI lists folders, guesses where `src/` is, runs the wrong entry file, looks for a virtualenv that lives somewhere else — and every one of those tool calls and wrong turns is billed as tokens (or eats your message quota). On the same project, this happens **again and again**, and sometimes the AI runs commands from the wrong directory before realizing it.

### What it does

`path-anchor-ai` does a **one-time scan** of a project root and writes two small files at the root:

| File | Purpose |
|---|---|
| `WORKSPACE_MAP.md` | Compact, human/AI-readable map: folders + roles, languages, entry points, package managers, manifests, virtualenvs, resolved runtime paths with versions, run/test hints, rules for AI sessions |
| `.path-anchor.json` | The same data as machine-readable JSON (`schema: path-anchor/v1`) for `verify`, `doctor`, `prompt`, `diff` |

Then it gives you one-line commands to **keep paths pinned**:

- `verify` / `doctor` — instantly catch a folder that moved or was deleted, a broken/missing virtualenv, a changed runtime path, a package.json script that vanished, unmasked personal paths, and (in `doctor`) PATH issues and version drift.
- `prompt` — print a **super-compact context block** to paste as the first line of a new AI session.
- `diff` — compare the anchor with the current filesystem: folders, entry points, manifests, virtualenvs, package managers, runtimes, git branch.
- `cost-note` — an **explicit-assumption** calculator for "re-exploring every session" vs "one scan + short prompt block", so you can see when an anchor pays off and when it does not.

### The honest trade-off (please read)

This is not free magic, and the savings are not guaranteed:

- **One-time cost.** The first scan/read costs tokens too. With the default illustrative assumptions in `cost-note` (1,500 tokens for the scan, 250 tokens per session prompt block, 4,000 tokens per session of re-exploration), break-even is about **0.4 sessions**. That number is an **assumption, not a measurement**.
- **Small projects may not benefit.** If your project is tiny (or your AI tool lists the whole tree in one call for ~1,500 tokens or less), the per-session prompt block (~250 tokens) can cost as much as or more than re-exploring. `cost-note` includes a "small" sensitivity row on purpose: at 1,500 re-exploration tokens/session it breaks even at 2 sessions and saves much less than the medium/large rows.
- **Tools that already cache/index the workspace** shrink the re-exploration cost, so real savings will be smaller than the example table.
- **The anchor is a static snapshot.** It can't make an AI obey it. `verify` tells *you* (and the AI, if it runs it) that a path is missing — the AI still has to follow the instructions.
- **Detection is heuristic** (file names, manifest files, PATH lookups). Always glance at the generated map; run `scan` after structural changes.
- **Prices and token counts vary** by model, cache discounts, output tokens and flat-rate plans. `cost-note` only computes input tokens at an illustrative USD price you can change.

### Quick start (30 seconds)

```bash
# 1) Get it — no install step, Python 3.9+ is all you need
git clone https://github.com/lasesed-hub/path-anchor-a.git
cd path-anchor-a

# 2) Copy the single-file CLI into your own project root
cp path_anchor.py ~/projects/my-app/path_anchor.py
cd ~/projects/my-app

# 3) One-time scan -> .path-anchor.json + WORKSPACE_MAP.md
python3 path_anchor.py init

# 4) Check the anchor (paths, virtualenv, runtimes, masking)
python3 path_anchor.py verify
python3 path_anchor.py doctor

# 5) Print the first-message block and paste it into a new AI session
python3 path_anchor.py prompt
#   clipboard:    macOS `| pbcopy`  ·  Windows PowerShell `| Set-Clipboard`  ·  Linux `| xclip -selection clipboard`
```

When the project layout changes, refresh and compare:

```bash
python3 path_anchor.py diff          # what changed vs the anchor?
python3 path_anchor.py scan          # re-scan and refresh both files
```

**Example `prompt` output** (Korean is the default; add `--lang en` for English):

```text
[PATH ANCHOR] 새 세션 경로 고정 블록 — 전체 재탐색 금지
루트: ~/projects/my-app
실행: python3 main.py
테스트: python3 -m unittest discover -s tests
Pkg: pip · 가상환경: .venv/bin/python
주요 폴더: src/ (source, 12), tests/ (tests, 5), docs/ (documentation, 3)
진입점: main.py, src/app.py
규칙: 경로는 WORKSPACE_MAP.md를 따르라. 파일·폴더가 없거나 다르면 전체 탐색 전에 verify를 먼저 실행하라.
점검: python3 path_anchor.py verify · 갱신: python3 path_anchor.py scan
```

`--max-chars` (default 1400) hard-caps the block; folder/entry lists shrink first, then optional lines.

### Commands

| Command | What it does |
|---|---|
| `init [root] [--force] [--mask-home/--no-mask-home] [--max-depth N] [--no-versions] [--json]` | One-time scan. Writes `.path-anchor.json` + `WORKSPACE_MAP.md`. Refuses to overwrite existing anchor files unless `--force`. |
| `scan [root] [--dry-run] [...]` | Re-scan and refresh both files (or preview with `--dry-run`). |
| `verify [root] [--strict] [--json]` | Check recorded folders, entry points, manifests, virtualenvs, runtime tool paths, path hygiene (relative-only), unmasked home paths, git. Exit 1 on errors (or warnings with `--strict`). |
| `doctor [root] [--json]` | `verify` + anchor freshness, virtualenv activation, runtime path **and version** drift, PATH sanity, python version, writability. Exit 1 on failures. |
| `prompt [root] [--lang ko\|en] [--max-chars N] [--stats]` | Print the paste-ready compact block. `--stats` reports chars and a rough `chars/4` token estimate (heuristic only) on stderr. |
| `diff [root] [--fail-on-drift] [--json]` | Structural diff between anchor and current state. File-count delta is reported as information, not structural drift. |
| `cost-note [--sessions N] [--recon-tokens N] [--prompt-tokens N] [--scan-tokens N] [--price-per-mtok X] [--lang ko\|en] [--json]` | Illustrative trade-off math with every assumption printed. |

All commands accept an optional `root` positional (default: current directory) and exit `0` on success, `1` on failures/blockers, `2` on invalid arguments.

### What gets scanned / what gets excluded

Scanned (names and counts only — file contents are not stored):

- Top-level folders (+ roles like `source`, `tests`, `docs`, `CI workflows`) with file counts and top languages
- Code languages by extension (`.py`, `.js`, `.ts`, `.go`, `.rs`, … — docs/config formats are not counted as languages)
- Manifests at depth ≤ 2: `package.json`, lockfiles, `requirements.txt`, `pyproject.toml`, `go.mod`, `Cargo.toml`, `Dockerfile`, `Makefile`, …
- Entry points by well-known file names (`main.py`, `index.js`, `index.ts`, `main.go`, `cmd/*/main.go`, `main.rs`, …) plus `package.json` `main`/`scripts` **keys only**
- Package managers from evidence files (`package-lock.json` → npm, `yarn.lock` → yarn, `pnpm-lock.yaml` → pnpm, `requirements.txt` → pip, `poetry.lock` → poetry, `uv.lock` → uv, …)
- Virtualenvs (`.venv`, `venv`, `env`, `.virtualenv`) and their Python executable path
- Resolved tool paths via `PATH`/`which` (`python`, `python3`, `pip`, `uv`, `node`, `npm`, `pnpm`, `yarn`, `bun`, `go`, `cargo`, `java`, `ruby`, `php`, `git`, …) with `--version` output
- Git repo presence and current branch (read from `.git/HEAD`)

**Never walked / never listed / never opened:**

- Excluded dirs: `.git`, `node_modules`, `vendor`, `.venv`/`venv`/`env`, `__pycache__`, build/dist/cache dirs, IDE dirs, `.ssh`, `.aws`, `.gnupg`, `.kube`, `.docker`, and other hidden directories (only `.github` is recorded)
- Sensitive files: `.env`, `.env.*`, `*.env`, `*.pem`, `*.key`, `*.p12`, `*.pfx`, `id_rsa*`, `id_ed25519*`, `.npmrc`, `.netrc`, `.pypirc`, and any data file (`json`/`yaml`/`yml`/`toml`/`txt`/`ini`/`cfg`/`conf`/`env`/`xml`/`key`/`pem`) whose name part (before the last extension) contains a credential word — `secret`, `token`, `password`, `passwd`, `credential`, `apikey`/`api_key`, `access_key`, `private_key`, `service_account`, `passphrase`. That covers `secrets.json`, `secrets.local.json`, `auth_token.json`, `credentials-prod.json`, `db_password.txt`, `private_key.json` and similar names. They are not counted in the map's file list; only a `skipped_sensitive` count is stored.
- The only file content read from your project is `package.json` (and only `name`-like safe keys: `main`, `scripts` **keys**, `packageManager`). Everything else is names, sizes/counts and `--version` text.

### Security & privacy

- **Home-path masking is ON by default (`--mask-home`).** Absolute paths under your home directory become `~/...`; generic `/Users/<name>`, `/home/<name>` and `C:\Users\<name>` prefixes are masked too, so `.path-anchor.json` and `WORKSPACE_MAP.md` are safe to commit or share.
- `--no-mask-home` keeps real absolute paths. `verify`/`doctor` then warn, and the generated map shows a warning banner. **Do not commit files made with `--no-mask-home`.**
- `verify` actively looks for unmasked home paths in both anchor files. If masking is recorded as ON but a personal path is found → **error**.
- All project entries in the anchor are **relative paths**; absolute or `..` escaping paths are flagged by `verify`.
- **100% local**: no network calls, no telemetry, no accounts, no API keys, no third-party packages.
- `.gitignore` intentionally does **not** ignore the two anchor files (they are meant to live with the project); it does ignore virtualenvs, caches and logs.

### `cost-note` in detail

```bash
python3 path_anchor.py cost-note
python3 path_anchor.py cost-note --sessions 50 --recon-tokens 8000 --price-per-mtok 5
python3 path_anchor.py cost-note --json
```

Default assumptions (**illustrative only — not measurements**): 20 sessions, 4,000 re-exploration tokens/session without the anchor, 250 tokens/session for the anchor block, 1,500 tokens for the one-time scan, $3 per 1M input tokens.

```text
| Sessions | Without anchor (tokens) | With anchor (tokens) | Saved (tokens) | Saved (USD) |
|---:|---:|---:|---:|---:|
| 1 | 4,000 | 1,750 | 2,250 | $0.0067 |
| 5 | 20,000 | 2,750 | 17,250 | $0.0518 |
| 10 | 40,000 | 4,000 | 36,000 | $0.1080 |
| 20 | 80,000 | 6,500 | 73,500 | $0.2205 |
| 50 | 200,000 | 14,000 | 186,000 | $0.5580 |
| 100 | 400,000 | 26,500 | 373,500 | $1.1205 |
```

Sensitivity at 20 sessions, varying **only** the re-exploration assumption:

| Scenario | Re-exploration tokens/session | Break-even sessions | Saved (tokens) | Saved (USD) |
|---|---:|---:|---:|---:|
| small | 1,500 | 2 | 23,500 | $0.0705 |
| medium | 4,000 | 1 | 73,500 | $0.2205 |
| large | 8,000 | 1 | 153,500 | $0.4605 |

The tool prints the same caveats every time: assumptions are not measurements; one-time scan cost; tools with workspace caching reduce savings; small projects may see the prompt block cost more than re-exploration; USD is an illustrative input-token price without cache discounts, output tokens or flat-rate plans.

### Limitations

- Heuristic folder/language/entry-point detection (no AST or config parsing beyond `package.json` safe keys). You may need to edit `WORKSPACE_MAP.md` (then don't run `scan`, which overwrites it) or extend the candidate lists in `path_anchor.py`.
- The generated commands assume `path_anchor.py` sits at the project root (as shown in Quick start).
- Cross-platform code paths for Windows exist (`Scripts/python.exe` virtualenvs, `C:\Users\…` masking, `.cmd` version probing), but CI has only been run on Linux; Windows behavior is **not** CI-verified.
- `diff` reports file-count changes as information, not structural drift, so `--fail-on-drift` only fires on folders, entry points, manifests, virtualenvs, package managers, runtimes, git branch or project root changes.
- `verify`/`doctor` compare runtime paths against the machine they run on; running them on a different machine than the scan will produce warnings.

### Tests

```bash
python3 -m unittest discover -s tests -v
# or
python3 tests/test_path_anchor.py
```

- **101 tests, 0 external packages**, ~20 seconds (mostly subprocess CLI round-trips).
- Coverage: scan content (folders, languages, manifests, package managers, entry points, commands, venvs, git, tools, counts, determinism, exclusions, sensitive-file skipping), home masking (`/Users`, `/home`, `C:\Users`, env home, CLI files, `--no-mask-home`), `init`/`scan` CLI flows (`--force`, `--dry-run`, `--json`, `--max-depth`), `verify` (missing folder/file/entry/manifest/venv/map, corrupt anchor, bad schema, absolute/escaping paths, home leaks, warnings + `--strict`, tool path drift, script removal, moved root, JSON), `doctor` (clean project, stale anchor, version drift, broken venv, PATH warning, JSON), `prompt` (ko/en, `--max-chars` 200/20, trimming, `--stats`, missing anchor), `cost-note` (math, net-loss at 1 session, no break-even, zero price, English, invalid args), `diff` (no drift, added/removed folder & entry, scripts, file-count-only, git branch, tool path, venv python, manifest, errors).

### Tech stack

- **Python 3.9+ standard library only** (`argparse`, `json`, `os`, `platform`, `re`, `shutil`, `subprocess`, `collections`, `datetime`, `pathlib`)
- **Storage**: two plain-text files at the project root (`.path-anchor.json`, `WORKSPACE_MAP.md`)
- **Tests**: `unittest`

### Project structure

```text
path-anchor-a/                 (GitHub repo name; tool name: path-anchor-ai)
├── path_anchor.py             # single-file CLI (stdlib only)
├── tests/
│   └── test_path_anchor.py    # 101 unittest tests
├── README.md                  # English first, then 한국어
├── LICENSE                    # MIT
└── .gitignore
```

### License

[MIT](LICENSE) © path-anchor-ai contributors

---

## 한국어

### 문제

새 AI 세션은 매번 "눈을 감고" 시작합니다. 폴더를 나열하고, `src/`가 어디인지 추측하고, 엉뚱한 실행 파일을 돌리고, 다른 곳에 있는 가상환경을 찾느라 헤맵니다. 그런데 이 탐색·시행착오는 **전부 토큰(또는 메시지 한도)으로 과금**되고, 같은 프로젝트에서 **매 세션마다 반복**됩니다. 심지어 잘못된 폴더에서 명령을 실행해 놓고 나서야 알아차리기도 합니다.

### 기능

`path-anchor-ai`는 프로젝트 루트를 **1회 스캔**해서 루트에 파일 2개를 고정합니다.

| 파일 | 용도 |
|---|---|
| `WORKSPACE_MAP.md` | 사람·AI가 읽는 압축 지도: 폴더+역할, 언어, 진입점, 패키지 매니저, 매니페스트, 가상환경, PATH에서 확인한 런타임 경로·버전, 실행/테스트 힌트, AI 세션 규칙 |
| `.path-anchor.json` | 같은 내용의 기계 판독용 JSON (`schema: path-anchor/v1`) — `verify`, `doctor`, `prompt`, `diff`가 사용 |

한 줄 명령으로 경로를 계속 고정합니다.

- `verify` / `doctor` — 폴더 이동·삭제, 깨진/누락된 가상환경, 바뀐 런타임 경로, 사라진 `package.json` 스크립트, 마스킹 안 된 개인 경로를 즉시 검사. `doctor`는 PATH 문제·도구 버전 변화·가상환경 활성화 여부까지 진단합니다.
- `prompt` — 새 Claude/GPT/Gemini/Cursor 세션 **첫 줄에 붙여넣을 초압축 경로 고정 블록**을 출력합니다.
- `diff` — 앵커와 현재 파일시스템을 비교합니다 (폴더·진입점·매니페스트·가상환경·패키지 매니저·런타임·git 브랜치).
- `cost-note` — "매 세션 재탐색" vs "1회 스캔 + 짧은 프롬프트" 토큰 트레이드오프를 **가정을 전부 명시해서** 계산합니다.

### 솔직한 트레이드오프 (꼭 읽어 주세요)

공짜 마법이 아니고, 절감을 보장하지도 않습니다.

- **초반 1회 비용이 있습니다.** 첫 스캔·맵 읽기에도 토큰이 듭니다. `cost-note` 기본 가정(스캔 1,500토큰 · 세션당 프롬프트 250토큰 · 세션당 재탐색 4,000토큰)에서는 손익분기가 약 **0.4세션**입니다. 이 숫자는 **측정값이 아니라 가정**입니다.
- **작은 프로젝트는 오히려 손해일 수 있습니다.** 프로젝트가 작아서 AI가 한 번에 전체 목록을 보여 주는 경우(≈1,500토큰 이하), 세션당 프롬프트 블록(≈250토큰)이 재탐색 비용과 비슷하거나 커질 수 있습니다. 그래서 `cost-note`에는 "작은 프로젝트"(재탐색 1,500토큰/세션) 민감도 행이 일부러 들어 있습니다. 이 경우 손익분기는 2세션이고 절감액도 중간·큰 프로젝트보다 훨씬 작습니다.
- **작업 폴더를 자동 인덱싱/캐시하는 AI 도구**라면 재탐색 비용이 더 작아져 실제 절감은 예시 표보다 줄어듭니다.
- **앵커는 정적 스냅샷**이라 AI가 지시를 반드시 따르게 만들 수는 없습니다. `verify`는 "이 경로가 사라졌다"를 알려 줄 뿐, 따르는 것은 AI의 몫입니다.
- **탐지는 휴리스틱**입니다(파일명·매니페스트·PATH 조회). 생성된 맵을 한 번 눈으로 확인하고, 구조가 바뀌면 `scan`을 실행하세요.
- **토큰 수·가격은 모델, 캐시 할인, 출력 토큰, 정액제에 따라 달라집니다.** `cost-note`는 입력 토큰만, 바꿀 수 있는 예시 USD 단가로 계산합니다.

### 빠른 시작 (30초)

```bash
# 1) 받기 — 설치 과정 없음, Python 3.9+만 있으면 끝
git clone https://github.com/lasesed-hub/path-anchor-a.git
cd path-anchor-a

# 2) 단일 파일 CLI를 내 프로젝트 루트로 복사
cp path_anchor.py ~/projects/my-app/path_anchor.py
cd ~/projects/my-app

# 3) 1회 스캔 -> .path-anchor.json + WORKSPACE_MAP.md 생성
python3 path_anchor.py init

# 4) 앵커 검증 (경로·가상환경·런타임·마스킹)
python3 path_anchor.py verify
python3 path_anchor.py doctor

# 5) 첫 메시지 블록 출력 -> 새 AI 세션 첫 줄에 붙여넣기
python3 path_anchor.py prompt
#   클립보드: macOS `| pbcopy` · Windows PowerShell `| Set-Clipboard` · Linux `| xclip -selection clipboard`
```

구조가 바뀌면 비교하고 갱신합니다.

```bash
python3 path_anchor.py diff          # 앵커와 달라진 점?
python3 path_anchor.py scan          # 다시 스캔해 두 파일 갱신
```

**`prompt` 출력 예시** (기본 한국어, `--lang en` 으로 영문 출력):

```text
[PATH ANCHOR] 새 세션 경로 고정 블록 — 전체 재탐색 금지
루트: ~/projects/my-app
실행: python3 main.py
테스트: python3 -m unittest discover -s tests
Pkg: pip · 가상환경: .venv/bin/python
주요 폴더: src/ (source, 12), tests/ (tests, 5), docs/ (documentation, 3)
진입점: main.py, src/app.py
규칙: 경로는 WORKSPACE_MAP.md를 따르라. 파일·폴더가 없거나 다르면 전체 탐색 전에 verify를 먼저 실행하라.
점검: python3 path_anchor.py verify · 갱신: python3 path_anchor.py scan
```

`--max-chars`(기본 1400)로 길이를 강제 제한합니다. 초과하면 폴더·진입점 목록부터 줄이고, 그다음 선택 항목을 뺍니다.

### 명령어

| 명령 | 설명 |
|---|---|
| `init [root] [--force] [--mask-home/--no-mask-home] [--max-depth N] [--no-versions] [--json]` | 1회 스캔. `.path-anchor.json` + `WORKSPACE_MAP.md` 생성. 기존 앵커가 있으면 `--force` 없이는 덮어쓰지 않음 |
| `scan [root] [--dry-run] [...]` | 다시 스캔해 갱신 (`--dry-run`은 파일을 쓰지 않고 미리보기) |
| `verify [root] [--strict] [--json]` | 기록된 폴더·진입점·매니페스트·가상환경·런타임 경로·경로 위생(상대 경로만)·마스킹 누락·git 검사. 오류 시 종료 코드 1 (`--strict`는 경고도 실패) |
| `doctor [root] [--json]` | `verify` + 앵커 신선도, 가상환경 활성화, 런타임 경로 **및 버전** 변화, PATH 상태, Python 버전, 쓰기 권한 진단. 실패 시 종료 코드 1 |
| `prompt [root] [--lang ko\|en] [--max-chars N] [--stats]` | 붙여넣기용 초압축 블록 출력. `--stats`는 글자 수와 대략 `chars/4` 토큰 추정을 stderr로 출력 (어디까지나 휴리스틱) |
| `diff [root] [--fail-on-drift] [--json]` | 앵커 vs 현재 상태 구조 비교. 파일 수 변화는 정보로만 표시하고 구조 변경으로 치지 않음 |
| `cost-note [--sessions N] [--recon-tokens N] [--prompt-tokens N] [--scan-tokens N] [--price-per-mtok X] [--lang ko\|en] [--json]` | 가정을 전부 출력하는 트레이드오프 예시 계산 |

모든 명령은 선택적 `root` 위치 인자(기본: 현재 폴더)를 받습니다. 종료 코드: 성공 `0`, 실패/차단 `1`, 잘못된 인자 `2`.

### 스캔 대상 / 제외 대상

스캔하는 것 (파일 **이름과 개수만** — 내용은 저장하지 않음):

- 최상위 폴더(+ `source`, `tests`, `docs`, `CI workflows` 같은 역할), 파일 수, 상위 언어
- 확장자 기준 코드 언어 (`.py`, `.js`, `.ts`, `.go`, `.rs`, … — 문서/설정 형식은 언어로 세지 않음)
- 깊이 2 이하 매니페스트: `package.json`, lockfile, `requirements.txt`, `pyproject.toml`, `go.mod`, `Cargo.toml`, `Dockerfile`, `Makefile` 등
- 잘 알려진 파일명 기준 진입점(`main.py`, `index.js`, `index.ts`, `main.go`, `cmd/*/main.go`, `main.rs` 등) + `package.json`의 `main`/`scripts` **키만**
- 근거 파일 기준 패키지 매니저(`package-lock.json` → npm, `yarn.lock` → yarn, `pnpm-lock.yaml` → pnpm, `requirements.txt` → pip, `poetry.lock` → poetry, `uv.lock` → uv 등)
- 가상환경(`.venv`, `venv`, `env`, `.virtualenv`)과 그 Python 실행 파일 경로
- `PATH`/`which`로 확인한 도구 경로(`python`, `python3`, `pip`, `uv`, `node`, `npm`, `pnpm`, `yarn`, `bun`, `go`, `cargo`, `java`, `ruby`, `php`, `git` 등)와 `--version` 출력
- git 저장소 여부와 현재 브랜치 (`.git/HEAD` 읽기)

**절대 탐색/목록화/열지 않는 것:**

- 제외 폴더: `.git`, `node_modules`, `vendor`, `.venv`/`venv`/`env`, `__pycache__`, 빌드/dist/캐시 폴더, IDE 폴더, `.ssh`, `.aws`, `.gnupg`, `.kube`, `.docker`, 기타 숨김 폴더 (`.github`만 기록)
- 민감 파일: `.env`, `.env.*`, `*.env`, `*.pem`, `*.key`, `*.p12`, `*.pfx`, `id_rsa*`, `id_ed25519*`, `.npmrc`, `.netrc`, `.pypirc`, 그리고 데이터 파일(`json`/`yaml`/`yml`/`toml`/`txt`/`ini`/`cfg`/`conf`/`env`/`xml`/`key`/`pem`) 중 이름 부분(마지막 확장자 앞)에 `secret`, `token`, `password`, `passwd`, `credential`, `apikey`/`api_key`, `access_key`, `private_key`, `service_account`, `passphrase`가 들어간 파일. `secrets.json`은 물론 `secrets.local.json`, `auth_token.json`, `credentials-prod.json`, `db_password.txt`, `private_key.json` 등도 해당됩니다. 파일 목록에도 세지 않고 `skipped_sensitive` 개수만 저장합니다.
- 프로젝트에서 내용을 읽는 파일은 `package.json` 하나뿐이며, 그것도 안전한 키(`main`, `scripts` **키**, `packageManager`)만 씁니다. 나머지는 이름·개수·`--version` 텍스트뿐입니다.

### 보안·개인정보

- **홈 경로 마스킹이 기본으로 켜져 있습니다(`--mask-home`).** 홈 디렉터리 아래 절대 경로는 `~/...`로 바뀌고, 일반적인 `/Users/<이름>`, `/home/<이름>`, `C:\Users\<이름>` 접두사도 가려지므로 `.path-anchor.json`과 `WORKSPACE_MAP.md`를 커밋·공유해도 안전합니다.
- `--no-mask-home`은 실제 절대 경로를 남깁니다. 이 경우 `verify`/`doctor`가 경고하고 맵 상단에도 경고 배너가 붙습니다. **`--no-mask-home`으로 만든 파일은 커밋하지 마세요.**
- `verify`는 두 앵커 파일에서 마스킹되지 않은 홈 경로를 능동적으로 찾습니다. 마스킹 ON으로 기록됐는데 개인 경로가 발견되면 **오류**입니다.
- 앵커에 기록되는 프로젝트 경로는 모두 **상대 경로**이며, 절대 경로나 `..`로 프로젝트 밖을 가리키는 경로는 `verify`가 잡아냅니다.
- **100% 로컬**: 네트워크 요청·텔레메트리·계정·API 키·외부 패키지가 전혀 없습니다.
- `.gitignore`는 두 앵커 파일을 **일부러 무시하지 않습니다**(프로젝트와 함께 두는 용도). 대신 가상환경·캐시·로그는 무시합니다.

### `cost-note` 자세히

```bash
python3 path_anchor.py cost-note
python3 path_anchor.py cost-note --sessions 50 --recon-tokens 8000 --price-per-mtok 5
python3 path_anchor.py cost-note --json
```

기본 가정(**예시일 뿐 측정값 아님**): 20세션, 앵커 없을 때 세션당 재탐색 4,000토큰, 앵커 프롬프트 250토큰/세션, 1회 스캔 1,500토큰, 입력 토큰 100만 개당 $3.

```text
| 세션 | 앵커 없음(토큰) | 앵커 사용(토큰) | 절감(토큰) | 절감(USD) |
|---:|---:|---:|---:|---:|
| 1 | 4,000 | 1,750 | 2,250 | $0.0067 |
| 5 | 20,000 | 2,750 | 17,250 | $0.0518 |
| 10 | 40,000 | 4,000 | 36,000 | $0.1080 |
| 20 | 80,000 | 6,500 | 73,500 | $0.2205 |
| 50 | 200,000 | 14,000 | 186,000 | $0.5580 |
| 100 | 400,000 | 26,500 | 373,500 | $1.1205 |
```

20세션 기준, **재탐색 가정만** 바꾼 민감도:

| 시나리오 | 재탐색 토큰/세션 | 손익분기 세션 | 절감(토큰) | 절감(USD) |
|---|---:|---:|---:|---:|
| 작은 프로젝트 | 1,500 | 2 | 23,500 | $0.0705 |
| 중간 | 4,000 | 1 | 73,500 | $0.2205 |
| 큰 프로젝트 | 8,000 | 1 | 153,500 | $0.4605 |

실행할 때마다 같은 한계를 함께 출력합니다: 가정은 측정값이 아님 · 스캔 비용은 1회성 · 작업 폴더 캐시가 있는 도구는 절감이 줄어듦 · 작은 프로젝트는 프롬프트 비용이 재탐색보다 클 수 있음 · USD는 예시 입력 단가이며 캐시 할인·출력 토큰·정액제 미반영.

### 한계

- 폴더/언어/진입점 탐지는 휴리스틱입니다(`package.json` 안전 키 외에는 설정 파일 파싱 없음). `WORKSPACE_MAP.md`를 직접 고치거나(`scan`을 돌리면 덮어씁니다) `path_anchor.py`의 후보 목록을 늘리세요.
- 생성되는 명령은 `path_anchor.py`가 프로젝트 루트에 있다고 가정합니다(빠른 시작 참고).
- Windows 경로 처리(`Scripts/python.exe`, `C:\Users\…` 마스킹, `.cmd` 버전 조회) 코드는 있지만 CI는 Linux에서만 돌았습니다. Windows 동작은 **CI 검증 전**입니다.
- `diff`는 파일 수 변화를 구조 변경으로 치지 않으므로 `--fail-on-drift`는 폴더·진입점·매니페스트·가상환경·패키지 매니저·런타임·git 브랜치·프로젝트 루트 변화에만 반응합니다.
- `verify`/`doctor`는 실행 중인 기계의 런타임 경로와 비교합니다. 스캔한 기계와 다른 기계에서 돌리면 경고가 날 수 있습니다.

### 테스트

```bash
python3 -m unittest discover -s tests -v
# 또는
python3 tests/test_path_anchor.py
```

- **101개 테스트, 외부 패키지 0개**, 약 20초(대부분 CLI 서브프로세스 호출)
- 검증 범위: 스캔 내용(폴더·언어·매니페스트·패키지 매니저·진입점·명령·가상환경·git·도구·개수·결정성·제외·민감 파일 스킵), 홈 마스킹(`/Users`, `/home`, `C:\Users`, 환경 홈, CLI 파일, `--no-mask-home`), `init`/`scan`(`--force`, `--dry-run`, `--json`, `--max-depth`), `verify`(폴더/파일/진입점/매니페스트/가상환경/맵 누락, 깨진 앵커, 스키마 오류, 절대·탈출 경로, 홈 경로 누락, 경고 + `--strict`, 도구 경로 변화, 스크립트 삭제, 루트 이동, JSON), `doctor`(깨끗한 프로젝트, 오래된 앵커, 버전 변화, 깨진 가상환경, PATH 경고, JSON), `prompt`(한/영, `--max-chars` 200/20, 트리밍, `--stats`, 앵커 없음), `cost-note`(계산, 1세션 순손해, 손익분기 없음, 단가 0, 영문, 잘못된 인자), `diff`(변화 없음, 폴더·진입점 추가/삭제, 스크립트, 파일 수만 변화, git 브랜치, 도구 경로, 가상환경 파이썬, 매니페스트, 오류)

### 기술 스택

- **Python 3.9+ 표준 라이브러리만 사용** (`argparse`, `json`, `os`, `platform`, `re`, `shutil`, `subprocess`, `collections`, `datetime`, `pathlib`)
- **저장**: 프로젝트 루트의 일반 텍스트 파일 2개 (`.path-anchor.json`, `WORKSPACE_MAP.md`)
- **테스트**: `unittest`

### 프로젝트 구조

```text
path-anchor-a/                 (GitHub 저장소 이름, 도구 이름: path-anchor-ai)
├── path_anchor.py             # 단일 파일 CLI (표준 라이브러리만)
├── tests/
│   └── test_path_anchor.py    # unittest 테스트 101개
├── README.md                  # 영문 먼저, 그다음 한국어
├── LICENSE                    # MIT
└── .gitignore
```

### 라이선스

[MIT](LICENSE) © path-anchor-ai contributors


---

## 🧰 More tools from @lasesed-hub

무의존성(MIT) AI 생산성 툴 시리즈입니다. 하나가 도움이 됐다면 다른 툴도 둘러보고 ⭐를 눌러 주세요 — 해외 사용자를 위해 모든 README는 영문 + 한국어입니다.

| Repo | What it does |
|---|---|
| [benefit-radar-kr](https://github.com/lasesed-hub/benefit-radar-kr) | Korean birthday perks, welfare programs & free contest deadlines in one PWA — [live demo](https://lasesed-hub.github.io/benefit-radar-kr/) |
| [multi-ai-hub](https://github.com/lasesed-hub/multi-ai-hub) | Quota, task log & prompt handoff hub for ChatGPT / Claude / Gemini / Ollama (CLI + local dashboard) |
| [handoff-at-14](https://github.com/lasesed-hub/handoff-at-14) | Writes a ready-to-paste `HANDOFF.md` when your AI budget hits 14% (Claude Code skill + CLI) |
| [ai-quota-queue](https://github.com/lasesed-hub/ai-quota-queue) | Auto-pause → sequential queue scheduler that stops parallel AI calls from burning quota |
| [thermal-governor-ai](https://github.com/lasesed-hub/thermal-governor-ai) | CPU/GPU thermal guardian: warn → throttle → pause → auto-resume (dry-run by default) |
| [ps-agent-runner](https://github.com/lasesed-hub/ps-agent-runner) | Guarded PowerShell batch runner for isolated environments (dry-run by default) |
| [human-ai-desk](https://github.com/lasesed-hub/human-ai-desk) | Emergency input-lock killswitch + human desk ↔ AI workspace separation launcher & HUD |
| [hallu-guard-testbed](https://github.com/lasesed-hub/hallu-guard-testbed) | Hallucination taxonomy, zero-trust claim verifier, replay detection, rollback & freeze |
| [path-anchor-a](https://github.com/lasesed-hub/path-anchor-a) **(this repo)** | Freezes project paths into `WORKSPACE_MAP.md` once so AI sessions stop hunting folders |

If one of these saves you time, a ⭐ on the repo helps others find it.
