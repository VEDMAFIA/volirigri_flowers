#!/usr/bin/env bash
# Безопасное обновление кода на Linux-VPS после git push на GitHub.
# База data/*.sqlite3 и фото uploads/ в git не отслеживаются и при pull не затираются.
set -euo pipefail

cd "$(dirname "$0")/.."

if [ ! -x ".venv/bin/python" ]; then
  echo "Не найдено .venv. Сначала создайте окружение по инструкции README (раздел про GitHub/VPS)." >&2
  exit 1
fi

if ! git diff --quiet || ! git diff --cached --quiet; then
  echo "В папке сервера есть локальные изменения отслеживаемых файлов. Разберите их вручную — git pull отменён." >&2
  exit 1
fi

if [ -f "data/catalog.sqlite3" ]; then
  mkdir -p "data/backups"
  .venv/bin/python - <<'PY'
import sqlite3
from datetime import datetime
from pathlib import Path

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
target = Path("data/backups") / f"catalog_before_pull_{stamp}.sqlite3"
src = sqlite3.connect("data/catalog.sqlite3")
dst = sqlite3.connect(target)
src.backup(dst)
dst.close()
src.close()
print(f"Резервная копия базы: {target}")
PY
fi

git pull --ff-only
.venv/bin/python -m pip install -q -r requirements.txt

if [ "${SKIP_RESTART:-0}" != "1" ]; then
  sudo systemctl restart pelargonium
  echo "Сайт обновлён из GitHub и перезапущен."
else
  echo "Код обновлён. Перезапуск systemd пропущен (SKIP_RESTART=1)."
fi
