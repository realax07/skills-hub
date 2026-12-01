#!/usr/bin/env python3
"""Проверка задачи после реализации — то, что стоковый openspec-apply-change оставляет на совести модели.

  devcheck.py <repo> [--change <id> --task <N.N>] [--base <ref>] [--no-run] [--json]

Что проверяет:
  1. Файлы задачи: изменённые файлы против мест задачи в tasks.md (путь или `Класс.Метод`); лишнее — предупреждение.
  2. Тесты, линтер, проверка типов: рабочие команды из dev-context/dev.json для папок с изменениями — запускает и показывает вывод.
  3. Правила по добавленным строкам: каталог безопасности и чистого кода (dev-context/rules.md), принципы ar-rules
     (system-context/principles.json) с проверкой шаблоном или таймаутом.
  4. Вопросы на ревью — их задаёт себе автор и отвечает в отчёте задачи.

Изменения — рабочее дерево против --base (по умолчанию HEAD; если изменений нет — последний коммит). ✗ — задача не готова (код выхода 1),
! — посмотреть и объяснить в отчёте.

Python 3.9+, только стандартная библиотека.
"""
import argparse
import fnmatch
import json
import re
import subprocess
import sys
import time
from collections import OrderedDict, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SKIP_PREFIX = ("dev-context/", "system-context/", "openspec/", "test-cases/", "design-context/", "architecture/", ".claude/", ".github/")
CODE_EXT = {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".cs", ".go", ".java", ".kt", ".rb", ".php", ".rs", ".scala", ".vue", ".svelte",
            ".razor", ".cshtml", ".swift", ".dart"}
TEST_RX = re.compile(r"(^|/)(tests?|__tests__|spec|specs|e2e|testdata|cypress|playwright)(/|$)|[._-](test|spec)\.\w+$|_test\.\w+$|Tests?\.cs$|"
                     r"(^|/)test_[^/]+\.py$", re.I)
COMMENT = re.compile(r"^\s*(#|//|/\*|\*|<!--|--|;)")
MANIFESTS = {"package.json": r"^\s*\"(@?[\w./-]+)\"\s*:\s*\"[~^<>=*\d]", "requirements.txt": r"^\s*([A-Za-z][\w.-]+)",
             "pyproject.toml": r"^\s*\"([A-Za-z][\w.-]+)\s*[<>=~!]", "go.mod": r"^\s*([\w./-]+\.\w+/[\w./-]+)\s+v\d",
             ".csproj": r"PackageReference\s+Include=\"([^\"]+)\"", "Cargo.toml": r"^\s*([\w-]+)\s*=\s*[\"{]", "Gemfile": r"^\s*gem\s+['\"]([\w-]+)",
             "pom.xml": r"<artifactId>([^<]+)</artifactId>"}
CALL_RX = re.compile(r"\b(?:fetch|axios(?:\.\w+)?|httpx\.\w+|requests\.(?:get|post|put|patch|delete|request)|got(?:\.\w+)?|urllib\.request\.urlopen|"
                     r"http\.(?:Get|Post|NewRequest)|restTemplate\.\w+|webClient\.\w+|\w*[Hh]ttp[Cc]lient\.(?:Get|Post|Put|Patch|Delete|Send)\w*Async)\s*\(")
TIMEOUT_RX = re.compile(r"\btimeout\s*[:=]|AbortSignal\.timeout|TimeSpan\.From|\bTimeout\s*=")


def git(repo, *args):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else ""


def squash(s, n=140):
    s = re.sub(r"\s+", " ", s or "").strip()
    return s if len(s) <= n else s[:n - 1] + "…"


def changes(repo, base):
    """→ (base, {файл: [(строка, текст добавленной строки)]})"""
    if not git(repo, "rev-parse", "--git-dir"):
        sys.exit("error: не git-репозиторий — изменения не определить")
    diff_files = [f for f in git(repo, "diff", "--name-only", base).split("\n") if f]
    untracked = [f for f in git(repo, "ls-files", "--others", "--exclude-standard").split("\n") if f]
    if not diff_files and not untracked and base == "HEAD" and git(repo, "rev-parse", "HEAD~1").strip():
        base = "HEAD~1"
        diff_files = [f for f in git(repo, "diff", "--name-only", base).split("\n") if f]
    added = OrderedDict()
    for f in diff_files:
        cur, out = None, []
        for ln in git(repo, "diff", "-U0", base, "--", f).split("\n"):
            m = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", ln)
            if m:
                cur = int(m.group(1))
                continue
            if cur is None:
                continue
            if ln.startswith("+") and not ln.startswith("+++"):
                out.append((cur, ln[1:]))
                cur += 1
            elif ln.startswith(" "):
                cur += 1
        added[f] = out
    for f in untracked:
        p = repo / f
        try:
            if p.stat().st_size < 400000:
                added[f] = [(i, x) for i, x in enumerate(p.read_text(encoding="utf-8", errors="replace").split("\n"), 1)]
        except OSError:
            added[f] = []
    return base, added


def tasks_path(repo, change):
    p = repo / "openspec" / "changes" / change / "tasks.md"
    if p.is_file():
        return p
    arch = sorted((repo / "openspec" / "changes" / "archive").glob(f"*-{change}/tasks.md"))   # изменение уже заархивировано
    if arch:
        return arch[-1]
    sys.exit(f"error: нет openspec/changes/{change}/tasks.md (и в archive/) — проверь --change")


def places(body):
    paths = set(re.findall(r"(?<![\w/.-])([\w.-]+(?:/[\w.-]+)+\.\w{1,6}|[\w-]+\.\w{1,5})(?::\d+)?", body))
    paths = {x for x in paths if not re.fullmatch(r"\d+\.\d+", x)}
    syms = set(re.findall(r"`([A-Za-z_][\w]*)\.([A-Za-z_]\w*)`", body))
    dirs = set(re.findall(r"(?<![\w/.-])([\w.-]+(?:/[\w.-]+)*/)(?=[\s`,)]|$)", body))
    return paths, syms, dirs


def other_tasks(repo, change, task):
    """места остальных задач того же изменения: их файлы в незакоммиченном дереве — не «чужие»"""
    text = tasks_path(repo, change).read_text(encoding="utf-8")
    out = set()
    for m in re.finditer(r"^\s*- \[[ xX]\]\s+(\d+(?:\.\d+)+)\b(.*(?:\n(?:  |\t).*)*)", text, re.M):
        if m.group(1) != task:
            p, s, d = places(m.group(2))
            out |= p | d
    return out


def task_info(repo, change, task):
    p = tasks_path(repo, change)
    lines = p.read_text(encoding="utf-8").split("\n")
    text, on = [], False
    for ln in lines:
        m = re.match(r"^\s*- \[([ xX])\]\s+(\d+(?:\.\d+)+)\b", ln)
        if m:
            if on:
                break
            on = m.group(2) == task
        elif on and ln.strip() and not ln.startswith("  ") and not ln.startswith("\t"):
            break
        if on:
            text.append(ln.strip())
    if not text:
        sys.exit(f"error: задачи {task} нет в tasks.md")
    body = " ".join(text)
    paths, syms, dirs = places(body)
    done = re.search(r"готово,?\s+когда:?\s*(.+)$", text[0], re.I)   # только строка задачи, без заметок под ней
    return body, paths, syms, dirs, done.group(1) if done else ""


def lang_ok(rule, f):
    if rule.get("langs", "*") == "*":
        return True
    return Path(f).suffix.lower().lstrip(".") in rule["langs"].split(",")


def long_functions(repo, f, added_lines, limit):
    p = repo / f
    try:
        lines = p.read_text(encoding="utf-8", errors="replace").split("\n")
    except OSError:
        return []
    touched = {n for n, _ in added_lines}
    out = []
    if f.endswith(".py"):
        for i, ln in enumerate(lines):
            m = re.match(r"^(\s*)(?:async\s+)?def\s+(\w+)", ln)
            if not m:
                continue
            ind, j = len(m.group(1)), i + 1
            while j < len(lines) and (not lines[j].strip() or len(lines[j]) - len(lines[j].lstrip()) > ind):
                j += 1
            n = j - i
            if n > limit and touched & set(range(i + 1, j + 1)):
                out.append((i + 1, m.group(2), n))
    else:
        sig = re.compile(r"^\s*(?:(?:public|private|protected|internal|static|async|export|override|virtual|func|function|default)\s+)*"
                         r"(?:[\w<>\[\],.?]+\s+)?(\w+)\s*\([^;{}]*\)\s*(?::\s*[\w<>\[\]|., ]+)?\s*(?:=>\s*)?\{\s*$|^\s*func\s+(?:\([^)]*\)\s*)?(\w+)\s*\(")
        for i, ln in enumerate(lines):
            m = sig.match(ln)
            if not m or re.match(r"^\s*(?:if|for|while|switch|catch|else|return)\b", ln):
                continue
            depth, j = 0, i
            while j < len(lines):
                depth += lines[j].count("{") - lines[j].count("}")
                if depth <= 0 and j > i:
                    break
                j += 1
            n = j - i + 1
            if n > limit and touched & set(range(i + 1, j + 2)):
                out.append((i + 1, m.group(1) or m.group(2), n))
    return out


def run(cmd, cwd, timeout):
    t0 = time.time()
    try:
        r = subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL,
                           env=dict(__import__("os").environ, CI="1", NO_COLOR="1"))
        return r.returncode, ((r.stdout or "") + (r.stderr or "")), round(time.time() - t0, 1)
    except subprocess.TimeoutExpired:
        return None, "не уложилась во время", round(time.time() - t0, 1)


def main():
    ap = argparse.ArgumentParser(description="Проверка задачи после реализации")
    ap.add_argument("repo")
    ap.add_argument("--change")
    ap.add_argument("--task")
    ap.add_argument("--base", default="HEAD", help="с чем сравнивать (по умолчанию HEAD — незакоммиченное)")
    ap.add_argument("--no-run", action="store_true", help="не запускать тесты и линтер")
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if bool(a.change) != bool(a.task):
        sys.exit("error: --change и --task указываются вместе")
    repo = Path(a.repo).resolve()
    dj = repo / "dev-context" / "dev.json"
    dev = json.loads(dj.read_text(encoding="utf-8")) if dj.is_file() else None
    base, added = changes(repo, a.base)
    res = OrderedDict([("base", base), ("files", list(added)), ("errors", []), ("warnings", []), ("ok", []), ("review", []), ("done_when", "")])
    E, W, O = res["errors"], res["warnings"], res["ok"]
    if not dev:
        W.append("нет dev-context/dev.json — тесты и линтер не запускаются; слой собирает скилл dev-scan (devscan.py discover, run)")
    code = {f: ls for f, ls in added.items() if Path(f).suffix.lower() in CODE_EXT and not f.startswith(SKIP_PREFIX)}
    tests_changed = [f for f in code if TEST_RX.search(f)]
    src_changed = [f for f in code if not TEST_RX.search(f)]
    if not added:
        W.append("изменений нет — нечего проверять (сравнение с " + base + ")")
    # 1. файлы задачи
    if a.change:
        body, paths, syms, dirs, done = task_info(repo, a.change, a.task)
        res["done_when"] = done
        allowed = {f"openspec/changes/{a.change}/tasks.md", "system-context/trace.md"}
        siblings = other_tasks(repo, a.change, a.task)
        outside, of_siblings = [], []
        for f in added:
            if f in allowed or f.startswith(SKIP_PREFIX) or TEST_RX.search(f):
                continue
            hit = any(f == p or f.endswith("/" + p) or Path(f).name == p for p in paths) or any(f.startswith(d) for d in dirs)
            if not hit and syms:
                txt = (repo / f).read_text(encoding="utf-8", errors="replace") if (repo / f).is_file() else ""
                hit = any(re.search(rf"\b(class|record|struct|interface)\s+{re.escape(c)}\b", txt) or
                          (re.search(rf"\b{re.escape(c)}\b", txt) and re.search(rf"\b{re.escape(m)}\b", txt)) for c, m in syms)
            if not hit and any(f == p or f.endswith("/" + p) or Path(f).name == p or f.startswith(p) for p in siblings):
                of_siblings.append(f)
                continue
            if not hit:
                outside.append(f)
        if not paths and not syms and not dirs:
            W.append(f"в задаче {a.task} нет места в коде (файл или `Класс.Метод`) — сверить изменённые файлы не с чем")
        elif outside:
            W.append(f"файлы вне задачи {a.task}: " + ", ".join(outside[:8]) + " — объясни в отчёте (регистрация, общий модуль) или вынеси в отдельную задачу")
        else:
            O.append(f"изменены только места задачи {a.task}" + (f" и других задач изменения ({', '.join(of_siblings[:4])})" if of_siblings else ""))
        if not done:
            W.append(f"у задачи {a.task} нет «готово, когда» — критерий готовности возьми из требования дельты")
    # 2. тесты, линтер, типы
    if dev and not a.no_run:
        best = {}
        for c in dev.get("commands", []):
            if c["kind"] in ("test", "lint", "typecheck") and c.get("status") == "ok":
                best.setdefault((c["cwd"], c["kind"]), c)
        dirs_touched = {Path(f).parent.as_posix() for f in added} or {"."}
        picked = {}
        for (cwd, kind), c in best.items():
            if cwd in (".", "") or any(d == cwd or d.startswith(cwd.rstrip("/") + "/") for d in dirs_touched):
                cur = picked.get(kind)
                if not cur or len(cwd) > len(cur["cwd"]):
                    picked[kind] = c
        if "test" not in picked and code:
            W.append("рабочей команды тестов нет (dev-context/commands.md) — поведение не проверено запуском")
        for kind in ("typecheck", "lint", "test"):
            c = picked.get(kind)
            if not c:
                continue
            rc, out, dur = run(c["cmd"], repo / c["cwd"], a.timeout)
            tail = "\n".join(out.strip().split("\n")[-15:])
            name = {"test": "тесты", "lint": "линтер", "typecheck": "проверка типов"}[kind]
            if rc == 0:
                O.append(f"{name}: `{c['cmd']}` — прошли за {dur} с")
            elif kind != "test" and not any(Path(f).name in out for f in added):
                W.append(f"{name}: `{c['cmd']}` падает, но не на изменённых файлах — старый долг, не чини в этой задаче")
            else:
                E.append(f"{name}: `{c['cmd']}` — " + ("не уложились во время" if rc is None else f"код {rc}") + f"\n```\n{tail}\n```")
    # 3. правила по добавленным строкам
    # копия в проекте (dev-context/tools/) лежит рядом с каталогом; в скилле — каталог в assets/
    src = HERE / "rules-catalog.json"
    cat = json.loads((src if src.is_file() else SKILL / "assets" / "rules-catalog.json").read_text(encoding="utf-8"))["rules"]
    if dev and dev.get("rules", {}).get("catalog"):
        cat = [r for r in cat if r["id"] in dev["rules"]["catalog"]]
    hits = defaultdict(list)
    for r in cat:
        det = r.get("detector")
        if not det:
            if r.get("review"):
                res["review"].append(f"{r['id']}: {r['review']}")
            continue
        if det == "@long-function":
            for f in src_changed:
                for line, fn, n in long_functions(repo, f, code[f], r.get("limit", 60)):
                    hits[r["id"]].append(f"{f}:{line} `{fn}` — {n} строк")
            continue
        if det == "@new-dependency":
            for f, ls in added.items():
                key = next((k for k in MANIFESTS if f.endswith(k)), None)
                if key:
                    for n, x in ls:
                        m = re.search(MANIFESTS[key], x)
                        if m and not re.search(r"\"(?:name|version|description|main|type|scripts|private)\"", x):
                            hits[r["id"]].append(f"{f}:{n} `{m.group(1)}`")
            continue
        if det == "@no-tests":
            if src_changed and not tests_changed:
                hits[r["id"]].append("код изменён (" + ", ".join(src_changed[:4]) + "), тесты — нет")
            continue
        rx = re.compile(det)
        for f, ls in added.items():
            if f.startswith(SKIP_PREFIX) or not lang_ok(r, f) or (TEST_RX.search(f) and not r.get("tests")):
                continue
            if Path(f).suffix.lower() not in CODE_EXT and r["id"] not in ("SEC-01", "SEC-05"):
                continue
            prev = None
            for n, x in ls:
                if r["id"] not in ("CC-04",) and COMMENT.match(x):
                    continue
                if rx.search(x):
                    hits[r["id"]].append(f"{f}:{n} `{squash(x.replace('`', ''), 100)}`")
                elif r["id"] == "CC-02" and prev and prev[0] == n - 1 and re.match(r"^\s*except\b.*:\s*$", prev[1]) and \
                        re.match(r"^\s*(?:pass|\.\.\.)\s*$", x):   # except …:  + pass на следующей строке
                    hits[r["id"]].append(f"{f}:{prev[0]} `{squash(prev[1].strip(), 60)} pass`")
                prev = (n, x)
    by_id = {r["id"]: r for r in cat}
    for rid, hs in hits.items():
        r = by_id[rid]
        msg = f"{rid} {r['title']}: " + "; ".join(hs[:5]) + (f" … ещё {len(hs) - 5}" if len(hs) > 5 else "") + f" — {r['rule']}"
        (E if r.get("severity") == "error" else W).append(msg)
    if not hits and added:
        O.append(f"правила каталога по добавленным строкам: нарушений нет ({sum(1 for r in cat if r.get('detector'))} проверок)")
    # принципы ar-rules
    pj = repo / "system-context" / "principles.json"
    if pj.is_file():
        for p in json.loads(pj.read_text(encoding="utf-8")).get("principles", []):
            spec = p.get("check_spec") or {}
            if p.get("question"):
                res["review"].append(f"{p['id']} {p['title']}: {p['question']}")
            if spec.get("type") == "grep" and spec.get("mode") == "must-not":
                rx = re.compile(spec["pattern"])
                globs = [g.strip() for g in (spec.get("files") or "").split(",") if g.strip()]
                for f, ls in code.items():
                    if globs and not any(fnmatch.fnmatch(f, g) or fnmatch.fnmatch(Path(f).name, g) for g in globs):
                        continue
                    for n, x in ls:
                        if rx.search(x):
                            E.append(f"{p['id']} {p['title']}: {f}:{n} `{squash(x, 90)}` — {p['rule']}")
            elif spec.get("type") == "timeout":
                for f, ls in code.items():
                    if TEST_RX.search(f):
                        continue
                    txt = (repo / f).read_text(encoding="utf-8", errors="replace").split("\n") if (repo / f).is_file() else []
                    for n, x in ls:
                        if CALL_RX.search(x) and not COMMENT.match(x):
                            win = "\n".join(txt[n - 1:n + 9])
                            if not TIMEOUT_RX.search(win):
                                E.append(f"{p['id']} {p['title']}: {f}:{n} `{squash(x, 90)}` — внешний вызов без таймаута (лимит {spec.get('max', '?')} с)")
            elif spec.get("type") == "no-shared-db":
                if any(re.search(r"(?i)DB_URL|DATABASE|ConnectionStrings|connect\(", x) for ls in code.values() for _, x in ls):
                    res["review"].append(f"{p['id']} {p['title']}: изменение трогает подключение к базе — база своя, не чужая?")
    # 4. слой
    if a.change and code and "system-context/trace.md" not in added and (repo / "system-context" / "trace.md").is_file():
        W.append("system-context/trace.md не обновлён — строки затронутых требований (если задача меняет код требования)")
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        print(f"devcheck: изменений в {len(added)} файлах (против {base})" + (f", задача {a.task} изменения {a.change}" if a.change else ""))
        if res["done_when"]:
            print(f"  Готово, когда: {res['done_when']}  ← проверь сам и напиши в отчёте, чем подтверждено")
        for x in O:
            print(f"  ✓ {x}")
        for x in W:
            print(f"  ! {x}")
        for x in E:
            print(f"  ✗ {x}")
        if res["review"]:
            print("  Вопросы на ревью — ответь в отчёте задачи одной строкой на каждый:")
            for x in res["review"]:
                print(f"    ? {x}")
        print(("ЗАДАЧА НЕ ГОТОВА: " if E else "Готово по проверкам скрипта; ") + f"✗ {len(E)}, ! {len(W)}")
    return 1 if E else 0


if __name__ == "__main__":
    sys.exit(main())
