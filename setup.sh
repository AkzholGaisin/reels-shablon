#!/bin/bash
# Монтаж ортасын дайындау. Сессияда бір рет, ≈1–3 минут.
cd "$(dirname "$0")" || exit 1
command -v ffmpeg >/dev/null || { (apt-get update -qq; apt-get install -y -qq ffmpeg) >/dev/null 2>&1; }
python3 .claude/skills/negiz/scripts/negiz.py daiynda || exit 1
python3 .claude/skills/sozder/scripts/sozder.py setup
