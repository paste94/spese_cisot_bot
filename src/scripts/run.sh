#!/bin/bash
# Avvia il bot. Lo lancia systemd (vedi service/telegram-bot.service).
set -e
cd "$(dirname "$(readlink -f "$0")")/../.."
exec venv/bin/python -u src/main.py
