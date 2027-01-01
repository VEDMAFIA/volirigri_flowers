"""Повторяемый безопасный скрипт импорта полной коллекции из manifest-файла в существующую БД."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import create_app
from app.collection_import import import_collection_into_db
from app.db import connect


def main() -> None:
    app = create_app()
    conn = connect(app.config["DATABASE"])
    try:
        stats = import_collection_into_db(
            conn,
            app.config["UPLOAD_DIR"],
            app.config["SOURCE_PHOTOS_DIR"],
            fresh=False,
        )
    finally:
        conn.close()
    print(
        "Импорт завершён: "
        f"новых карточек — {stats['created_varieties']}, "
        f"обновлено карточек — {stats['updated_varieties']}, "
        f"добавлено фото — {stats['photos_added']}, "
        f"убрано дублей — {stats['photos_removed_duplicates']}. "
        f"Итого: {stats['total_varieties']} карточек, {stats['total_photos']} фото.",
        flush=True,
    )


if __name__ == "__main__":
    main()
