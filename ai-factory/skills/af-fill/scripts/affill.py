#!/usr/bin/env python3
"""af-fill: наполняет документы ai-factory содержанием из слоёв скиллов (sa-scan, ar-scan, ar-rules, dev-scan).

Каркас фабрики ставит её установщик (factory_init) — этот скрипт его не дублирует и без него не пишет.
Слои остаются источником: документ фабрики собирается из них, блоки `af:auto` пересобираются, всё вне блоков — правки людей
и ролей фабрики — сохраняется.

  status <repo>   какие слои есть, стоит ли фабрика, что будет собрано
  build  <repo>   sdd.md, architecture/map.md, CONSTITUTION.md (раздел проекта), docs/project-pitfalls.md
  check  <repo>   «заполнить» не осталось, все входы есть в sdd.md, допущения помечены; flow_check фабрики

Только стандартная библиотека Python 3.9+.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

FILL = "заполнить"
AUTO_RX = re.compile(r"<!-- af:auto id=\"(.*?)\" -->\n([\s\S]*?)<!-- af:auto-end -->")
STALE = "⚠ в слоях больше не найдено"
MARK_RX = re.compile(r"\b(проверено|не проверено)\b", re.I)


def die(msg, code=2):
    print(f"✗ {msg}", file=sys.stderr)
    sys.exit(code)


def load(p):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


class Repo:
    def __init__(self, path):
        self.root = Path(path).resolve()
        if not self.root.is_dir():
            die(f"нет папки {self.root}")
        r = self.root
        self.sc = r / "system-context"
        self.dc = r / "dev-context"
        self.lock = r / "factory.lock"
        self.sdd = r / "sdd.md"
        self.map = r / "architecture" / "map.md"
        self.const = r / "CONSTITUTION.md"
        self.pit = r / "docs" / "project-pitfalls.md"
        self.inv = load(self.sc / "inventory.json")
        self.con = load(self.sc / "contracts.json")
        self.plan = load(self.sc / "plan.json")
        self.land = load(self.sc / "landscape.json")
        self.princ = load(self.sc / "principles.json")
        self.dev = load(self.dc / "dev.json")

    def rel(self, p):
        try:
            return Path(p).resolve().relative_to(self.root).as_posix()
        except ValueError:
            return str(p)

    def text(self, p):
        try:
            return p.read_text(encoding="utf-8")
        except OSError:
            return ""


# ---------------------------------------------------------------- запись с сохранением правок

def auto(key, body):
    return f"<!-- af:auto id=\"{key}\" -->\n{body.rstrip()}\n<!-- af:auto-end -->"


def merge_doc(path, head, groups):
    """groups: [(заголовок ##, [(заголовок ###, key, тело, хвост для новых)])]. Обновляет af:auto, остальное не трогает."""
    fresh = {key: body for _, secs in groups for _, key, body, _ in secs}
    path.parent.mkdir(parents=True, exist_ok=True)
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    if not AUTO_RX.search(text):
        # Новый документ или заготовка установщика без наших блоков: заготовка остаётся сверху.
        parts = [text.rstrip()] if text.strip() else [head.rstrip()]
        parts.append("")
        for gh, secs in groups:
            parts += [f"## {gh}", ""]
            for h, key, body, tail in secs:
                parts += ([f"### {h}"] if h else []) + [auto(key, body)] + ([tail] if tail else []) + [""]
        path.write_text("\n".join(parts).rstrip() + "\n", encoding="utf-8")
        return len(fresh), 0, 0
    seen, stale = set(), 0

    def rep(m):
        nonlocal stale
        key = m.group(1)
        seen.add(key)
        if key in fresh:
            return auto(key, fresh[key])
        stale += 1
        return auto(key, f"- {STALE} — проверь по коду и удали раздел, если его нет")
    text = AUTO_RX.sub(rep, text)
    added = 0
    for gh, secs in groups:
        new = [s for s in secs if s[1] not in seen]
        if not new:
            continue
        chunk = "\n".join((f"### {h}\n" if h else "") + auto(key, body) + (f"\n{tail}" if tail else "") + "\n"
                          for h, key, body, tail in new)
        m = re.search(rf"^## {re.escape(gh)}\s*$", text, re.M)
        if m:
            nxt = re.compile(r"^## ", re.M).search(text, m.end())
            pos = nxt.start() if nxt else len(text)
            text = text[:pos].rstrip() + "\n\n" + chunk + "\n" + text[pos:]
        else:
            text = text.rstrip() + f"\n\n## {gh}\n\n" + chunk
        added += len(new)
    path.write_text(text.rstrip() + "\n", encoding="utf-8")
    return len(seen & set(fresh)), added, stale


# ---------------------------------------------------------------- данные слоёв

def caps_by_entry(R):
    out = {}
    for c in (R.plan or {}).get("capabilities", []):
        for e in c.get("entries", []):
            out.setdefault(e, []).append(c["id"])
    return out


def entries(R):
    """Входы из описи (полный список), дополненные кодами ответов из contracts.json."""
    extra = {e["id"]: e for e in (R.con or {}).get("entries") or []}
    inv = (R.inv or {}).get("entries") or list(extra.values())
    return [dict(e, **{k: v for k, v in extra.get(e["id"], {}).items() if k in ("codes", "handler")}) for e in inv]


def http_entries(R):
    return [e for e in entries(R) if e.get("kind") == "http"]


def entry_path(e):
    """`http:POST /api/orders/{id}` → ('POST', '/api/orders/{id}')."""
    name = e["id"].split(":", 1)[1]
    parts = name.split(" ", 1)
    return (parts[0], parts[1]) if len(parts) == 2 else ("", name)


def integrations(R):
    """Разделы integrations.md: [(заголовок, {поле: значение})]."""
    text = re.sub(r"<!--[\s\S]*?-->", "", R.text(R.sc / "integrations.md"))
    out = []
    for m in re.finditer(r"^## (.+)\n([\s\S]*?)(?=^## |\Z)", text, re.M):
        fields = dict((k.strip(), v.strip()) for k, v in re.findall(r"^- \*\*(.+?):\*\*\s*(.*)$", m.group(2), re.M))
        if fields and "<" not in m.group(1):
            out.append((m.group(1).strip(), fields))
    return out


def infrastructure(R):
    """Строки раздела «Инфраструктура» integrations.md (база, брокер, кэш)."""
    text = re.sub(r"<!--[\s\S]*?-->", "", R.text(R.sc / "integrations.md"))
    m = re.search(r"^## Инфраструктура\s*\n([\s\S]*?)(?=^## |\Z)", text, re.M)
    return [ln.strip() for ln in (m.group(1).splitlines() if m else []) if ln.strip().startswith("- ")]


def component_dirs(R):
    """Папки кода: папка → {«входы http»: n, «сущности»: n, «внешние вызовы»: n}."""
    dirs = {}

    def bump(f, what):
        d = dirs.setdefault(Path(f).parent.as_posix(), {})
        d[what] = d.get(what, 0) + 1
    for e in (R.inv or {}).get("entries", []):
        bump(e["file"], f"входы {e['kind']}")
    for call in ((R.inv or {}).get("outbound") or {}).get("calls", []):
        bump(call["file"], "внешние вызовы")
    for ent in ((R.con or {}).get("data") or {}).get("entities", []):
        bump(ent["file"], "сущности")
    return dict(sorted(dirs.items()))


def describe(counts):
    return ", ".join(f"{k} {n}" for k, n in sorted(counts.items()))


def ok_commands(R):
    by_kind = {}
    for c in (R.dev or {}).get("commands", []):
        by_kind.setdefault(c["kind"], []).append(c)
    return by_kind


# ---------------------------------------------------------------- sdd.md

SDD_HEAD = """# SDD — системный дизайн (as-is)

Собран af-fill из слоёв подготовки проекта: `system-context/` (sa-scan, ar-scan, ar-rules) и `dev-context/` (dev-scan).
Здесь — сводка и ссылки; подробности — в слоях. Блоки `af:auto` пересобирает `affill.py build`; правки СА и людей пиши **вне** блоков —
они сохраняются. Поведение — в `openspec/specs/`, здесь — стек, компоненты, контракты, данные, НФТ, трассировка.
"""

KIND_TITLE = {"setup": "подготовка", "install": "зависимости", "build": "сборка", "typecheck": "типы", "lint": "линтер",
              "test": "тесты", "infra": "окружение", "run": "запуск"}


def sdd_groups(R):
    g = []
    # Стек
    rows = ["| Папка | Пакет | Фреймворки | Внешние сервисы по зависимостям |", "|---|---|---|---|"]
    for s in (R.inv or {}).get("stack", []):
        integ = "; ".join(f"{k}: {', '.join(v)}" for k, v in (s.get("integrations") or {}).items())
        rows.append(f"| `{s['dir']}` | {s.get('name', '')} | {', '.join(s.get('frameworks') or []) or '—'} | {integ or '—'} |")
    langs = (R.dev or {}).get("langs") or {}
    if langs:
        rows.append("")
        rows.append("Языки (файлов): " + ", ".join(f"{k} {v}" for k, v in sorted(langs.items(), key=lambda x: -x[1])))
    stack = [("Пакеты", "sdd:stack", "\n".join(rows), "")]
    if R.dev:
        lines = []
        for kind, cmds in ok_commands(R).items():
            good = [c for c in cmds if c.get("status") == "ok"]
            bad = [c for c in cmds if c.get("status") in ("failed", "missing")]
            for c in good[:1]:
                lines.append(f"- {KIND_TITLE.get(kind, kind)}: `{c['cmd']}` (папка `{c['cwd']}`) — ✓ работает")
            if not good and bad:
                c = bad[0]
                lines.append(f"- {KIND_TITLE.get(kind, kind)}: ✗ не работает `{c['cmd']}` — {c.get('note') or 'см. dev-context/commands.md'}")
        if (R.dc / "tools" / "devcheck.py").is_file():
            lines.append("- проверка задачи: `python3 dev-context/tools/devcheck.py . --change <id> --task <N.N>` — тесты и линтер на изменённом, "
                         "файлы против задачи, правила и принципы по добавленным строкам; ✗ — задача не готова")
        refs = [(f, what) for f, what in (("conventions.md", "как принято писать код"), ("recipes.md", "типовые доработки с образцами"),
                                          ("rules.md", "правила безопасности и чистого кода")) if (R.dc / f).is_file()]
        if refs:
            lines.append("")
            lines.append("; ".join(f"{what} — `dev-context/{f}`" for f, what in refs).capitalize() + ".")
        stack.append(("Сборка и проверка (проверено dev-scan)", "sdd:commands", "\n".join(lines), ""))
    else:
        stack.append(("Сборка и проверка", "sdd:commands", "- dev-scan не запускался: команды не проверены", ""))
    g.append(("Стек", stack))

    # Компоненты
    comps = []
    for d, counts in component_dirs(R).items():
        comps.append((f"`{d}/`", f"sdd:comp:{d}", f"- Состав: {describe(counts)}", f"- Назначение: {FILL}"))
    g.append(("Компоненты", comps))

    # Контракты API
    capmap = caps_by_entry(R)
    rows = ["| Метод | Путь | Возможность | Код | Ответы |", "|---|---|---|---|---|"]
    for e in http_entries(R):
        meth, path = entry_path(e)
        codes = "; ".join(c.split(" тело")[0] for c in e.get("codes") or []) or "—"
        rows.append(f"| {meth} | `{path}` | {', '.join(capmap.get(e['id'], [])) or '—'} | `{e['file']}:{e['line']}` | {codes} |")
    api = [("HTTP", "sdd:http", "\n".join(rows) + "\n\nТела запросов и ответов, заголовки, доступ — `system-context/contracts.md`.", "")]
    other = [e for e in entries(R) if e.get("kind") not in ("http",)]
    if other:
        body = "\n".join(f"- `{e['id']}` — `{e['file']}:{e['line']}`" + (f" ({', '.join(capmap[e['id']])})" if e['id'] in capmap else "")
                         for e in other)
        api.append(("Другие входы (очереди, расписания, команды)", "sdd:other", body, ""))
    ev = (R.con or {}).get("events") or {}
    if ev:
        body = "\n".join(f"- `{n}`: публикует {', '.join(v.get('publishers') or ['—'])}; слушает {', '.join(v.get('subscribers') or ['—'])}"
                         for n, v in sorted(ev.items()))
        api.append(("События", "sdd:events", body, ""))
    g.append(("Контракты API", api))

    # Модель данных
    data = []
    for ent in ((R.con or {}).get("data") or {}).get("entities", []):
        d = ent.get("def") or {}
        fields = ", ".join(f"{a} {b}" for a, b in d.get("fields") or [])
        more = f" (+{d['more']})" if d.get("more") else ""
        data.append((f"`{ent['name']}`", f"sdd:entity:{ent['name']}",
                     f"- {ent.get('how', '')}, `{ent['file']}:{ent['line']}`\n- Поля: {fields or '—'}{more}", ""))
    enums = (R.inv or {}).get("enums") or []
    if enums:
        data.append(("Статусы и роли", "sdd:enums",
                     "\n".join(f"- `{e['name']}`: {', '.join(e['values'])} — `{e['file']}:{e['line']}`" for e in enums) +
                     "\n\nПереходы статусов — `system-context/domain.md`; где создаются и куда копируются поля — `system-context/data.md`.", ""))
    g.append(("Модель данных", data))

    # Внешние системы
    ext = []
    for title, f in integrations(R):
        body = "\n".join(f"- {k}: {f[k]}" for k in ("Направление", "При отказе", "Настройки", "В коде") if f.get(k))
        ext.append((title, f"sdd:ext:{title.split(' — ')[0]}", body or "- см. system-context/integrations.md", ""))
    infra = infrastructure(R)
    if infra:
        ext.append(("Инфраструктура", "sdd:infra", "\n".join(infra), ""))
    if ext:
        g.append(("Внешние системы", ext))

    # НФТ
    nft = []
    if R.princ:
        body = "\n".join(f"- **{p['id']}. {p['title']}** — {p['rule']} Проверка: {p.get('check') or 'на ревью'}."
                         for p in R.princ.get("principles", []))
        nft.append(("Принципы (ar-rules)", "sdd:principles", body + "\n\nПолностью, с причинами и исключениями — `CONSTITUTION.md`, раздел проекта.", ""))
    nft.append(("Известное сверх принципов", "sdd:nft",
                "- Поведение при отказе внешних систем — раздел «Внешние системы» выше.",
                f"- Нагрузка, время ответа, доступность: {FILL} (из документации проекта; нет — «не задано в проекте»)"))
    g.append(("НФТ", nft))

    # Трассировка
    rows = ["| Возможность | Спека (as-is) | Входы |", "|---|---|---|"]
    for c in (R.plan or {}).get("capabilities", []):
        spec = R.root / "openspec" / "specs" / c["id"] / "spec.md"
        n = len(re.findall(r"^### Requirement:", R.text(spec), re.M))
        rows.append(f"| {c.get('title', c['id'])} | `{R.rel(spec)}` ({n} Requirement) | {', '.join(c.get('entries') or []) or '—'} |")
    rows.append("")
    rows.append("Проект готовый: ТЗ на as-is нет. Строки FR/NFR → Requirement добавляет СА фабрики с первым пакетом изменения, "
                "вне этого блока.")
    g.append(("Трассировка", [("", "sdd:trace", "\n".join(rows), "")]))
    return g


# ---------------------------------------------------------------- architecture/map.md

MAP_HEAD = """# Архитектурная карта

Собрана af-fill из слоёв `system-context/` (sa-scan, ar-scan, ar-rules) при подготовке проекта к ai-factory. Ведёт роль architect:
блоки `af:auto` пересобирает `affill.py build`, всё вне блоков — решения и правки архитектора — сохраняется.
"""


def map_groups(R):
    g = []
    land = R.land or {}
    comps = []
    systems = land.get("systems") or []
    card = R.text(R.sc / "landscape.md")
    for s in systems:
        m = re.search(rf"^## .*\(`{re.escape(s)}`\)\n([\s\S]*?)(?=^\*\*|^## |\Z)", card, re.M)
        body = (m.group(1).strip() if m else "") or "- Назначение и владелец — в слое архитектуры (ar-scan)"
        comps.append((f"Система `{s}`", f"map:system:{s}", body, ""))
    if not systems:
        comps.append(("Система", "map:system", "- ar-scan не запускался: назначение и владелец — из README и docs", f"- Назначение: {FILL}"))
    dirs = component_dirs(R)
    comps.append(("Модули кода", "map:modules", "\n".join(f"- `{d}/` — {describe(c)}" for d, c in dirs.items()) +
                  "\n\nНазначение модулей — `sdd.md`, «Компоненты».", ""))
    g.append(("Компоненты и границы", comps))

    deps = []
    for title, f in integrations(R):
        deps.append(f"- {title}: {f.get('Направление', '')} — {f.get('В коде', '')}".rstrip(" —"))
    deps += [f"- инфраструктура: {x[2:]}" for x in infrastructure(R)]
    for h, info in sorted(((R.inv or {}).get("outbound") or {}).get("hosts", {}).items()):
        refs = info.get("files") if isinstance(info, dict) else None
        deps.append(f"- хост `{h}`" + (f" — {', '.join(refs[:3])}" if refs else ""))
    g.append(("Внешние зависимости", [("", "map:deps", "\n".join(deps) or "- не найдено", "")]))

    cons = []
    for c in land.get("consumers") or []:
        who = c["consumer"]
        ev = "; ".join(c.get("evidence") or [])
        cons.append(f"- `{who['system']}` ({who.get('title', '')}, {who.get('owner', '')}) — {c['kind']} `{c['what']}`: {ev}")
    for s in land.get("shared") or []:
        others = ", ".join(s.get("others") or [])
        ev = "; ".join(x for v in (s.get("evidence") or {}).values() for x in v)
        cons.append(f"- общая {s.get('kind', 'инфраструктура')} `{s['name']}` с {others}: {ev}")
    if land:
        g.append(("Кто зависит от нас", [("", "map:consumers", "\n".join(cons) or "- в ландшафте потребителей нет", "")]))

    flows = []
    for n, v in sorted(((R.con or {}).get("events") or {}).items()):
        flows.append(f"- событие `{n}`: {', '.join(v.get('publishers') or ['—'])} → {', '.join(v.get('subscribers') or ['—'])}")
    for e in entries(R):
        if e.get("kind") in ("schedule", "consumer"):
            flows.append(f"- {e['kind']} `{e['id'].split(':', 1)[1]}` — `{e['file']}:{e['line']}`")
    g.append(("Потоки данных", [("", "map:flows", "\n".join(flows) or "- асинхронных потоков не найдено", "")]))

    cand = []
    for title, f in integrations(R):
        if f.get("При отказе"):
            cand.append(f"- {title.split(' — ')[0]}: при отказе — {f['При отказе']}")
    for s in land.get("shared") or []:
        cand.append(f"- общая {s.get('kind', 'инфраструктура')} `{s['name']}`: соседи читают её напрямую — схема меняется только с ними")
    g.append(("Допущения", [("Кандидаты из слоёв", "map:assumptions", "\n".join(cand) or "- кандидатов нет",
                             f"- {FILL}: допущения одной строкой — «<допущение> — проверено: <чем, файл:строка>» или «— не проверено»")]))

    dec = []
    adr = sorted((R.root / "architecture" / "adr").glob("*.md")) if (R.root / "architecture" / "adr").is_dir() else []
    dec += [f"- `{R.rel(a)}`" for a in adr]
    if R.princ:
        dec.append("- Принципы проекта P-NN — `CONSTITUTION.md`, раздел проекта (источник — ar-rules)")
    g.append(("Решения", [("", "map:decisions", "\n".join(dec) or "- ADR нет", "")]))
    dev = [f"- {p['id']} ({p['title']}): {v}" for p in (R.princ or {}).get("principles", []) for v in p.get("violations_here") or []]
    if R.princ:
        g.append(("Отступления от принципов сейчас", [("", "map:deviations", "\n".join(dev) or "- нет", "")]))
    return g


# ---------------------------------------------------------------- CONSTITUTION.md, project-pitfalls.md

def const_groups(R):
    body = []
    for p in (R.princ or {}).get("principles", []):
        lines = [f"**{p['id']}. {p['title']}.** {p['rule']}", f"Почему: {p.get('why', '')}",
                 f"Проверка: {p.get('check') or 'на ревью'}" + (f"; вопрос ревью — {p['question']}" if p.get("question") else "")]
        for ex in p.get("exceptions") or []:
            lines.append(f"Исключение: {ex if isinstance(ex, str) else json.dumps(ex, ensure_ascii=False)}")
        body.append("\n".join(lines))
    src = (R.princ or {}).get("source", "")
    head = (f"Принципы этого проекта из слоя архитектуры ({src}, ar-rules). Принципы I–VII выше — процесс фабрики; P-NN — продукт "
            "и архитектура. Меняются в слое архитектуры и пересобираются.")
    return [("Принципы проекта", [("", "const:principles", head + "\n\n" + "\n\n".join(body), "")])]


PIT_HEAD = """# База граблей проекта

Известные особенности среды, флейки и обходы. Пополняет debug-агент фабрики (append), стартовый набор — из подготовки проекта (af-fill).
"""


def pit_groups(R):
    text = R.text(R.dc / "pitfalls.md")
    m = re.search(r"^## ", text, re.M)
    body = text[m.start():] if m else ""
    body = re.sub(r"<!-- sa:auto(?: id=\"[^\"]*\")? -->\n|<!-- sa:auto-end -->\n?", "", body)
    body = re.sub(r"^(#{2,5}) ", lambda m: "#" + m.group(1) + " ", body, flags=re.M).strip()
    return [("Подготовка проекта (dev-scan)",
             [("", "pit:dev-scan", f"Источник: `dev-context/pitfalls.md`, `dev-context/commands.md`.\n\n{body}", "")])]


# ---------------------------------------------------------------- команды

def cmd_status(R, _a):
    print(f"Проект: {R.root}")
    print(f"Фабрика: {'✓ стоит (factory.lock)' if R.lock.is_file() else '✗ не стоит — сначала её установщик factory_init'}")
    layers = [("sa-scan", R.inv and R.con and R.plan, "system-context/ inventory, contracts, plan"),
              ("ar-scan", R.land, "system-context/landscape.json (landscape.py link)"),
              ("ar-rules", R.princ, "system-context/principles.json (rules.py link)"),
              ("dev-scan", R.dev, "dev-context/dev.json")]
    for name, ok, what in layers:
        print(f"  {'✓' if ok else '·'} {name}: {what}" + ("" if ok else " — нет"))
    for p, src in [(R.sdd, "sa-scan + dev-scan"), (R.map, "sa-scan + ar-scan"), (R.const, "ar-rules"), (R.pit, "dev-scan")]:
        t = R.text(p)
        state = "нет" if not t else ("наш раздел есть" if AUTO_RX.search(t) else "есть, без нашего раздела")
        print(f"  {R.rel(p)}: {state} ← {src}")


def cmd_build(R, a):
    if not R.lock.is_file():
        die("ai-factory в проекте не стоит (нет factory.lock). Документы фабрики нужны только ей: сначала её установщик "
            "factory_init, потом af-fill.")
    if not (R.inv and R.con and R.plan):
        die("нет слоя sa-scan (system-context/inventory.json, contracts.json, plan.json) — сначала sa-scan")
    only = set((a.only or "sdd,map,constitution,pitfalls").split(","))
    jobs = [("sdd", R.sdd, SDD_HEAD, lambda: sdd_groups(R), True),
            ("map", R.map, MAP_HEAD, lambda: map_groups(R), True),
            ("constitution", R.const, "", lambda: const_groups(R), bool(R.princ)),
            ("pitfalls", R.pit, PIT_HEAD, lambda: pit_groups(R), bool(R.dev))]
    for name, path, head, groups, can in jobs:
        if name not in only:
            continue
        if not can:
            why = "нет system-context/principles.json (ar-rules)" if name == "constitution" else "нет dev-context/ (dev-scan)"
            print(f"· {R.rel(path)}: пропущен — {why}")
            continue
        if name == "constitution" and not path.is_file():
            print(f"· {R.rel(path)}: нет заготовки установщика — пропущен (её ставит factory_init)")
            continue
        kept, added, stale = merge_doc(path, head, groups())
        fills = R.text(path).count(FILL)
        print(f"✓ {R.rel(path)}: обновлено {kept}, добавлено {added}" + (f", ⚠ устарело {stale}" if stale else "") +
              (f"; «{FILL}» — {fills}" if fills else ""))
    print("\nДальше: заполни места «заполнить» в sdd.md и architecture/map.md по коду и слоям, затем `affill.py check`.")


def outside_auto(text):
    return AUTO_RX.sub("", text)


def cmd_check(R, a):
    errs, warns = [], []
    for p in (R.sdd, R.map):
        t = R.text(p)
        if not t:
            errs.append(f"{R.rel(p)}: нет — `affill.py build`")
            continue
        n = outside_auto(t).count(FILL)
        if n:
            errs.append(f"{R.rel(p)}: осталось «{FILL}» — {n}")
        for key, body in AUTO_RX.findall(t):
            if STALE in body:
                errs.append(f"{R.rel(p)}: раздел «{key}» больше не найден в слоях — сверь с кодом, нет — удали раздел целиком")
    sdd = R.text(R.sdd)
    for e in http_entries(R):
        _, path = entry_path(e)
        if sdd and path not in sdd:
            errs.append(f"sdd.md: вход {e['id']} не упомянут (flow_check I3 ищет пути маршрутов в sdd.md)")
    mp = R.text(R.map)
    m = re.search(r"^## Допущения\s*$([\s\S]*?)(?=^## |\Z)", mp, re.M)
    if m:
        lines = [ln for ln in outside_auto(m.group(1)).splitlines() if ln.startswith("- ") and FILL not in ln]
        cand = AUTO_RX.search(m.group(1))
        if cand and "кандидатов нет" not in cand.group(2) and not lines:
            errs.append("architecture/map.md: допущения не записаны (кандидаты есть)")
        for ln in lines:
            if not MARK_RX.search(ln):
                errs.append(f"architecture/map.md: допущение без пометки «проверено: …» / «не проверено»: {ln[:90]}")
    if R.princ and "P-" not in R.text(R.const):
        warns.append("CONSTITUTION.md: принципов проекта нет — `affill.py build --only constitution`")
    for x in errs:
        print(f"✗ {x}")
    for x in warns:
        print(f"! {x}")
    fc = R.root / "scripts" / "flow_check.py"
    if a.no_flow:
        pass
    elif fc.is_file():
        r = subprocess.run([sys.executable, str(fc), str(R.root)], cwd=R.root, capture_output=True, text=True, timeout=600)
        out = (r.stdout + r.stderr).strip().splitlines()
        ours = [ln for ln in out if re.search(r"sdd\.md|map\.md|CONSTITUTION|project-pitfalls|маршрут .* не упомянут", ln)]
        print(f"\nflow_check фабрики: код {r.returncode}")
        for ln in out[-40:]:
            print(f"  {ln}")
        if ours:
            print("Из них про наши документы:")
            for ln in ours:
                print(f"  ✗ {ln}")
            errs += ours
        elif r.returncode:
            print("Про наши документы ошибок нет; остальные — дело ролей фабрики (requirements.md, TC-ID в тестах и т.п.) — в отчёт.")
    else:
        warns.append("scripts/flow_check.py нет — фабрика не установлена или ставилась без ворот")
    print(f"\nИтог: ошибок {len(errs)}, предупреждений {len(warns)}")
    sys.exit(1 if errs else 0)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("status", help="какие слои есть и что будет собрано")
    s.add_argument("repo")
    s = sub.add_parser("build", help="собрать документы фабрики из слоёв (правки вне af:auto сохраняются)")
    s.add_argument("repo")
    s.add_argument("--only", help="sdd,map,constitution,pitfalls (по умолчанию все)")
    s = sub.add_parser("check", help="проверить документы и прогнать flow_check фабрики")
    s.add_argument("repo")
    s.add_argument("--no-flow", action="store_true", help="не запускать flow_check")
    a = ap.parse_args()
    R = Repo(a.repo)
    {"status": cmd_status, "build": cmd_build, "check": cmd_check}[a.cmd](R, a)


if __name__ == "__main__":
    main()
