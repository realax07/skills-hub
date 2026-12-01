#!/usr/bin/env python3
"""Контекст разработки проекта: dev-context/ — как собрать, запустить и проверить, как здесь принято писать код, по какому образцу
делать типовые доработки, какие правила не нарушать. Слой читают стоковый openspec-apply-change (через openspec/config.yaml),
роль dev в ai-factory и любой агент по указателю в AGENTS.md; devcheck.py проверяет по нему каждую задачу.

Команды (repo — корень репозитория):
  discover <repo>                 команды из манифестов, Makefile, CI, README → dev-context/dev.json, commands.md
  run <repo> [--kind …] [--id …]  запустить команды и записать результат (проверено / упало / нет инструмента)
  note <repo> <id> "текст"        причина, почему команда не работает или не запускалась (попадёт в pitfalls.md)
  add-cmd <repo> --kind … --cmd … [--cwd …] --source …   команда, которой нет в файлах (сказал человек, нашёл в доке)
  conventions <repo>              свидетельства соглашений кода → conventions.md (правила пишет модель)
  recipes <repo>                  образцы типовых доработок → recipes.md (шаги пишет модель)
  rules <repo>                    превентивные правила: каталог по стеку + принципы ar-rules → rules.md
  config <repo>                   подключить слой к openspec/config.yaml (context и указания для apply)
  link <repo>                     указатель в AGENTS.md
  check <repo>                    проверка слоя

Python 3.9+, только стандартная библиотека.
"""
import argparse
import fnmatch
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import time
from collections import Counter, OrderedDict, defaultdict
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "lib"))
import sa  # noqa: E402
from inventory import CODE_EXT, Inv, read, rel, walk  # noqa: E402

CTX = "dev-context"
SKILL = HERE.parent
FILL = "<!-- заполнить"
REF_RX = re.compile(r"[\w./-]+\.\w{1,6}:\d+")
KIND_ORDER = ["setup", "infra", "install", "build", "typecheck", "lint", "format", "test", "test-e2e", "run", "migrate", "other"]
KIND_RU = {"setup": "подготовка", "infra": "инфраструктура", "install": "зависимости", "build": "сборка", "typecheck": "проверка типов",
           "lint": "линтер", "format": "форматирование", "test": "тесты", "test-e2e": "e2e-тесты", "run": "запуск", "migrate": "миграции",
           "other": "другое"}
DEFAULT_RUN = ("install", "build", "typecheck", "lint", "test")
TIMEOUT = {"install": 900, "build": 900, "test": 900, "test-e2e": 900}
DENY = re.compile(r"\b(?:deploy|publish|release|upload|terraform|kubectl|helm\s+(?:install|upgrade)|ansible|ssh|scp|rsync|sudo|"
                  r"docker\s+(?:push|login)|npm\s+publish|twine|gh\s+release|aws\s|gcloud\s|az\s|heroku|vercel|netlify|fly\s+deploy)\b|"
                  r"rm\s+-rf\s+[/~]|curl[^|]*\|\s*(?:sh|bash)|wget[^|]*\|\s*(?:sh|bash)|--prod\b|\bprod(?:uction)?\b", re.I)
LONG_RUN = re.compile(r"\b(?:start|serve|dev|watch|up)\b(?!.*(?:--once|-d\b|--detach))", re.I)
SECRET_OUT = re.compile(r"(?i)((?:password|passwd|secret|token|api[_-]?key|authorization)\s*[=:]\s*)\S+")
NAME_KIND = [("test-e2e", r"^(?:e2e|test[:_-]?e2e|playwright|cypress)"), ("test", r"^(?:test|tests|test[:_-]\w+|unit|check)$"),
             ("install", r"^(?:install|setup|bootstrap|deps)$"), ("build", r"^(?:build|compile|bundle)$"),
             ("typecheck", r"^(?:typecheck|type-check|tsc|types|mypy)$"), ("lint", r"^(?:lint|lint[:_-]\w+|eslint|flake8|ruff|vet)$"),
             ("format", r"^(?:format|fmt|prettier|black)$"), ("run", r"^(?:start|dev|serve|run)$"),
             ("migrate", r"^(?:migrate|migration|db[:_-]migrate|prisma[:_-]migrate)$")]
CMD_KIND = [("install", r"\b(?:npm\s+(?:ci|install)|pnpm\s+install|yarn\s+install|bun\s+install|pip\s+install|poetry\s+install|uv\s+sync|"
                        r"dotnet\s+restore|go\s+mod\s+download|bundle\s+install|composer\s+install|mvn\s+.*dependency)\b"),
            ("test-e2e", r"\b(?:playwright\s+test|cypress\s+run|test:e2e)\b"),
            ("test", r"\b(?:pytest|unittest|npm\s+test|npm\s+run\s+test|pnpm\s+test|yarn\s+test|jest|vitest|mocha|dotnet\s+test|go\s+test|"
                     r"mvn\s+.*test|gradlew?\s+.*test|cargo\s+test|rspec|phpunit)\b"),
            ("typecheck", r"\b(?:mypy|tsc\b|pyright|npm\s+run\s+typecheck)"),
            ("lint", r"\b(?:ruff|flake8|pylint|eslint|golangci-lint|go\s+vet|dotnet\s+format\s+--verify|rubocop|cargo\s+clippy|npm\s+run\s+lint)\b"),
            ("format", r"\b(?:black|prettier|gofmt|isort|dotnet\s+format(?!\s+--verify))\b"),
            ("build", r"\b(?:npm\s+run\s+build|pnpm\s+build|yarn\s+build|dotnet\s+build|go\s+build|mvn\s+.*package|gradlew?\s+.*build|cargo\s+build|tsc\s+-p)\b"),
            ("migrate", r"\b(?:migrate|alembic\s+upgrade|prisma\s+migrate|dotnet\s+ef\s+database)\b"),
            ("run", r"\b(?:npm\s+start|uvicorn|gunicorn|flask\s+run|dotnet\s+run|go\s+run|node\s+\S+\.js|python3?\s+-m\s+[\w.]*(?:server|main|app|wsgi|asgi|manage\s+runserver)\b|python3?\s+[\w/]*(?:server|main|app|manage)\.py)")]
TOOL_START = re.compile(r"^(?:npm|npx|pnpm|yarn|bun|pip|pip3|python|python3|poetry|uv|make|dotnet|go|cargo|mvn|\./mvnw|gradle|\./gradlew|"
                        r"docker|pytest|node|bundle|rails|rake|php|composer|cp\s+\.env|ruff|mypy|tsc|eslint|alembic|prisma)\b")
ORIGIN_RANK = {"человек": 0, "ci": 1, "манифест": 2, "makefile": 3, "readme": 4, "по стеку": 5}


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def squash(s, n=160):
    s = re.sub(r"\s+", " ", s or "").strip()
    return s if len(s) <= n else s[:n - 1] + "…"


def kind_of_name(name):
    for k, rx in NAME_KIND:
        if re.search(rx, name, re.I):
            return k
    return None


def kind_of_cmd(cmd):
    for k, rx in CMD_KIND:
        if re.search(rx, cmd, re.I):
            return k
    return "other"


class Layer:
    def __init__(self, repo, must=True):
        self.repo = Path(repo).resolve()
        if not self.repo.is_dir():
            sa.die(f"нет папки {self.repo}")
        self.dir = self.repo / CTX
        self.js = self.dir / "dev.json"
        if must and not self.js.is_file():
            sa.die(f"нет {CTX}/dev.json — сначала: devscan.py discover {repo}")
        self.data = json.loads(self.js.read_text(encoding="utf-8")) if self.js.is_file() else None

    def save(self):
        self.dir.mkdir(exist_ok=True)
        self.js.write_text(json.dumps(self.data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    def rel(self, p):
        return rel(self.repo, Path(p))


def git(repo, *args):
    try:
        r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=30)
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


# ---------------------------------------------------------------- запись с сохранением заметок

AUTO_RX = re.compile(r"<!-- sa:auto id=\"(.*?)\" -->\n([\s\S]*?)<!-- sa:auto-end -->")


def auto(key, body):
    return f"<!-- sa:auto id=\"{key}\" -->\n{body.rstrip()}\n<!-- sa:auto-end -->"


def merge_doc(path, head, groups):
    """groups: [(## заголовок, [(### заголовок, key, тело, хвост)])]. Обновляет блоки sa:auto, заметки и хвосты не трогает."""
    fresh = {k: b for _, secs in groups for _, k, b, _ in secs}
    if not path.is_file():
        parts = [head.rstrip(), ""]
        for gh, secs in groups:
            parts += [f"## {gh}", ""]
            for h, k, b, tail in secs:
                parts += [f"### {h}", auto(k, b)] + ([tail] if tail else []) + [""]
            if not secs:
                parts += ["Не найдено.", ""]
        path.write_text("\n".join(parts).rstrip() + "\n", encoding="utf-8")
        return
    text = path.read_text(encoding="utf-8")
    seen = set()

    def rep(m):
        seen.add(m.group(1))
        return auto(m.group(1), fresh.get(m.group(1), "- ⚠ больше не найдено при пересборке — проверь и удали раздел, если не нужен"))
    text = AUTO_RX.sub(rep, text)
    for gh, secs in groups:
        new = [s for s in secs if s[1] not in seen]
        if not new:
            continue
        chunk = "\n".join(f"### {h}\n{auto(k, b)}" + (f"\n{t}" if t else "") + "\n" for h, k, b, t in new)
        m = re.search(rf"^## {re.escape(gh)}\s*$", text, re.M)
        if m:
            nxt = re.compile(r"^## ", re.M).search(text, m.end())
            pos = nxt.start() if nxt else len(text)
            text = text[:pos].rstrip() + "\n\n" + chunk + "\n" + text[pos:]
        else:
            text = text.rstrip() + f"\n\n## {gh}\n\n" + chunk
    path.write_text(text.rstrip() + "\n", encoding="utf-8")


def tmpl(name):
    return (SKILL / "assets" / name).read_text(encoding="utf-8")


# ---------------------------------------------------------------- discover

class Cmds:
    def __init__(self):
        self.items = OrderedDict()

    def add(self, kind, cmd, cwd, source, origin, note=""):
        cmd = cmd.strip()
        if not cmd or len(cmd) > 300:
            return
        cwd = cwd or "."
        key = (re.sub(r"\s+", " ", cmd), cwd)
        x = self.items.get(key)
        if x:
            if source and source not in x["sources"]:
                x["sources"].append(source)
            if ORIGIN_RANK.get(origin, 9) < ORIGIN_RANK.get(x["origin"], 9):
                x["origin"] = origin
            if kind != "other" and x["kind"] == "other":
                x["kind"] = kind
            return
        cid = f"{kind}-{hashlib.sha1((cmd + cwd).encode()).hexdigest()[:6]}"
        self.items[key] = OrderedDict([("id", cid), ("kind", kind), ("cmd", cmd), ("cwd", cwd), ("origin", origin),
                                       ("sources", [source] if source else []), ("note", note), ("status", ""), ("exit", None),
                                       ("duration", None), ("ran_at", ""), ("tail", [])])


def line_no(text, pos):
    return text.count("\n", 0, pos) + 1


def find_up(root, d, names):
    p = (root / d).resolve()
    while True:
        for n in names:
            if (p / n).exists():
                return n
        if p == root or p.parent == p:
            return None
        p = p.parent


def disc_node(root, d, C):
    pj = root / d / "package.json"
    try:
        js = json.loads(read(pj) or "{}")
    except json.JSONDecodeError:
        return
    lock = find_up(root, d, ["pnpm-lock.yaml", "yarn.lock", "bun.lockb", "package-lock.json"])
    pm = {"pnpm-lock.yaml": "pnpm", "yarn.lock": "yarn", "bun.lockb": "bun"}.get(lock, "npm")
    src = f"{rel(root, pj)}:1"
    inst = {"pnpm": "pnpm install --frozen-lockfile", "yarn": "yarn install --frozen-lockfile", "bun": "bun install",
            "npm": "npm ci" if lock == "package-lock.json" else "npm install"}[pm]
    if (root / d / lock).exists() if lock else True:
        C.add("install", inst, d, src, "манифест", "" if lock else "нет lock-файла — версии зависимостей не зафиксированы")
    text = read(pj)
    for name, body in (js.get("scripts") or {}).items():
        k = kind_of_name(name) or kind_of_cmd(str(body))
        m = re.search(rf"\"{re.escape(name)}\"\s*:", text)
        cmd = f"{pm} test" if name == "test" else f"{pm} run {name}"
        C.add(k, cmd, d, f"{rel(root, pj)}:{line_no(text, m.start()) if m else 1}", "манифест", squash(str(body), 120))


def disc_python(root, d, C, files):
    base = root / d
    pp = base / "pyproject.toml"
    ptxt = read(pp) if pp.is_file() else ""
    reqs = sorted(p.name for p in base.glob("requirements*.txt"))
    alltext = ptxt + "\n".join(read(base / r) for r in reqs) + (read(base / "setup.cfg") if (base / "setup.cfg").is_file() else "")
    if not (ptxt or reqs or (base / "setup.py").is_file()):
        return
    py = ".venv/bin/python"
    src = f"{rel(root, pp)}:1" if ptxt else (f"{rel(root, base / reqs[0])}:1" if reqs else f"{rel(root, base / 'setup.py')}:1")
    if "[tool.poetry]" in ptxt:
        C.add("install", "poetry install", d, src, "манифест", "окружение poetry (вне папки проекта, если не virtualenvs.in-project)")
        py = "poetry run python"
    elif (base / "uv.lock").is_file():
        C.add("install", "uv sync", d, f"{rel(root, base / 'uv.lock')}:1", "манифест", "окружение .venv в папке проекта")
        py = "uv run python"
    else:
        parts = ["python3 -m venv .venv"]
        if reqs:
            parts += [f"{py} -m pip install -q -r {r}" for r in reqs if not re.search(r"(?:prod|docs)", r)]
        if ptxt and re.search(r"^\[project\]", ptxt, re.M) and re.search(r"^\[build-system\]", ptxt, re.M):
            extra = next((e for e in ("dev", "test", "tests") if re.search(rf"^\s*{e}\s*=\s*\[", ptxt, re.M)), None)
            parts.append(f"{py} -m pip install -q -e \".[{extra}]\"" if extra else f"{py} -m pip install -q -e .")
        elif (base / "setup.py").is_file():
            parts.append(f"{py} -m pip install -q -e .")
        C.add("install", " && ".join(parts), d, src, "манифест", "окружение .venv в папке проекта")
    tests = [f for f in files if re.search(r"(^|/)test_[^/]+\.py$|_test\.py$", f)]
    if re.search(r"\bpytest\b", alltext) or (base / "pytest.ini").is_file() or (base / "conftest.py").is_file():
        C.add("test", f"{py} -m pytest -q", d, src, "по стеку")
    elif tests:
        tdir = Path(tests[0]).parent.as_posix()
        tdir = tdir[len(d) + 1:] if d not in (".", "") and tdir.startswith(d + "/") else tdir
        C.add("test", f"{py} -m unittest discover -s {tdir or '.'} -t .", d, f"{tests[0]}:1", "по стеку", "pytest не найден — unittest")
    # .venv создаёт сам скилл — линтер не должен его проверять, даже если .gitignore нет
    for tool, kind, cmd in (("ruff", "lint", f"{py} -m ruff check . --extend-exclude .venv"), ("flake8", "lint", f"{py} -m flake8 --extend-exclude .venv"),
                            ("mypy", "typecheck", f"{py} -m mypy . --exclude .venv"), ("black", "format", f"{py} -m black --check . --extend-exclude .venv")):
        if re.search(rf"\b{tool}\b", alltext):
            C.add(kind, cmd, d, src, "по стеку")


def disc_other(root, d, C):
    base = root / d
    sln = sorted(base.glob("*.sln")) + sorted(base.glob("*.slnx"))
    if sln and d in (".", ""):
        s = sln[0].name
        src = f"{rel(root, sln[0])}:1"
        C.add("install", f"dotnet restore {s}", d, src, "по стеку", "пакеты NuGet — в кэш пользователя, вне папки проекта")
        C.add("build", f"dotnet build {s} --no-restore", d, src, "по стеку")
        C.add("test", f"dotnet test {s} --no-build", d, src, "по стеку")
    if (base / "go.mod").is_file():
        src = f"{rel(root, base / 'go.mod')}:1"
        C.add("install", "go mod download", d, src, "по стеку", "модули — в кэш Go, вне папки проекта")
        C.add("build", "go build ./...", d, src, "по стеку")
        C.add("test", "go test ./...", d, src, "по стеку")
        C.add("lint", "go vet ./...", d, src, "по стеку")
    if (base / "pom.xml").is_file():
        mvn = "./mvnw" if (base / "mvnw").is_file() else "mvn"
        src = f"{rel(root, base / 'pom.xml')}:1"
        C.add("build", f"{mvn} -q -DskipTests package", d, src, "по стеку")
        C.add("test", f"{mvn} -q test", d, src, "по стеку")
    for g in ("build.gradle", "build.gradle.kts"):
        if (base / g).is_file():
            gr = "./gradlew" if (base / "gradlew").is_file() else "gradle"
            src = f"{rel(root, base / g)}:1"
            C.add("build", f"{gr} build -x test", d, src, "по стеку")
            C.add("test", f"{gr} test", d, src, "по стеку")
    if (base / "Cargo.toml").is_file():
        src = f"{rel(root, base / 'Cargo.toml')}:1"
        C.add("build", "cargo build", d, src, "по стеку")
        C.add("test", "cargo test", d, src, "по стеку")
        C.add("lint", "cargo clippy", d, src, "по стеку")
    for env in (".env.example", ".env.sample", ".env.template", "env.example"):
        if (base / env).is_file():
            names = re.findall(r"^\s*([A-Z][A-Z0-9_]{2,})\s*=", read(base / env), re.M)
            C.add("setup", f"cp {env} .env", d, f"{rel(root, base / env)}:1", "по стеку",
                  "значения — у человека или из хранилища секретов; имена: " + ", ".join(names[:12]))
            break


def disc_makefile(root, mf, C):
    t = read(mf)
    d = rel(root, mf.parent) or "."
    for m in re.finditer(r"^([A-Za-z][\w.-]*)\s*:(?!=)", t, re.M):
        name = m.group(1)
        if name.startswith(".") or name in ("all", "help", "clean", "default"):
            continue
        k = kind_of_name(name)
        body = re.search(r"\n\t(.+)", t[m.end():m.end() + 400])
        k = k or (kind_of_cmd(body.group(1)) if body else "other")
        C.add(k, f"make {name}", d, f"{rel(root, mf)}:{line_no(t, m.start())}", "makefile", squash(body.group(1), 100) if body else "")


def disc_ci(root, C):
    for f in sorted((root / ".github" / "workflows").glob("*.y*ml")) if (root / ".github" / "workflows").is_dir() else []:
        t = read(f)
        lines = t.split("\n")
        wd = "."
        i = 0
        while i < len(lines):
            ln = lines[i]
            m = re.match(r"^(\s*)(?:-\s+)?working-directory:\s*['\"]?([^'\"\n]+)", ln)
            if m:
                wd = m.group(2).strip()
            m = re.match(r"^(\s*)(?:-\s+)?run:\s*(.*)$", ln)
            if m:
                ind, val = len(m.group(1)), m.group(2).strip()
                body = []
                if val in ("|", ">", "|-", ">-"):
                    j = i + 1
                    while j < len(lines) and (not lines[j].strip() or len(lines[j]) - len(lines[j].lstrip()) > ind):
                        body.append((j + 1, lines[j].strip()))
                        j += 1
                else:
                    body.append((i + 1, val.strip("'\"")))
                look = "\n".join(lines[i:i + 8])
                wdm = re.search(r"working-directory:\s*['\"]?([^'\"\n]+)", look)
                cwd = wdm.group(1).strip() if wdm else "."
                for n, c in body:
                    if not c or c.startswith(("#", "echo", "cd ", "export ", "if ", "fi", "then", "else")) or "${{" in c:
                        continue
                    C.add(kind_of_cmd(c), c, cwd if cwd not in ("${{",) else ".", f"{rel(root, f)}:{n}", "ci")
            i += 1
    gl = root / ".gitlab-ci.yml"
    if gl.is_file():
        t = read(gl)
        for m in re.finditer(r"^\s+-\s+(.+)$", t, re.M):
            c = m.group(1).strip().strip("'\"")
            if TOOL_START.match(c) and "$CI_" not in c and "${" not in c:
                C.add(kind_of_cmd(c), c, ".", f".gitlab-ci.yml:{line_no(t, m.start())}", "ci")


def disc_readme(root, d, C):
    for f in sorted((root / d).glob("README*.md")) + sorted((root / d).glob("CONTRIBUTING*.md")):
        t = read(f)
        for blk in re.finditer(r"```(?:bash|sh|shell|console|zsh|powershell|)?\s*\n([\s\S]*?)```", t):
            start = line_no(t, blk.start(1))
            for k, ln in enumerate(blk.group(1).split("\n")):
                c = re.sub(r"^\s*(?:\$|>|PS>)\s*", "", ln).strip()
                if TOOL_START.match(c) and not c.endswith("\\") and "<" not in c:
                    C.add(kind_of_cmd(c), c, d, f"{rel(root, f)}:{start + k}", "readme")


def disc_compose(root, C):
    for f in sorted(root.glob("docker-compose*.y*ml")) + sorted(root.glob("compose*.y*ml")):
        t = read(f)
        svcs = re.findall(r"^  ([\w.-]+):\s*\n(?:    .*\n)*?    image:\s*['\"]?([^\s'\"]+)", t, re.M)
        infra = [s for s, img in svcs if re.search(r"postgres|mysql|mariadb|mongo|redis|rabbitmq|kafka|elasticsearch|minio|mssql|nats", img, re.I)]
        if infra:
            C.add("infra", f"docker compose -f {f.name} up -d {' '.join(infra)}", ".", f"{f.name}:1", "по стеку",
                  "базы и брокеры для тестов и запуска; поднимаются локально, без прода")


def cmd_discover(a):
    L = Layer(a.repo, must=False)
    root = L.repo
    print("Опись репозитория…", flush=True)
    inv = Inv(root).run().result()
    files = [rel(root, p) for p in walk(root) if p.suffix.lower() in CODE_EXT]
    pkgs = [pk["dir"] for pk in inv.get("stack", [])] or ["."]
    if "." not in pkgs:
        pkgs = ["."] + pkgs
    C = Cmds()
    disc_ci(root, C)
    for d in pkgs:
        if (root / d / "package.json").is_file():
            disc_node(root, d, C)
        mine = [f for f in files if d in (".", "") or f.startswith(d + "/")]
        disc_python(root, d, C, mine)
        disc_other(root, d, C)
        disc_readme(root, d, C)
        if (root / d / "Makefile").is_file():
            disc_makefile(root, root / d / "Makefile", C)
    disc_compose(root, C)
    old = {(c["cmd"], c["cwd"]): c for c in (L.data or {}).get("commands", [])}
    cmds = []
    for c in C.items.values():
        o = old.get((c["cmd"], c["cwd"]))
        if o:   # результаты прошлых запусков и заметки сохраняются
            for k in ("status", "exit", "duration", "ran_at", "tail"):
                c[k] = o.get(k, c[k])
            if o.get("note") and o.get("note_by") == "модель":
                c["note"], c["note_by"] = o["note"], "модель"
        cmds.append(c)
    for o in (L.data or {}).get("commands", []):
        if o.get("origin") == "человек" and (o["cmd"], o["cwd"]) not in C.items:
            cmds.append(o)
    cmds.sort(key=lambda c: (c["cwd"] != ".", c["cwd"], KIND_ORDER.index(c["kind"]) if c["kind"] in KIND_ORDER else 99, ORIGIN_RANK.get(c["origin"], 9)))
    langs = Counter()
    for f in files:
        langs[Path(f).suffix.lower().lstrip(".")] += 1
    L.data = OrderedDict([("version", 1), ("discovered", now()), ("head", git(root, "rev-parse", "HEAD")),
                          ("stack", [OrderedDict([("dir", pk["dir"]), ("name", pk.get("name", "")), ("frameworks", pk.get("frameworks", []))])
                                     for pk in inv.get("stack", [])]),
                          ("langs", dict(langs.most_common())), ("commands", cmds),
                          ("conventions", (L.data or {}).get("conventions", {})), ("recipes", (L.data or {}).get("recipes", [])),
                          ("rules", (L.data or {}).get("rules", {}))])
    L.dir.mkdir(exist_ok=True)
    L.save()
    write_commands(L)
    if not (L.dir / "GUIDE.md").is_file():
        (L.dir / "GUIDE.md").write_text(tmpl("GUIDE.md"), encoding="utf-8")
    by = Counter(c["kind"] for c in cmds)
    print(f"✓ {CTX}/dev.json, commands.md: команд {len(cmds)} — " + ", ".join(f"{KIND_RU.get(k, k)} {v}" for k, v in by.items()))
    compiled = bool(set(langs) & {"cs", "go", "java", "kt", "rs", "scala", "swift"}) or (root / "tsconfig.json").is_file()
    miss = [k for k in ("install", "build", "test") if not by.get(k) and (k != "build" or compiled)]
    if miss:
        print("  ! не найдено: " + ", ".join(KIND_RU[k] for k in miss) + " — поищи в документации или спроси; найдёшь — add-cmd")
    print(f"Дальше: devscan.py run {a.repo} (зависимости → сборка → линтер → тесты), затем conventions, recipes, rules")
    return 0


def cmd_add_cmd(a):
    L = Layer(a.repo)
    if a.kind not in KIND_ORDER:
        sa.die("--kind: " + " | ".join(KIND_ORDER))
    if not a.source:
        sa.die("--source — откуда команда: файл:строка, «человек», ссылка на доку")
    cid = f"{a.kind}-{hashlib.sha1((a.cmd + (a.cwd or '.')).encode()).hexdigest()[:6]}"
    L.data["commands"].append(OrderedDict([("id", cid), ("kind", a.kind), ("cmd", a.cmd), ("cwd", a.cwd or "."), ("origin", "человек"),
                                           ("sources", [a.source]), ("note", ""), ("status", ""), ("exit", None), ("duration", None),
                                           ("ran_at", ""), ("tail", [])]))
    L.save()
    write_commands(L)
    print(f"✓ {cid}: {a.cmd}")
    return 0


# ---------------------------------------------------------------- run

def run_one(L, c, a, failed_install):
    if DENY.search(c["cmd"]):
        c.update(status="denied", note=c.get("note") or "в запретном списке (выкатка, публикация, прод) — скилл такое не запускает")
        print(f"  ⊘ {c['id']} {c['cmd']} — запрещено запускать")
        return c["status"]
    if c["kind"] == "run" or (LONG_RUN.search(c["cmd"]) and c["kind"] in ("run", "other")):
        c.update(status="skipped", note=c.get("note") or "долгоживущий процесс — не запускается при проверке слоя")
        print(f"  · {c['id']} {c['cmd']} — запуск сервера пропущен")
        return c["status"]
    after_failed = c["cwd"] in failed_install and c["kind"] != "install"
    cwd = (L.repo / c["cwd"]).resolve()
    if not cwd.is_dir() or (L.repo not in cwd.parents and cwd != L.repo):
        c.update(status="failed", note=f"нет папки {c['cwd']}")
        return c["status"]
    to = a.timeout or TIMEOUT.get(c["kind"], 600)
    print(f"  ▶ {c['id']} [{c['cwd']}] {c['cmd']} (до {to} с)…", flush=True)
    t0 = time.time()
    env = dict(os.environ, CI="1", NO_COLOR="1", FORCE_COLOR="0", PIP_DISABLE_PIP_VERSION_CHECK="1")
    try:
        r = subprocess.run(c["cmd"], shell=True, cwd=cwd, capture_output=True, text=True, timeout=to, env=env, stdin=subprocess.DEVNULL)
        out, rc = (r.stdout or "") + (r.stderr or ""), r.returncode
        st = "ok" if rc == 0 else ("missing" if rc == 127 or re.search(r"command not found|not recognized as|No module named [\w.'\"]+$|No such file or directory: '?\w+'?$", out[-400:], re.M) else "failed")
    except subprocess.TimeoutExpired as e:
        out, rc, st = ((e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")), None, "timeout"
    out = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", out)
    tail = [SECRET_OUT.sub(r"\1***", ln)[:200] for ln in out.strip().split("\n")[-25:]]
    c.update(status=st, exit=rc, duration=round(time.time() - t0, 1), ran_at=now(), tail=tail)
    if c["kind"] == "install":
        (failed_install.add if st != "ok" else failed_install.discard)(c["cwd"])
    mark = {"ok": "✓", "failed": "✗", "missing": "✗", "timeout": "⏱"}[st]
    if st != "ok" and after_failed:
        c["note"] = c.get("note") or "зависимости в этой папке не установились — возможно, причина в этом"
    print(f"    {mark} {st} за {c['duration']} с" + (f" (код {rc})" if rc not in (0, None) else "") + ("" if st == "ok" else ": " + squash(tail[-1] if tail else "", 140)))
    return c["status"]


def cmd_run(a):
    L = Layer(a.repo)
    kinds = [k.strip() for k in (a.kind or ",".join(DEFAULT_RUN)).split(",") if k.strip()]
    ids = set(a.id or [])
    sel = [c for c in L.data["commands"] if (c["id"] in ids) if ids] or \
          [c for c in L.data["commands"] if c["kind"] in kinds and not ids]
    if a.origin:
        sel = [c for c in sel if c["origin"] in a.origin.split(",")]
    sel.sort(key=lambda c: (c["cwd"], KIND_ORDER.index(c["kind"]) if c["kind"] in KIND_ORDER else 99))
    # по видам в каждой папке: сначала лучшая по источнику (CI надёжнее README); упала — следующая того же вида (--all — все)
    groups = OrderedDict()
    for c in sel:
        groups.setdefault((c["cwd"], c["kind"]), []).append(c)
    for g in groups.values():
        g.sort(key=lambda c: ORIGIN_RANK.get(c["origin"], 9))
    failed_install = set()
    for key in sorted(groups, key=lambda k: (k[0], KIND_ORDER.index(k[1]) if k[1] in KIND_ORDER else 99)):
        for c in groups[key]:
            if run_one(L, c, a, failed_install) == "ok" and not a.all and not ids:
                break
    sel = [c for g in groups.values() for c in g]
    L.data["ran"] = now()
    L.data["head"] = git(L.repo, "rev-parse", "HEAD")
    L.save()
    write_commands(L)
    bad = [c for c in sel if c["status"] in ("failed", "missing", "timeout")]
    print(f"✓ {CTX}/commands.md: запущено {sum(1 for c in sel if c['ran_at'])}, работает {sum(1 for c in sel if c['status'] == 'ok')}, "
          f"не работает {len(bad)}")
    if bad:
        print("Дальше: по каждой нерабочей — разбери вывод (commands.md), попробуй исправить окружение (нет .env, не поднята база, "
              "нужна другая версия) и перезапусти: devscan.py run … --id <id>; не выходит — devscan.py note … <id> \"почему\"")
    return 0


def cmd_note(a):
    L = Layer(a.repo)
    c = next((x for x in L.data["commands"] if x["id"] == a.id), None)
    if not c:
        sa.die(f"нет команды {a.id}; есть: " + ", ".join(x["id"] for x in L.data["commands"][:30]))
    if len(a.text.strip()) < 15:
        sa.die("заметка — одной конкретной фразой: что не так и что нужно (например «нужен PostgreSQL на 5432: docker compose up -d db»)")
    c["note"], c["note_by"] = a.text.strip(), "модель"
    L.save()
    write_commands(L)
    print(f"✓ {a.id}: заметка записана (попадёт в pitfalls.md)")
    return 0


STATUS_RU = {"ok": "✓ работает", "failed": "✗ упала", "missing": "✗ нет инструмента", "timeout": "⏱ не уложилась во время",
             "denied": "⊘ не запускается (запретный список)", "skipped": "· пропущена", "": "? не проверена"}


def write_commands(L):
    by = defaultdict(list)
    for c in L.data["commands"]:
        by[c["cwd"]].append(c)
    groups = []
    for cwd, cs in by.items():
        secs = []
        for c in cs:
            body = [f"- Команда: `{c['cmd']}`" + (f" (из папки `{cwd}`)" if cwd != "." else ""),
                    f"- Вид: {KIND_RU.get(c['kind'], c['kind'])}; откуда: {c['origin']} — " + ", ".join(c["sources"][:3]),
                    f"- Проверка: {STATUS_RU.get(c['status'], c['status'])}" + (f", {c['ran_at']}, {c['duration']} с" if c.get("ran_at") else "")]
            if c.get("note"):
                body.append(f"- Заметка: {c['note']}")
            if c["status"] not in ("ok", "", "skipped", "denied") and c.get("tail"):
                body.append("- Конец вывода:\n```\n" + "\n".join(c["tail"][-12:]) + "\n```")
            secs.append((f"`{c['id']}` {KIND_RU.get(c['kind'], c['kind'])}: {squash(c['cmd'], 70)}", f"cmd:{c['id']}", "\n".join(body), ""))
        groups.append((f"Папка `{cwd}`", secs))
    best = pick_best(L.data["commands"])
    rows = ["| Папка | Что | Команда | Проверка |", "|---|---|---|---|"]
    for (cwd, k), c in sorted(best.items(), key=lambda x: (x[0][0], KIND_ORDER.index(x[0][1]) if x[0][1] in KIND_ORDER else 99)):
        rows.append(f"| `{cwd}` | {KIND_RU.get(k, k)} | `{c['cmd']}` | {STATUS_RU.get(c['status'], c['status'])} |")
    merge_doc(L.dir / "commands.md", tmpl("commands.head.md"),
              [("Основные", [("Лучшая команда каждого вида", "summary", "\n".join(rows), "")])] + groups)
    write_pitfalls(L)


def pick_best(cmds):
    """лучшая команда каждого вида в каждой папке: работающая, затем по надёжности источника"""
    best = {}
    for c in cmds:
        k = (c["cwd"], c["kind"])
        score = (0 if c["status"] == "ok" else 1 if c["status"] in ("", "skipped") else 2, ORIGIN_RANK.get(c["origin"], 9))
        if k not in best or score < best[k][0]:
            best[k] = (score, c)
    return {k: v[1] for k, v in best.items()}


def write_pitfalls(L):
    items = []
    for c in L.data["commands"]:
        if c["status"] in ("failed", "missing", "timeout") or (c.get("note_by") == "модель" and c.get("note")):
            items.append(f"- `{c['cmd']}` ({c['cwd']}): {STATUS_RU.get(c['status'], c['status'])}" + (f" — {c['note']}" if c.get("note") else
                                                                                                    " — причина не записана (devscan.py note)"))
        elif c["kind"] == "setup" and c.get("note"):
            items.append(f"- Перед запуском: `{c['cmd']}` ({c['cwd']}) — {c['note']}")
    merge_doc(L.dir / "pitfalls.md", tmpl("pitfalls.head.md"),
              [("Команды", [("Что не работает и почему", "pitfalls:commands", "\n".join(items) or "- все проверенные команды работают", "")])])


# ---------------------------------------------------------------- conventions

def code_files(root):
    out = []
    for p in walk(root):
        if p.suffix.lower() in CODE_EXT:
            r = rel(root, p)
            if not r.startswith((CTX + "/", "system-context/", "openspec/", "test-cases/", "design-context/")):
                out.append((r, p))
    return out


TEST_RX = Inv.TEST_PATH
EVIDENCE = OrderedDict([
    ("Ошибки", [("свои классы ошибок", r"\bclass\s+(\w*(?:Error|Exception))\b"),
                ("HTTP-ошибки", r"HTTPException\(|res\.status\(\s*[45]\d\d|\breturn\s+(?:BadRequest|NotFound|Conflict|Problem)\(|Results\.(?:Problem|BadRequest|NotFound|Conflict)|ResponseStatusException|c\.(?:JSON|AbortWithStatus)\w*\(\s*http\.Status[45]"),
                ("общий обработчик", r"exception_handler|@app\.errorhandler|app\.use\(\s*\(\s*err|UseExceptionHandler|IExceptionHandler|@ControllerAdvice|ProblemDetails"),
                ("Result/Either", r"\bResult<|\bEither<|\bOk\(|\bErr\(")]),
    ("Логирование", [("logging (Python)", r"logging\.getLogger|logger\s*=\s*logging"), ("structlog/loguru", r"structlog|from loguru|loguru\.logger"),
                     ("winston/pino", r"winston|pino\("), ("ILogger (.NET)", r"ILogger<"), ("slf4j/log4j", r"LoggerFactory\.getLogger|@Slf4j"),
                     ("slog/zap/logrus", r"slog\.|zap\.|logrus\."), ("console/print", r"console\.(?:log|error)\(|^\s*print\(")]),
    ("Настройки", [("переменные окружения", r"os\.environ|os\.getenv|process\.env|Environment\.GetEnvironmentVariable|os\.Getenv|System\.getenv"),
                   ("класс настроек", r"BaseSettings|IOptions<|@ConfigurationProperties|config\.get\(|viper\.|zod.*env|envalid"),
                   ("IConfiguration", r"IConfiguration\b|builder\.Configuration")]),
    ("Внедрение зависимостей", [("FastAPI Depends", r"Depends\("), ("контейнер .NET", r"\.Add(?:Scoped|Singleton|Transient)\b"),
                                ("Nest/Angular", r"@Injectable\("), ("Spring", r"@Autowired|@Service\b|@Component\b"),
                                ("конструктор", r"constructor\(\s*(?:private|readonly)")]),
    ("Проверка входа", [("pydantic", r"BaseModel\)|Field\(|field_validator|@validator"), ("zod/joi/yup", r"z\.object\(|Joi\.object|yup\.object"),
                        ("class-validator", r"@Is[A-Z]\w+\(|ValidationPipe"), ("FluentValidation/атрибуты", r"AbstractValidator<|\[Required\]|\[MaxLength"),
                        ("Bean Validation", r"@Valid\b|@NotNull|@NotBlank"), ("вручную", r"if\s*\(?\s*!?\s*(?:req\.body|body|payload|data)\.\w+")]),
    ("Доступ", [("декораторы и атрибуты", r"\[Authorize|@login_required|@PreAuthorize|@UseGuards|RequireAuthorization|Depends\(\s*\w*(?:user|auth)"),
                ("middleware", r"app\.use\(\s*\w*[Aa]uth|requireAuth|authenticate\w*\(|isAuthenticated"),
                ("роли", r"\brole\b|\bRoles?\b|hasRole|requireRole")]),
    ("Данные", [("Prisma", r"prisma\.\w+\.(?:find|create|update|delete|upsert)"), ("SQLAlchemy", r"session\.(?:query|add|execute|commit)|select\("),
                ("EF Core", r"DbContext|\.SaveChanges"), ("Django ORM", r"\.objects\.(?:filter|get|create)"), ("TypeORM/Sequelize/Mongoose", r"getRepository|\.findOne\(|mongoose\.model|sequelize"),
                ("сырой SQL", r"\b(?:SELECT|INSERT|UPDATE|DELETE)\s+.*\b(?:FROM|INTO|SET)\b")]),
    ("Асинхронность", [("async/await", r"\basync\s+(?:def|function)|\bawait\b"), ("очереди и задачи", r"@(?:shared_)?task\b|\.delay\(|Queue\(|BackgroundService|@Scheduled")]),
])
TEST_EVIDENCE = [("pytest", r"^\s*def test_|@pytest\.|import pytest"), ("unittest", r"unittest\.TestCase|import unittest"),
                 ("jest/vitest", r"\b(?:describe|it|test)\(\s*['\"`]|from ['\"]vitest['\"]"), ("xUnit/NUnit", r"\[(?:Fact|Theory|Test|TestCase)\]"),
                 ("go test", r"func Test\w+\(t \*testing\.T\)"), ("JUnit", r"@Test\b"),
                 ("моки", r"unittest\.mock|MagicMock|jest\.mock|vi\.mock|Moq|Mock<|mockito|monkeypatch"),
                 ("фикстуры", r"@pytest\.fixture|beforeEach\(|setUp\(|\[SetUp\]|@BeforeEach")]
STYLE_FILES = [".editorconfig", ".prettierrc", ".prettierrc.json", ".eslintrc", ".eslintrc.js", ".eslintrc.json", "eslint.config.js",
               "eslint.config.mjs", "ruff.toml", ".ruff.toml", "setup.cfg", ".flake8", "mypy.ini", ".golangci.yml", "stylecop.json",
               "Directory.Build.props", ".rubocop.yml", "tsconfig.json", "biome.json"]
LAYERS = re.compile(r"^(?:controllers?|handlers?|routes?|routers?|api|apis|endpoints|services?|repositor(?:y|ies)|models?|entities|domain|dto|dtos|"
                    r"schemas?|infrastructure|application|components|pages|views|hooks|stores?|utils?|helpers|lib|middlewares?|jobs|workers|"
                    r"consumers|events|commands|queries|migrations|integrations|clients|adapters|features|modules|core|common|shared)$", re.I)


def name_style(stem):
    if re.fullmatch(r"[a-z0-9]+(?:_[a-z0-9]+)+", stem):
        return "snake_case"
    if re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)+", stem):
        return "kebab-case"
    if re.fullmatch(r"[A-Z][a-zA-Z0-9]+", stem) and re.search(r"[a-z][A-Z]", stem):
        return "PascalCase"
    if re.fullmatch(r"[a-z]+[A-Z][a-zA-Z0-9]*", stem):
        return "camelCase"
    return None


def cmd_conventions(a):
    L = Layer(a.repo)
    root = L.repo
    files = code_files(root)
    src = [(r, p) for r, p in files if not TEST_RX.search(r)]
    tests = [(r, p) for r, p in files if TEST_RX.search(r)]
    texts = {r: read(p) for r, p in files}
    groups = []
    # структура
    dirs = Counter()
    layer_seen = defaultdict(list)
    for r, _ in src:
        parts = r.split("/")[:-1]
        if parts:
            dirs["/".join(parts[:2])] += 1
        for seg in parts:
            if LAYERS.match(seg):
                layer_seen[seg.lower()].append(r)
    styles = defaultdict(Counter)
    for r, _ in src:
        s = name_style(Path(r).stem)
        if s:
            styles[Path(r).suffix.lower()][s] += 1
    st_body = ["- Папки с кодом (файлов): " + ", ".join(f"`{d}` {n}" for d, n in dirs.most_common(10))]
    if layer_seen:
        st_body.append("- Слои по именам папок: " + ", ".join(f"`{k}` ({len(v)}, напр. {v[0]})" for k, v in
                                                               sorted(layer_seen.items(), key=lambda x: -len(x[1]))[:10]))
    st_body.append("- Имена файлов: " + "; ".join(f"{ext} — " + ", ".join(f"{s} {n}" for s, n in c.most_common(2)) for ext, c in styles.items()) if styles else
                   "- Имена файлов: стиль не определён")
    style = [f for f in STYLE_FILES if (root / f).is_file()]
    st_body.append("- Настройки стиля в репозитории: " + (", ".join(f"`{f}`" for f in style) if style else "нет (линтер и форматтер не настроены)"))
    groups.append(("Структура и имена", [("Где что лежит и как названо", "conv:structure", "\n".join(st_body),
                                          f"- **Правило:** {FILL}: куда класть новый вход, логику, доступ к данным, модель; как называть файлы и классы — по образцу путь:строка -->")]))
    secs = []
    for area, pats in EVIDENCE.items():
        body, any_hit = [], False
        for label, rx in pats:
            crx = re.compile(rx, re.M)
            hits = []
            for r, _ in src:
                for m in crx.finditer(texts[r]):
                    hits.append(f"{r}:{line_no(texts[r], m.start())}")
            if hits:
                any_hit = True
                nfiles = len({h.rsplit(':', 1)[0] for h in hits})
                body.append(f"- {label}: {len(hits)} мест в {nfiles} файлах — " + ", ".join(hits[:4]))
        if not any_hit:
            body.append("- явных шаблонов не найдено")
        secs.append((area, f"conv:{area}", "\n".join(body),
                     f"- **Правило:** {FILL}: как принято в проекте одной строкой со ссылкой на образец путь:строка; два способа — «два способа: …; новый код — как …» -->"))
    groups.append(("Как принято писать код", secs))
    tb = []
    for label, rx in TEST_EVIDENCE:
        crx = re.compile(rx, re.M)
        hits = [f"{r}:{line_no(texts[r], m.start())}" for r, _ in tests for m in [crx.search(texts[r])] if m]
        if hits:
            tb.append(f"- {label}: {len(hits)} файлов — " + ", ".join(hits[:4]))
    tdirs = Counter(r.split("/")[0] if "/" in r else "." for r, _ in tests)
    tb.append(f"- Файлов тестов: {len(tests)}; где: " + ", ".join(f"`{d}` {n}" for d, n in tdirs.most_common(5)) if tests else "- Тестов не найдено")
    tnames = Counter(re.sub(r"[A-Za-z0-9]+", "x", Path(r).name) for r, _ in tests)
    if tnames:
        tb.append("- Имена файлов тестов: " + ", ".join(f"`{n}` {c}" for n, c in tnames.most_common(3)))
    groups.append(("Тесты", [("Как пишут тесты", "conv:tests", "\n".join(tb),
                              f"- **Правило:** {FILL}: где лежит тест к коду, как назван, чем пишется, как подменяют внешние вызовы и базу — по образцу путь:строка -->")]))
    merge_doc(L.dir / "conventions.md", tmpl("conventions.head.md"), groups)
    L.data["conventions"] = {"built": now(), "files": len(src), "tests": len(tests)}
    L.save()
    n = (L.dir / "conventions.md").read_text(encoding="utf-8").count(FILL)
    print(f"✓ {CTX}/conventions.md: разделов {sum(len(s) for _, s in groups)}, файлов кода {len(src)}, тестов {len(tests)}; мест «заполнить» {n}")
    print("Дальше: по каждому разделу открой 2–3 образца из списка и запиши правило одной строкой со ссылкой (SKILL.md, шаг 5)")
    return 0


# ---------------------------------------------------------------- recipes

def pick(seq, key=None):
    """типичный образец: из самой населённой папки, средний по размеру"""
    if not seq:
        return None
    by = defaultdict(list)
    for x in seq:
        by[str(Path(x["file"]).parent)].append(x)
    biggest = max(by.values(), key=len)
    return biggest[len(biggest) // 2]


def cmd_recipes(a):
    L = Layer(a.repo)
    root = L.repo
    inv = Inv(root).run().result()
    entries = [e for e in inv.get("entries", []) if not TEST_RX.search(e["file"])]
    tests = [t for t in inv.get("tests", []) if t.get("kind") != "e2e"] or inv.get("tests", [])
    texts = {}

    def tx(f):
        if f not in texts:
            texts[f] = read(root / f)
        return texts[f]
    recipes = []

    def test_for(needle):
        for t in inv.get("tests", []):
            if needle and needle in tx(t["file"]):
                return t["file"]
        return None
    best = pick_best(L.data["commands"])
    test_cmds = [c for (cwd, k), c in best.items() if k == "test"]
    tcmd = f"`{test_cmds[0]['cmd']}`" + (f" из `{test_cmds[0]['cwd']}`" if test_cmds and test_cmds[0]["cwd"] != "." else "") if test_cmds else "команда тестов не найдена (commands.md)"
    http = [e for e in entries if e["kind"] == "http"]
    if http:
        hows = Counter(e["how"] for e in http).most_common(1)[0][0]
        e = pick([x for x in http if x["how"] == hows])
        path = e["name"].split(" ", 1)[-1]
        seg = [s for s in path.strip("/").split("/") if s and "{" not in s and ":" not in s]
        t = test_for("/" + "/".join(seg[:2])) if seg else None
        recipes.append(("Добавить HTTP-вход", "recipe:http",
                        [f"- Образец входа: `{e['name']}` — {e['file']}:{e['line']} ({hows})",
                         f"- Входов этого вида: {sum(1 for x in http if x['how'] == hows)}; соседние в том же файле — {sum(1 for x in http if x['file'] == e['file'])}",
                         f"- Тест к образцу: {t}" if t else "- Тест к образцу: не найден по пути — поищи тест маршрута",
                         f"- Проверка: {tcmd}"]))
    ents = inv.get("entities", [])
    if ents:
        en = ents[len(ents) // 2]
        mig = inv.get("migrations", [])
        recipes.append(("Добавить поле в сущность", "recipe:field",
                        [f"- Образец сущности: `{en['name']}` — {en['file']}:{en['line']} ({en['how']})",
                         "- Миграции: " + (", ".join(f"{m if isinstance(m, str) else m.get('dir', m)}" for m in mig[:3]) if mig else "папка миграций не найдена — схема создаётся кодом или вручную"),
                         "- Где ещё поле теряется молча (создание, копии в DTO, засев): слой sa-scan, system-context/data.md — если есть",
                         f"- Проверка: {tcmd}"]))
    cons = [e for e in entries if e["kind"] == "consumer" and "internal" not in e.get("tags", [])]
    if cons:
        e = pick(cons)
        recipes.append(("Добавить подписчика на событие или задачу очереди", "recipe:consumer",
                        [f"- Образец: `{e['name']}` — {e['file']}:{e['line']} ({e['how']})",
                         f"- Тест к образцу: {test_for(Path(e['file']).stem) or 'не найден'}", f"- Проверка: {tcmd}"]))
    sch = [e for e in entries if e["kind"] == "schedule"]
    if sch:
        e = pick(sch)
        recipes.append(("Добавить задачу по расписанию", "recipe:schedule", [f"- Образец: `{e['name']}` — {e['file']}:{e['line']}", f"- Проверка: {tcmd}"]))
    ui = [e for e in entries if e["kind"] == "ui"]
    if ui:
        e = pick(ui)
        recipes.append(("Добавить страницу интерфейса", "recipe:ui",
                        [f"- Образец: `{e['name']}` — {e['file']}:{e['line']}", "- Вид страницы — по design-context/ (wd-fit), если он есть", f"- Проверка: {tcmd}"]))
    outs = inv.get("outbound", {}).get("calls", [])
    outs = [o for o in outs if not TEST_RX.search(o["file"])]
    if outs:
        o = outs[len(outs) // 2]
        recipes.append(("Добавить вызов внешнего сервиса", "recipe:outbound",
                        [f"- Образец клиента: {o['file']}:{o['line']} `{squash(o['code'], 90)}`",
                         "- Таймаут, повтор, адрес из настроек — как в образце (rules.md: CC-03, принципы ar-rules)", f"- Проверка: {tcmd}"]))
    if tests:
        t = tests[len(tests) // 2]
        recipes.append(("Добавить тест", "recipe:test", [f"- Образец: {t['file']} ({t.get('kind', '')}, тестов в файле {t.get('count', '?')})",
                                                         f"- Запуск: {tcmd}"]))
    secs = [(h, k, "\n".join(b), f"- **Шаги:** {FILL}: 3–7 шагов по образцу — какие файлы создать или поправить (путь), где зарегистрировать, "
                                 f"какой тест добавить; сверь с образцом путь:строка -->") for h, k, b in recipes]
    merge_doc(L.dir / "recipes.md", tmpl("recipes.head.md"), [("Типовые доработки", secs)])
    L.data["recipes"] = [k for _, k, _ in recipes]
    L.save()
    print(f"✓ {CTX}/recipes.md: рецептов {len(recipes)} ({', '.join(h for h, _, _ in recipes) or '—'})")
    print("Дальше: открой образец каждого рецепта и запиши шаги (SKILL.md, шаг 6)")
    return 0


# ---------------------------------------------------------------- rules

def catalog():
    return json.loads((SKILL / "assets" / "rules-catalog.json").read_text(encoding="utf-8"))["rules"]


def cmd_rules(a):
    L = Layer(a.repo)
    langs = set(L.data.get("langs", {}))
    rules = [r for r in catalog() if r["langs"] == "*" or set(r["langs"].split(",")) & langs]
    body = []
    for r in rules:
        how = (f"вопрос на ревью: «{r['review']}»" if r.get("severity") == "review" else
               "devcheck.py — по добавленным строкам" + (" (ошибка)" if r.get("severity") == "error" else " (предупреждение)"))
        body.append(f"#### {r['id']}. {r['title']}\n- **Правило:** {r['rule']}\n- **Почему:** {r['why']}\n- **Как проверить:** {how}")
    pj = L.repo / "system-context" / "principles.json"
    pr = json.loads(pj.read_text(encoding="utf-8")).get("principles", []) if pj.is_file() else None
    pbody = ("\n".join(f"- {p['id']}. {p['title']} — {p['rule']}" + (f" Нарушается здесь сейчас: {'; '.join(p['violations_here'][:2])}." if p.get("violations_here") else "")
                       for p in pr) + "\n- Полный текст, исключения и проверки — system-context/principles.md") if pr else \
        "- принципов ar-rules нет (system-context/principles.json) — правила компании собирает скилл ar-rules"
    merge_doc(L.dir / "rules.md", tmpl("rules.head.md"),
              [("Превентивные правила", [("Безопасность и чистый код (каталог по стеку)", "rules:catalog", "\n\n".join(body), "")]),
               ("Принципы архитектуры", [("Из ar-rules", "rules:principles", pbody, "")])])
    L.data["rules"] = {"catalog": [r["id"] for r in rules], "principles": len(pr) if pr else 0}
    L.save()
    print(f"✓ {CTX}/rules.md: правил каталога {len(rules)} (для {', '.join(sorted(langs)[:8])}), принципов ar-rules {len(pr) if pr else 0}")
    print("Правила проекта (то, что видно в коде и не покрыто каталогом) — допиши в rules.md, раздел «Правила проекта», со ссылкой путь:строка")
    return 0


# ---------------------------------------------------------------- config / link / check

GUIDANCE = [
    "Перед задачами открой dev-context/GUIDE.md: команды сборки и тестов (commands.md), как принято писать код (conventions.md), "
    "образцы типовых доработок (recipes.md), правила (rules.md).",
    "Новый код — по образцу из dev-context/recipes.md и соглашениям conventions.md; не изобретай второй способ того, что в проекте уже делается.",
    "После каждой задачи: python3 dev-context/tools/devcheck.py . --change <id> --task <N.N> — задача готова, только когда отчёт без ✗; "
    "в отчёте задачи — команда и её результат, а не «должно работать».",
    "Архивацию (openspec archive) не запускай сам: её делает человек после ревью — в отчёте предложи команду.",
]
CFG_START, CFG_END = "# dev-scan:start", "# dev-scan:end"


def cmd_config(a):
    L = Layer(a.repo)
    cfg = L.repo / "openspec" / "config.yaml"
    if not cfg.is_file():
        print("· openspec/config.yaml нет — указания попадут только в AGENTS.md (devscan.py link)")
        return 0
    vendor_devcheck(L)
    items = list(GUIDANCE)
    text = cfg.read_text(encoding="utf-8")
    text = re.sub(r"^\s+- .*# dev-scan\s*$\n?", "", text, flags=re.M)   # прежние указания dev-scan
    lines = text.split("\n")
    add = [f"      - {json.dumps(x, ensure_ascii=False)}  # dev-scan" for x in items]
    at = None
    in_ops = op = None
    for k, ln in enumerate(lines):
        if re.match(r"^operations:\s*$", ln):
            in_ops = True
            continue
        if in_ops and re.match(r"^\S", ln):
            in_ops = False
        if in_ops:
            m = re.match(r"^  (\w+):\s*$", ln)
            if m:
                op = m.group(1)
            if op == "apply" and re.match(r"^    guidance:\s*$", ln):
                end = k + 1
                while end < len(lines) and lines[end].startswith("      "):
                    end += 1
                at = end
    if at is not None:
        lines[at:at] = add
        text = "\n".join(lines)
    elif re.search(r"^operations:\s*$", text, re.M):
        text = re.sub(r"^operations:\s*$", "operations:\n  apply:\n    guidance:\n" + "\n".join(add), text, count=1, flags=re.M)
    else:
        text = text.rstrip("\n") + "\n\n" + "operations:\n  apply:\n    guidance:\n" + "\n".join(add) + "\n"
    m = re.search(r"^context:\s*\|[^\n]*\n((?:[ \t]+.*\n|\s*\n)*)", text, re.M)
    line = "  Как собрать, проверить и по какому образцу писать код — dev-context/GUIDE.md (слой dev-scan).\n"
    if m and "dev-context/GUIDE.md" not in m.group(1):
        text = text[:m.end(1)].rstrip("\n") + "\n" + line + text[m.end(1):]
    cfg.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")
    print(f"✓ openspec/config.yaml: указаний для apply {len(items)} (помечены # dev-scan), строка в context")
    import shutil
    if shutil.which("openspec"):
        r = subprocess.run(["openspec", "validate", "--all", "--strict", "--no-interactive"], cwd=L.repo, capture_output=True, text=True)
        print("  openspec validate: " + ("ок" if r.returncode == 0 else "ошибка — " + squash(r.stdout + r.stderr, 200)))
    return 0


LINK_START, LINK_END = "<!-- dev-scan:start -->", "<!-- dev-scan:end -->"


TOOLS = "tools"
VENDORED = (("scripts/devcheck.py", "devcheck.py"), ("assets/rules-catalog.json", "rules-catalog.json"))


def vendor_devcheck(L):
    """Копия devcheck и каталога в dev-context/tools/: проверку запускает любой агент (роль ai-factory, CI) без установленного скилла.
    Перезаписывается при каждом config/link — версия всегда как у скилла, которым готовили слой."""
    d = L.dir / TOOLS
    d.mkdir(parents=True, exist_ok=True)
    for src, dst in VENDORED:
        (d / dst).write_bytes((SKILL / src).read_bytes())
    (d / "README.md").write_text("# dev-context/tools\n\nКопия `devcheck.py` и каталога правил из скилла dev-scan — проверка задачи без установленного скилла:\n"
                                 "`python3 dev-context/tools/devcheck.py . --change <id> --task <N.N>`. Не правь: перезаписывается `devscan.py link`.\n",
                                 encoding="utf-8")


def vendored_stale(L):
    d = L.dir / TOOLS
    return [dst for src, dst in VENDORED if not (d / dst).is_file() or (d / dst).read_bytes() != (SKILL / src).read_bytes()]


def cmd_link(a):
    L = Layer(a.repo)
    block = (f"{LINK_START}\n## Разработка: как собрать, проверить и писать код\n\n"
             "Перед задачей открой `dev-context/GUIDE.md`: проверенные команды сборки и тестов (`commands.md`), соглашения кода "
             "(`conventions.md`), образцы типовых доработок (`recipes.md`), правила безопасности и чистого кода (`rules.md`), грабли (`pitfalls.md`).\n"
             "Задача готова, когда `python3 dev-context/tools/devcheck.py . --change <id> --task <N.N>` не показывает ✗; "
             "в отчёте — команда и её результат.\n"
             f"{LINK_END}")
    vendor_devcheck(L)
    ag = L.repo / "AGENTS.md"
    t = ag.read_text(encoding="utf-8") if ag.is_file() else "# Инструкция для агентов\n"
    t = re.sub(re.escape(LINK_START) + r"[\s\S]*?" + re.escape(LINK_END), lambda m: block, t) if LINK_START in t else t.rstrip() + "\n\n" + block + "\n"
    ag.write_text(t, encoding="utf-8")
    if not (L.repo / "CLAUDE.md").is_file():
        (L.repo / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")
    print(f"✓ указатель в AGENTS.md; devcheck — копией в {CTX}/{TOOLS}/ (работает без установленного скилла)")
    return 0


def cmd_check(a):
    L = Layer(a.repo)
    err, warn = [], []
    cmds = L.data["commands"]
    best = pick_best(cmds)
    dirs = {c["cwd"] for c in cmds}
    for k in ("install", "test"):
        if not any(kk == k for (_, kk) in best):
            err.append(f"нет команды «{KIND_RU[k]}» — найди в доке или спроси, затем devscan.py add-cmd")
    for (cwd, k), c in best.items():
        if k not in DEFAULT_RUN:
            continue
        if not c["status"]:
            err.append(f"{KIND_RU[k]} в `{cwd}` не проверена: `{c['cmd']}` — devscan.py run {a.repo} --id {c['id']}")
        elif c["status"] in ("failed", "missing", "timeout") and not (c.get("note_by") == "модель" and c.get("note")):
            err.append(f"{KIND_RU[k]} в `{cwd}` не работает и причина не записана: `{c['cmd']}` — devscan.py note {a.repo} {c['id']} \"почему\"")
    if not any(c["status"] == "ok" and c["kind"] == "test" for c in cmds):
        warn.append("ни одна команда тестов не работает — devcheck сможет проверять задачи только статически")
    for f in ("GUIDE.md", "commands.md", "conventions.md", "recipes.md", "rules.md", "pitfalls.md"):
        p = L.dir / f
        if not p.is_file():
            err.append(f"нет {CTX}/{f} — " + {"conventions.md": "devscan.py conventions", "recipes.md": "devscan.py recipes",
                                               "rules.md": "devscan.py rules"}.get(f, "devscan.py discover"))
            continue
        t = p.read_text(encoding="utf-8")
        n = t.count(FILL)
        if n and f in ("conventions.md", "recipes.md"):
            err.append(f"{CTX}/{f}: мест «заполнить» — {n}")
        for m in (re.finditer(r"^- \*\*(Правило|Шаги):\*\*\s*(.+)$", t, re.M) if f in ("conventions.md", "recipes.md") else []):
            v = m.group(2)
            if not v.startswith(FILL) and not REF_RX.search(v) and not re.search(r"не принято|нет единого|не найдено", v):
                err.append(f"{CTX}/{f}: «{m.group(1)}» без образца путь:строка — «{squash(v, 60)}»")
    cfg = L.repo / "openspec" / "config.yaml"
    if cfg.is_file() and "# dev-scan" not in cfg.read_text(encoding="utf-8"):
        err.append("openspec/config.yaml без указаний dev-scan — devscan.py config")
    ag = L.repo / "AGENTS.md"
    if not ag.is_file() or LINK_START not in ag.read_text(encoding="utf-8"):
        err.append("нет указателя в AGENTS.md — devscan.py link")
    stale = vendored_stale(L)
    if stale:
        err.append(f"{CTX}/{TOOLS}/: нет или устарели {', '.join(stale)} — devscan.py link (копия devcheck для агентов без скилла)")
    head = git(L.repo, "rev-parse", "HEAD")
    if head and L.data.get("head") and head != L.data["head"]:
        n = git(L.repo, "rev-list", "--count", f"{L.data['head']}..HEAD")
        warn.append(f"код изменился после проверки команд ({n or '?'} коммитов) — devscan.py discover и run")
    for x in warn:
        print(f"  ! {x}")
    for x in err:
        print(f"  ✗ {x}")
    ok = sum(1 for c in best.values() if c["status"] == "ok")
    print(f"Команд работает: {ok} из {len(best)} основных; ошибок: {len(err)}, предупреждений: {len(warn)}")
    return 1 if err else 0


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description="Контекст разработки: команды, соглашения, рецепты, правила → dev-context/")
    sp = ap.add_subparsers(dest="cmd", required=True)
    for name, fn, hl in (("discover", cmd_discover, "найти команды"), ("conventions", cmd_conventions, "свидетельства соглашений"),
                         ("recipes", cmd_recipes, "образцы типовых доработок"), ("rules", cmd_rules, "превентивные правила"),
                         ("config", cmd_config, "подключить к openspec/config.yaml"), ("link", cmd_link, "указатель в AGENTS.md"),
                         ("check", cmd_check, "проверка слоя")):
        p = sp.add_parser(name, help=hl)
        p.add_argument("repo")
        p.set_defaults(fn=fn)
    p = sp.add_parser("run", help="запустить команды и записать результат")
    p.add_argument("repo")
    p.add_argument("--kind", help="виды через запятую (по умолчанию " + ",".join(DEFAULT_RUN) + ")")
    p.add_argument("--id", action="append", help="конкретная команда (можно несколько раз)")
    p.add_argument("--origin", help="только из источников: ci, манифест, makefile, readme, по стеку, человек")
    p.add_argument("--all", action="store_true", help="все команды вида, а не лучшую в каждой папке")
    p.add_argument("--timeout", type=int, help="секунд на команду")
    p.set_defaults(fn=cmd_run)
    p = sp.add_parser("note", help="почему команда не работает")
    p.add_argument("repo")
    p.add_argument("id")
    p.add_argument("text")
    p.set_defaults(fn=cmd_note)
    p = sp.add_parser("add-cmd", help="команда, которой нет в файлах")
    p.add_argument("repo")
    p.add_argument("--kind", required=True)
    p.add_argument("--cmd", required=True)
    p.add_argument("--cwd")
    p.add_argument("--source", required=True)
    p.set_defaults(fn=cmd_add_cmd)
    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
