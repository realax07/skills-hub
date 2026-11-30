#!/usr/bin/env bash
# Тот же проект со слоями, фабрика НЕ поставлена.
set -eu
cp -R "$(dirname "$0")/../factory-fill/files/." .
git init -q && git add -A && git -c user.email=eval@local -c user.name=eval commit -qm "project with layers"
