#!/usr/bin/env bash
# Кладёт проект со слоями (sa-scan, ar-scan, ar-rules, dev-scan) и ставит ai-factory её установщиком.
# Фабрика берётся из AI_FACTORY_HOME (по умолчанию ~/ai-factory или ~/AI/ai-factory). Состояние Hermes — во временной папке,
# машина не трогается (--skip-plugin --skip-crons).
set -eu
cp -R "$(dirname "$0")/files/." .
git init -q && git add -A && git -c user.email=eval@local -c user.name=eval commit -qm "project with layers"
F="${AI_FACTORY_HOME:-}"
[ -n "$F" ] || { [ -d "$HOME/ai-factory" ] && F="$HOME/ai-factory"; } || true
[ -n "$F" ] || F="$HOME/AI/ai-factory"
[ -f "$F/scripts/factory_init.py" ] || { echo "нет ai-factory ($F): задай AI_FACTORY_HOME" >&2; exit 1; }
T="$(mktemp -d)"
HERMES_HOME="$T" AF_STATE_DIR="$T/state" AI_FACTORY_HOME="$F" \
  python3 "$F/scripts/factory_init.py" --target . --name orders-service --skip-plugin --skip-crons >/dev/null
git add -A && git -c user.email=eval@local -c user.name=eval commit -qm "factory_init"
