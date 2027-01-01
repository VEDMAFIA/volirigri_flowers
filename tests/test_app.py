import io
import queue
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from app import create_app
from app.collection_import import import_collection_into_db
from app.db import connect
from app.utils import group_varieties


def image_bytes(fmt="JPEG", color=(210, 90, 120), size=(900, 1100)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format=fmt)
    return buf.getvalue()


class CatalogAppTestCase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        self.uploads = root / "uploads"
        self.app = create_app({
            "TESTING": True,
            "DATABASE": root / "test.sqlite3",
            "DATA_DIR": root,
            "UPLOAD_DIR": self.uploads,
            "SEED_DEMO": False,
            "ADMIN_LOGIN": "owner",
            "ADMIN_PASSWORD": "SecretTest123!",
            "SECRET_KEY": "test-secret-key-only-for-tests",
        })
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def login(self, ip="10.10.10.1"):
        response = self.client.post(
            "/api/admin/login",
            json={"login": "owner", "password": "SecretTest123!"},
            environ_base={"REMOTE_ADDR": ip},
        )
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return {"X-CSRF-Token": response.get_json()["csrf"]}

    def create_variety(self, headers, name="Тестовый сорт", in_stock=True):
        response = self.client.post("/api/admin/varieties", json={
            "name": name,
            "description": "Первый абзац.\n\nВторой абзац.",
            "in_stock": in_stock,
        }, headers=headers)
        self.assertIn(response.status_code, (200, 201), response.get_data(as_text=True))
        return response.get_json()["variety"]

    def test_public_pages_metadata_and_empty_catalog(self):
        for path in ("/", "/my-list", "/admin"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            html = response.get_data(as_text=True)
            self.assertIn("<title>", html)
            self.assertIn('name="description"', html)
            self.assertIn('lang="ru"', html)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertIn("Content-Security-Policy", response.headers)
            if path == "/":
                self.assertIn('data-group-mode="name"', html)
                self.assertIn('data-group-mode="number"', html)
        self.assertEqual(self.client.get("/cart").status_code, 301)
        session_probe = self.client.get("/api/admin/session")
        self.assertEqual(session_probe.status_code, 200)
        self.assertFalse(session_probe.get_json()["authenticated"])
        self.assertEqual(self.client.get("/api/admin/varieties").status_code, 401)

    def test_seed_full_collection_grouping_and_idempotent_import(self):
        root = Path(self.temp_dir.name) / "seeded"
        upload_root = root / "uploads"
        app = create_app({
            "TESTING": True,
            "DATABASE": root / "seed.sqlite3",
            "DATA_DIR": root,
            "UPLOAD_DIR": upload_root,
            "SOURCE_PHOTOS_DIR": Path.cwd() / "Фото цветов",
            "SEED_DEMO": True,
        })
        client = app.test_client()
        data = client.get("/api/public/bootstrap").get_json()
        items = data["varieties"]
        settings = data["settings"]
        self.assertEqual(settings["site_name"], "volirigri_flowers")
        self.assertEqual(settings["telegram_url"], "https://t.me/ivolga2807")
        self.assertEqual(settings["whatsapp_url"], "https://wa.me/79054751848")
        self.assertEqual(settings["instagram_url"], "https://www.instagram.com/volirigri_flowers")
        self.assertEqual(settings["max_url"], "https://max.ru/u/f9LHodD0cOJ0pltWjpQsnpIJ3C5Js5eu5yBKWy-vOmfiyMXvqL5_n6oMbPc")
        self.assertEqual(len(items), 68)
        self.assertEqual(sum(v["photo_count"] for v in items), 168)
        names = [v["name"] for v in items]
        self.assertEqual(names, sorted(names, key=str.casefold))
        self.assertIn("ЮВ-Даная", names)
        self.assertNotIn("ЮФ-Даная", names)
        self.assertIn("70", names)
        self.assertIn("17", names)
        self.assertTrue(any(not v["in_stock"] for v in items))
        # Свежая база берёт начальный снимок наличия из initial_seed_state.json, а не зашитый старый демо-флаг.
        self.assertFalse(next(v for v in items if v["name"] == "Princess Philippa")["in_stock"])
        self.assertTrue(next(v for v in items if v["name"] == "Australian Pink Rosebud")["in_stock"])

        # Карточки без подтверждённого названия имеют просто номер и не дублируют его плашкой сверху.
        card_70 = next(v for v in items if v["name"] == "70")
        self.assertFalse(card_70["show_number"])
        detail_70 = client.get(card_70["url"]).get_data(as_text=True)
        self.assertNotIn("Розебуда крупная", detail_70)
        self.assertIn("data-description-block hidden", detail_70)
        out_item = next(v for v in items if not v["in_stock"])
        self.assertIn("Нет в наличии", client.get(out_item["url"]).get_data(as_text=True))

        # Поиск понимает и «№ 48», и просто номер/код.
        by_num = client.get("/api/public/bootstrap?q=%E2%84%96%2048").get_json()["varieties"]
        self.assertEqual([v["name"] for v in by_num], ["Australian Pink Rosebud"])
        code_num = client.get("/api/public/bootstrap?q=9u").get_json()["varieties"]
        self.assertTrue(any(v["name"] == "Rosebud Supreme" for v in code_num))

        # Группировка по названию и по номеру: серверные секции и клиентские правила совпадают.
        name_groups = group_varieties(items, "name")
        self.assertEqual(name_groups[-1][0], "№")
        self.assertEqual(len(name_groups[-1][1]), sum(1 for v in items if not v["name"][0].isalpha()))
        num_groups = group_varieties(items, "number")
        self.assertEqual(num_groups[0][0], "№ 0–9")
        num_api = client.get("/api/public/bootstrap?group=number").get_json()["varieties"]
        nums = [int(__import__("re").search(r"\d+", v["catalog_number"]).group(0)) for v in num_api if __import__("re").search(r"\d+", v["catalog_number"])]
        self.assertEqual(nums, sorted(nums))

        html = client.get("/").get_data(as_text=True)
        self.assertEqual(html.count('data-messenger-link='), 8)
        self.assertIn('href="https://www.instagram.com/volirigri_flowers"', html)
        self.assertIn('data-variety-card=', html)
        self.assertEqual(html.count('data-variety-card='), 68)
        self.assertIn('catalog-group-heading', html)
        self.assertNotIn("Br100", html)

        # Повторный запуск импорта в уже наполненную БД ничего не добавляет и не удаляет.
        conn = connect(root / "seed.sqlite3")
        try:
            second = import_collection_into_db(conn, upload_root, Path.cwd() / "Фото цветов", fresh=False)
        finally:
            conn.close()
        self.assertEqual(second["created_varieties"], 0)
        self.assertEqual(second["photos_added"], 0)
        self.assertEqual(second["photos_removed_duplicates"], 0)

    def test_catalog_number_crud_and_validation(self):
        headers = self.login()
        create = self.client.post("/api/admin/varieties", json={
            "name": "Номерной сорт", "catalog_number": "48", "description": "Текст", "in_stock": True
        }, headers=headers)
        self.assertEqual(create.status_code, 201)
        v = create.get_json()["variety"]
        self.assertEqual(v["catalog_number"], "48")
        self.assertTrue(v["show_number"])
        found = self.client.get("/api/public/bootstrap?q=%E2%84%96%2048").get_json()["varieties"]
        self.assertEqual(len(found), 1)
        bad = self.client.put(f"/api/admin/varieties/{v['id']}", json={"catalog_number": "<script>"}, headers=headers)
        self.assertEqual(bad.status_code, 400)

    def test_login_csrf_origin_and_rate_limit(self):
        wrong = self.client.post("/api/admin/login", json={"login": "owner", "password": "bad"},
                                 environ_base={"REMOTE_ADDR": "10.10.10.9"})
        self.assertEqual(wrong.status_code, 401)

        for attempt in range(5):
            response = self.client.post("/api/admin/login", json={"login": "owner", "password": f"wrong-{attempt}"},
                                        environ_base={"REMOTE_ADDR": "10.10.10.50"})
            self.assertEqual(response.status_code, 401)
        blocked = self.client.post("/api/admin/login", json={"login": "owner", "password": "SecretTest123!"},
                                   environ_base={"REMOTE_ADDR": "10.10.10.50"})
        self.assertEqual(blocked.status_code, 429)
        self.assertIn("Retry-After", blocked.headers)

        headers = self.login("10.10.10.60")
        self.assertEqual(self.client.post("/api/admin/varieties", json={"name": "X"}, headers={"Origin": "https://evil.example", **headers}).status_code, 403)
        no_csrf = self.client.post("/api/admin/varieties", json={"name": "X"})
        self.assertEqual(no_csrf.status_code, 403)
        ok = self.client.post("/api/admin/varieties", json={"name": "Сорт А"}, headers=headers)
        self.assertEqual(ok.status_code, 201)

        self.client.post("/api/admin/logout", headers=headers)
        self.assertEqual(self.client.get("/api/admin/varieties").status_code, 401)

    def test_crud_live_events_availability_and_escaping(self):
        headers = self.login()
        start_version = self.client.get("/api/public/version").get_json()["version"]

        a = self.create_variety(headers, "Яблочный", True)
        b = self.create_variety(headers, "Абрикосовый", False)
        version_a = self.client.get("/api/public/bootstrap").get_json()["version"]
        self.assertGreaterEqual(version_a, start_version + 2)

        catalog = self.client.get("/api/public/bootstrap").get_json()["varieties"]
        self.assertEqual([v["name"] for v in catalog], ["Абрикосовый", "Яблочный"])
        self.assertEqual(len(self.client.get("/api/public/bootstrap?only_in_stock=1").get_json()["varieties"]), 1)
        self.assertEqual(self.client.get("/api/public/bootstrap?q=яблоч").get_json()["varieties"][0]["id"], a["id"])

        # Один клик админа меняет публичный JSON и страницу сорта сразу.
        toggle = self.client.patch(f"/api/admin/varieties/{b['id']}/availability", json={"in_stock": True}, headers=headers)
        self.assertEqual(toggle.status_code, 200)
        self.assertTrue(self.client.get(f"/api/varieties/{b['slug']}").get_json()["variety"]["in_stock"])
        self.assertIn("Есть в наличии", self.client.get(b["url"]).get_data(as_text=True))

        # Название с HTML выводится как текст, а не исполняется.
        update = self.client.put(f"/api/admin/varieties/{a['id']}", json={
            "name": "<b>Не HTML</b>", "description": "Абзац один\n\nАбзац два", "in_stock": True
        }, headers=headers)
        self.assertEqual(update.status_code, 200)
        detail_html = self.client.get(a["url"]).get_data(as_text=True)
        self.assertIn("&lt;b&gt;Не HTML&lt;/b&gt;", detail_html)
        self.assertNotIn("<b>Не HTML</b>", detail_html)
        self.assertIn("<p>Абзац один</p>", detail_html)
        self.assertGreater(self.client.get("/api/public/bootstrap").get_json()["version"], version_a)

        duplicate = self.create_variety(headers, "Яблочный")
        self.assertNotEqual(duplicate["slug"], b["slug"])
        deleted = self.client.delete(f"/api/admin/varieties/{a['id']}", headers=headers)
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(self.client.get(a["url"]).status_code, 404)
        self.assertGreater(self.client.get("/api/public/version").get_json()["version"], version_a)

    def test_photo_upload_order_cover_delete_and_atomic_reject(self):
        headers = self.login()
        v = self.create_variety(headers)
        files = [
            (io.BytesIO(image_bytes("JPEG", (200, 30, 30))), "1.jpg"),
            (io.BytesIO(image_bytes("PNG", (30, 160, 90))), "2.png"),
            (io.BytesIO(image_bytes("JPEG", (80, 70, 180))), "3.jpg"),
        ]
        uploaded = self.client.post(
            f"/api/admin/varieties/{v['id']}/photos",
            data={"photos": files},
            content_type="multipart/form-data",
            headers=headers,
        )
        self.assertEqual(uploaded.status_code, 201, uploaded.get_data(as_text=True))
        photos = uploaded.get_json()["variety"]["photos"]
        self.assertEqual(len(photos), 3)
        self.assertTrue(all(p["large"].endswith(".webp") for p in photos))
        for p in photos:
            response = self.client.get(p["thumb"])
            self.assertEqual(response.status_code, 200)
            response.close()

        # Смешанная пачка с повреждённым файлом не оставляет частично загруженных снимков.
        bad_batch = self.client.post(
            f"/api/admin/varieties/{v['id']}/photos",
            data={"photos": [(io.BytesIO(image_bytes()), "ok.jpg"), (io.BytesIO(b"not an image"), "broken.jpg")]},
            content_type="multipart/form-data",
            headers=headers,
        )
        self.assertEqual(bad_batch.status_code, 400)
        after_bad = self.client.get(f"/api/admin/varieties/{v['id']}", headers=headers).get_json()["variety"]
        self.assertEqual(len(after_bad["photos"]), 3)

        # Третье фото делаем обложкой: его путь появляется первым в публичной карточке.
        ids = [p["id"] for p in photos]
        reordered = [ids[2], ids[0], ids[1]]
        order = self.client.put(f"/api/admin/varieties/{v['id']}/photos/order", json={"photo_ids": reordered}, headers=headers)
        self.assertEqual(order.status_code, 200)
        public_item = next(x for x in self.client.get("/api/public/bootstrap").get_json()["varieties"] if x["id"] == v["id"])
        self.assertEqual(public_item["cover"]["id"], ids[2])

        first_large_url = photos[0]["large"]
        removed = self.client.delete(f"/api/admin/photos/{ids[0]}", headers=headers)
        self.assertEqual(removed.status_code, 200)
        remaining = removed.get_json()["variety"]["photos"]
        self.assertEqual([p["id"] for p in remaining], [ids[2], ids[1]])
        self.assertEqual(self.client.get(first_large_url).status_code, 404)

        wrong_order = self.client.put(f"/api/admin/varieties/{v['id']}/photos/order", json={"photo_ids": [ids[2]]}, headers=headers)
        self.assertEqual(wrong_order.status_code, 409)

        variety_folder = self.uploads / "varieties" / str(v["id"])
        self.client.delete(f"/api/admin/varieties/{v['id']}", headers=headers)
        self.assertFalse(variety_folder.exists())

    def test_settings_and_password_change(self):
        headers = self.login("10.20.0.1")
        bad = self.client.put("/api/admin/settings", json={
            "site_name": "Мои пеларгонии", "telegram_url": "javascript:alert(1)",
            "whatsapp_url": "https://wa.me/79990000000", "max_url": "https://max.ru/test"
        }, headers=headers)
        self.assertEqual(bad.status_code, 400)

        saved = self.client.put("/api/admin/settings", json={
            "site_name": "Мои пеларгонии", "telegram_url": "https://t.me/my_flowers",
            "whatsapp_url": "https://wa.me/79990000000", "max_url": "https://max.ru/my_flowers"
        }, headers=headers)
        self.assertEqual(saved.status_code, 200)
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("Мои пеларгонии", html)
        self.assertIn("https://t.me/my_flowers", html)

        shorthand = self.client.put("/api/admin/settings", json={
            "site_name": "volirigri_flowers", "telegram_url": "@ivolga2807",
            "whatsapp_url": "wa.me/79054751848", "instagram_url": "@volirigri_flowers",
            "max_url": "https://max.ru/u/f9LHodD0cOJ0pltWjpQsnpIJ3C5Js5eu5yBKWy-vOmfiyMXvqL5_n6oMbPc"
        }, headers=headers)
        self.assertEqual(shorthand.status_code, 200, shorthand.get_data(as_text=True))
        clean_s = shorthand.get_json()["settings"]
        self.assertEqual(clean_s["telegram_url"], "https://t.me/ivolga2807")
        self.assertEqual(clean_s["whatsapp_url"], "https://wa.me/79054751848")
        self.assertEqual(clean_s["instagram_url"], "https://www.instagram.com/volirigri_flowers")
        self.assertEqual(clean_s["max_url"], "https://max.ru/u/f9LHodD0cOJ0pltWjpQsnpIJ3C5Js5eu5yBKWy-vOmfiyMXvqL5_n6oMbPc")
        home_html = self.client.get("/").get_data(as_text=True)
        self.assertIn('href="https://www.instagram.com/volirigri_flowers"', home_html)
        bad_inst = self.client.put("/api/admin/settings", json={"instagram_url": "javascript:alert(1)"}, headers=headers)
        self.assertEqual(bad_inst.status_code, 400)

        changed = self.client.post("/api/admin/password", json={
            "current_password": "SecretTest123!", "new_password": "NewStrongPass2026"
        }, headers=headers)
        self.assertEqual(changed.status_code, 200)
        self.client.post("/api/admin/logout", headers=headers)
        old_login = self.client.post("/api/admin/login", json={"login": "owner", "password": "SecretTest123!"})
        new_login = self.client.post("/api/admin/login", json={"login": "owner", "password": "NewStrongPass2026"})
        self.assertEqual(old_login.status_code, 401)
        self.assertEqual(new_login.status_code, 200)


if __name__ == "__main__":
    unittest.main()
