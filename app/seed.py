from .collection_import import import_collection_into_db
from .db import connect, get_setting, set_setting


def seed_demo_varieties(app) -> None:
    """Первичное наполнение новой пустой базы полной сверенной коллекцией."""
    if not app.config.get("SEED_DEMO", True):
        return
    conn = connect(app.config["DATABASE"])
    try:
        if get_setting(conn, "seed_completed", "0") == "1":
            return
        count = conn.execute("SELECT COUNT(*) AS c FROM varieties").fetchone()["c"]
        if count > 0:
            set_setting(conn, "seed_completed", "1")
            conn.commit()
            return
        stats = import_collection_into_db(
            conn,
            app.config["UPLOAD_DIR"],
            app.config["SOURCE_PHOTOS_DIR"],
            fresh=True,
        )
        print(
            f"Импортирована коллекция: {stats['total_varieties']} карточек, "
            f"{stats['total_photos']} уникальных фотографий",
            flush=True,
        )
    finally:
        conn.close()
