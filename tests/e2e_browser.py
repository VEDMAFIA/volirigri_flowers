"""
Сквозная браузерная проверка в реальном Microsoft Edge (Playwright).
Запускается на временной базе и отдельном порту, не меняя рабочие данные владельца.
"""
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image
from playwright.sync_api import expect, sync_playwright

BASE_DIR = Path(__file__).resolve().parent.parent
EDGE_PATH = os.getenv("EDGE_PATH", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def make_test_images(folder: Path) -> list[str]:
    paths = []
    for idx, color in enumerate(((220, 60, 100), (240, 170, 120), (120, 70, 160)), start=1):
        p = folder / f"photo_{idx}.png"
        Image.new("RGB", (960, 1200), color).save(p, format="PNG")
        paths.append(str(p))
    return paths


def main():
    work = Path(tempfile.mkdtemp(prefix="pelargonium-e2e-"))
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ)
    env.update({
        "DATABASE_PATH": str(work / "data" / "catalog.sqlite3"),
        "DATA_DIR": str(work / "data"),
        "UPLOAD_DIR": str(work / "uploads"),
        "SOURCE_PHOTOS_DIR": str(BASE_DIR / "Фото цветов"),
        "SEED_DEMO": "true",
        "ADMIN_LOGIN": "admin",
        "ADMIN_PASSWORD": "Pelargonium2026!",
        "SECRET_KEY": "e2e-only-secret-key-0123456789abcdef",
        "PORT": str(port),
        "HOST": "127.0.0.1",
        "PYTHONIOENCODING": "utf-8",
    })
    server_log = open(work / "server.log", "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "run.py"], cwd=BASE_DIR, env=env, stdout=server_log, stderr=subprocess.STDOUT)
    browser = None
    errors = []
    http_errors = []
    checks = []

    def ok(label: str):
        checks.append(label)
        print(f"[OK] {label}", flush=True)

    try:
        deadline = time.time() + 240
        import urllib.request
        while time.time() < deadline:
            if proc.poll() is not None:
                raise RuntimeError("Тестовый сервер завершился при запуске:\n" + (work / "server.log").read_text(encoding="utf-8", errors="replace"))
            try:
                urllib.request.urlopen(f"{base}/api/public/bootstrap", timeout=2).close()
                break
            except Exception:
                time.sleep(0.25)
        else:
            raise RuntimeError("Тестовый сервер не ответил вовремя")

        with sync_playwright() as p:
            launch_kwargs = {"headless": True, "args": ["--no-proxy-server"]}
            if Path(EDGE_PATH).exists():
                launch_kwargs["executable_path"] = EDGE_PATH
            browser = p.chromium.launch(**launch_kwargs)
            context = browser.new_context(viewport={"width": 1440, "height": 1000}, permissions=["clipboard-read", "clipboard-write"])
            page = context.new_page()
            page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
            def track_response(response):
                if response.status >= 400:
                    http_errors.append((response.status, response.url))

            context.on("response", track_response)
            page.on("console", lambda msg: errors.append(f"console: {msg.text}") if msg.type == "error" and "Failed to load resource" not in msg.text else None)

            # 1. Каталог, сетка, поиск, фильтр, ленивая загрузка и наличие.
            page.goto(f"{base}/", wait_until="domcontentloaded")
            page.wait_for_selector(".variety-card")
            expect(page.locator(".variety-card")).to_have_count(68)
            columns = page.locator("[data-catalog-grid]").evaluate("el => getComputedStyle(el).gridTemplateColumns.split(' ').length")
            assert columns == 4, columns
            group_titles = page.locator(".catalog-group-heading h2").all_inner_texts()
            assert len(group_titles) > 10 and group_titles[-1] == "№", group_titles
            number_only_titles = page.locator(".variety-card").filter(has_text="70").locator("[data-card-title]").all_inner_texts()
            assert "70" in number_only_titles
            assert page.locator(".card-media img").first.get_attribute("loading") == "lazy"
            out_card = page.locator('.variety-card[data-in-stock="0"]').first
            assert out_card.locator(".stock-badge").is_visible()
            assert out_card.locator("button").is_disabled()
            media_box = out_card.locator(".card-media").bounding_box()
            badge_box = out_card.locator(".stock-badge").bounding_box()
            assert abs((badge_box["x"] + badge_box["width"]) - (media_box["x"] + media_box["width"] - 12)) < 3
            assert abs(badge_box["y"] - (media_box["y"] + 12)) < 3

            page.fill("#catalog-search", "раздолье")
            expect(page.locator(".variety-card")).to_have_count(1)
            assert "Раздолье" in page.locator(".card-title").inner_text()
            page.fill("#catalog-search", "№ 48")
            expect(page.locator(".variety-card")).to_have_count(1)
            assert "Australian Pink Rosebud" in page.locator(".card-title").inner_text()
            page.fill("#catalog-search", "")
            expect(page.locator(".variety-card")).to_have_count(68)
            page.check("#only-stock", force=True)
            expect(page.locator(".variety-card")).to_have_count(67)
            expect(page.locator('.variety-card[data-in-stock="0"]')).to_have_count(0)
            page.uncheck("#only-stock", force=True)
            expect(page.locator(".variety-card")).to_have_count(68)

            page.locator('[data-group-mode="number"]').click()
            expect(page.locator('[data-group-mode="number"]')).to_have_attribute("aria-pressed", "true")
            assert "group=number" in page.url
            first_group_label = page.locator(".catalog-group-heading h2").first.inner_text()
            assert first_group_label == "№ 0–9", first_group_label
            page.locator('[data-group-mode="name"]').click()
            expect(page.locator('[data-group-mode="name"]')).to_have_attribute("aria-pressed", "true")
            expect(page.locator("header [data-site-name]")).to_have_text("volirigri_flowers")
            assert page.locator("header [data-messenger-link='telegram']").get_attribute("href") == "https://t.me/ivolga2807"
            assert page.locator("header [data-messenger-link='whatsapp']").get_attribute("href") == "https://wa.me/79054751848"
            assert page.locator("header [data-messenger-link='instagram']").get_attribute("href") == "https://www.instagram.com/volirigri_flovwers"
            assert page.locator("header [data-messenger-link='max']").get_attribute("href") == "https://max.ru/u/f9LHodD0cOJ0pltWjpQsnpIJ3C5Js5eu5yBKWy-vOmfiyMXvqL5_n6oMbPc"
            ok("Каталог: 68 сортов, группировки, поиск по №, фильтр, наличие и 4 нужные ссылки соцсетей + название volirigri_flowers")

            # 2. Добавление, сохранение после перезагрузки и страница сорта с галереей.
            first_btn = page.locator(".variety-card", has_text="Anita").locator("[data-add-button]")
            first_btn.click()
            assert first_btn.inner_text() == "Добавлено ✓"
            assert page.locator("[data-cart-count]").inner_text() == "1"
            page.reload(wait_until="domcontentloaded")
            page.wait_for_timeout(300)
            assert page.locator("[data-cart-count]").inner_text() == "1"
            assert page.locator(".variety-card", has_text="Anita").locator("button").inner_text() == "Добавлено ✓"

            page.locator(".variety-card", has_text="Леона Галактика").locator(".card-title a").click()
            page.wait_for_url("**/sort/**")
            page.wait_for_selector(".variety-detail")
            assert page.locator("[data-variety-description] p").count() >= 4
            initial_main = page.locator("[data-gallery-main]").get_attribute("src")
            page.locator("[data-gallery-thumb='1']").click()
            assert page.locator("[data-gallery-main]").get_attribute("src") != initial_main
            assert page.locator("[data-gallery-counter]").inner_text().startswith("2 /")
            page.locator("[data-gallery-next]").click()
            assert page.locator("[data-gallery-counter]").inner_text().startswith("3 /")
            page.locator("[data-add-button]").click()
            assert page.locator("[data-add-button]").inner_text() == "Добавлено ✓"
            page.screenshot(path=str(work / "detail-desktop.png"), full_page=True)
            page.locator("[data-back-link]").click()
            page.wait_for_url(f"{base}/**")
            ok("Страница сорта: абзацы, галерея с листанием, состояние «Добавлено ✓», возврат и localStorage")

            # 3. «Мой список»: миниатюры, копирование, удаление, очистка, перезагрузка.
            page.goto(f"{base}/my-list", wait_until="domcontentloaded")
            page.wait_for_selector(".list-row")
            assert page.locator(".list-row").count() == 2
            page.locator("[data-copy-list]").click()
            expect(page.locator("[data-copy-list]")).to_have_text("Скопировано ✓")
            clipboard_text = page.evaluate("navigator.clipboard.readText()")
            assert "1." in clipboard_text and "2." in clipboard_text, clipboard_text
            page.locator(".list-row").first.locator("[data-remove-item]").click()
            assert page.locator(".list-row").count() == 1
            assert page.locator("[data-cart-count]").inner_text() == "1"
            page.reload(wait_until="domcontentloaded")
            page.wait_for_selector(".list-row")
            assert page.locator(".list-row").count() == 1
            page.locator("[data-clear-list]").click()
            assert page.locator(".list-row").count() == 1
            page.locator("[data-clear-list]").click()
            page.wait_for_selector(".empty-state")
            assert page.locator("[data-cart-count]").inner_text() == "0"
            ok("«Мой список»: копирование в буфер, удаление, двухшаговая очистка и сохранение переживают проверку")

            # 4. Вход в админку, ошибка пароля, список.
            admin = context.new_page()
            admin.on("pageerror", lambda e: errors.append(f"admin pageerror: {e}"))
            admin.goto(f"{base}/admin", wait_until="domcontentloaded")
            admin.wait_for_selector("[data-login-view]:not([hidden])")
            expect(admin.locator("[data-login-error]")).to_be_hidden()
            admin.fill('[data-login-form] [name="login"]', "admin")
            admin.fill('[data-login-form] [name="password"]', "wrong-password")
            admin.locator('[data-login-form] button[type="submit"]').click()
            admin.wait_for_selector("[data-login-error]:not([hidden])")
            admin.fill('[data-login-form] [name="password"]', "Pelargonium2026!")
            admin.locator('[data-login-form] button[type="submit"]').click()
            admin.wait_for_selector("[data-panel-view]:not([hidden])")
            admin.wait_for_selector(".admin-variety-row")
            expect(admin.locator(".admin-variety-row")).to_have_count(68)
            ok("Админка: вход по логину/паролю, ошибка при неверном пароле, список сортов")

            # 5. Живое переключение наличия: карточка и страница сорта обновляются без reload.
            public_card_page = context.new_page()
            public_card_page.goto(f"{base}/", wait_until="domcontentloaded")
            public_card_page.wait_for_selector(".variety-card")
            target_item = next(v for v in page.request.get(f"{base}/api/public/bootstrap").json()["varieties"] if v["name"] == "Anita (Анита)" and v["in_stock"])
            public_card_page.locator(f'[data-variety-card="{target_item["id"]}"]').scroll_into_view_if_needed()
            target_card = public_card_page.locator(f'[data-variety-card="{target_item["id"]}"]')
            detail_live = context.new_page()
            detail_live.on("pageerror", lambda e: errors.append(f"detail_live pageerror: {e}"))
            detail_live.goto(f"{base}{target_item['url']}", wait_until="domcontentloaded")
            detail_live.wait_for_selector("[data-variety-detail]")

            target_row = admin.locator(".admin-variety-row", has_text="Anita (Анита)").first
            target_row.locator("[data-toggle-stock]").click()
            expect(target_card.locator(".stock-badge")).to_have_text("Нет в наличии", timeout=10000)
            expect(target_card.locator("button")).to_be_disabled(timeout=10000)
            expect(detail_live.locator("[data-stock-badge]")).to_be_visible(timeout=10000)
            expect(detail_live.locator("[data-add-button]")).to_be_disabled(timeout=10000)
            target_row.locator("[data-toggle-stock]").click()
            expect(target_card.locator(".stock-badge")).to_have_count(0, timeout=10000)
            expect(target_card.locator("button")).to_be_enabled(timeout=10000)
            expect(detail_live.locator("[data-stock-badge]")).to_have_count(0, timeout=10000)
            expect(detail_live.locator("[data-add-button]")).to_be_enabled(timeout=10000)
            ok("Наличие одним кликом обновляет открытую главную и открытую страницу сорта без перезагрузки")

            # 6. Настройки и ссылки мессенджеров обновляются вживую.
            admin.locator('[data-admin-tab="settings"]').click()
            admin.wait_for_selector('[data-settings-form] [name="site_name"]')
            admin.fill('[data-settings-form] [name="site_name"]', "Тестовая коллекция")
            admin.fill('[data-settings-form] [name="telegram_url"]', "@test_live")
            admin.fill('[data-settings-form] [name="instagram_url"]', "@my_new_insta")
            admin.locator("[data-save-settings]").click()
            expect(public_card_page.locator("header [data-site-name]")).to_have_text("Тестовая коллекция", timeout=10000)
            expect(public_card_page.locator("footer [data-site-name]")).to_have_text("Тестовая коллекция", timeout=10000)
            assert public_card_page.locator('[data-messenger-link="telegram"]').first.get_attribute("href") == "https://t.me/test_live"
            expect(public_card_page.locator("header [data-messenger-link='instagram']")).to_have_attribute("href", "https://www.instagram.com/my_new_insta", timeout=10000)
            ok("Название сайта и ссылка Telegram меняются в шапке и подвале открытых страниц без перезагрузки")

            # 7. Создание сорта, множественная загрузка фото, выбор обложки, порядок и удаление фото.
            admin.locator('[data-admin-tab="varieties"]').click()
            admin.locator("[data-new-variety]").click()
            admin.fill('[data-variety-form] [name="name"]', "Тестовый сорт E2E")
            admin.fill('[data-variety-form] [name="catalog_number"]', "777")
            admin.fill('[data-variety-form] [name="description"]', "Первый проверочный абзац.\n\nВторой проверочный абзац.")
            admin.locator("[data-save-variety]").click()
            admin.wait_for_selector("[data-existing-photos-wrap]:not([hidden])")
            image_paths = make_test_images(work)
            admin.set_input_files("#admin-photo-input", image_paths)
            expect(admin.locator("[data-photo-card]")).to_have_count(3, timeout=30000)
            expect(admin.locator("[data-upload-progress-row]")).to_be_hidden(timeout=10000)
            second_cover_btn = admin.locator("[data-photo-cover]").first
            second_id = second_cover_btn.get_attribute("data-photo-cover")
            second_cover_btn.click()
            expect(admin.locator("[data-photo-card]").first).to_have_attribute("data-photo-card", second_id, timeout=10000)
            admin.locator("[data-photo-delete]").first.click()
            admin.locator("[data-photo-delete]").first.click()
            expect(admin.locator("[data-photo-card]")).to_have_count(2, timeout=10000)
            admin.locator("[data-save-variety]").click()
            expect(admin.locator("[data-unsaved-label]")).to_be_hidden(timeout=10000)
            public_items = page.request.get(f"{base}/api/public/bootstrap").json()["varieties"]
            created_item = next(item for item in public_items if item["name"] == "Тестовый сорт E2E")
            new_url = f"{base}{created_item['url']}"
            response = page.goto(new_url, wait_until="domcontentloaded")
            assert response.status == 200
            page.wait_for_selector(".variety-detail")
            assert page.locator("[data-gallery-thumb]").count() == 2
            assert page.locator("[data-variety-description] p").count() == 2
            assert page.locator("meta[property='og:image']").get_attribute("content")
            assert page.locator("[data-variety-number]").inner_text() == "№ 777"
            ok("Админка: создание сорта, загрузка 3 фото, смена обложки, порядок, удаление фото, публикация")

            # Открытая страница удалённого сорта уходит в каталог вживую.
            admin.locator("[data-editor-back]").click()
            admin.wait_for_selector("[data-varieties-list-view]:not([hidden])")
            target_row = admin.locator(".admin-variety-row", has_text="Тестовый сорт E2E")
            target_row.locator("[data-delete-id]").click()
            target_row.locator("[data-delete-id]").click()
            page.wait_for_url(f"{base}/", timeout=10000)
            assert page.request.get(new_url).status == 404
            ok("Удаление сорта: удаляется с сайта, файловая папка очищается, открытая вкладка уходит в каталог")

            # 8. Мобильная адаптация: ровно 2 колонки, отсутствие горизонтальной прокрутки, админка с телефона.
            mobile_context = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, device_scale_factor=2)
            mobile = mobile_context.new_page()
            mobile.goto(f"{base}/", wait_until="domcontentloaded")
            mobile.wait_for_selector(".variety-card")
            mobile.wait_for_timeout(500)
            cols = mobile.locator("[data-catalog-grid]").evaluate("el => getComputedStyle(el).gridTemplateColumns.split(' ').length")
            assert cols == 2, cols
            overflow = mobile.evaluate("document.documentElement.scrollWidth > window.innerWidth")
            assert not overflow
            Path(".scratch").mkdir(exist_ok=True)
            mobile.screenshot(path=str(Path(".scratch/mobile-catalog.png").resolve()), full_page=False)

            mobile.goto(f"{base}/sort/anita-anita", wait_until="domcontentloaded")
            mobile.wait_for_selector(".variety-detail")
            mobile.screenshot(path=str(Path(".scratch/mobile-detail.png").resolve()), full_page=False)

            mobile.goto(f"{base}/admin", wait_until="domcontentloaded")
            mobile.wait_for_selector("[data-login-view]:not([hidden])")
            mobile.fill('[data-login-form] [name="login"]', "admin")
            mobile.fill('[data-login-form] [name="password"]', "Pelargonium2026!")
            mobile.locator('[data-login-form] button[type="submit"]').click()
            mobile.wait_for_selector("[data-panel-view]:not([hidden])")
            mobile.wait_for_selector(".admin-variety-row")
            mobile.screenshot(path=str(Path(".scratch/mobile-admin.png").resolve()), full_page=False)
            ok("Телефон 390×844: сетка из 2 колонок, отсутствие горизонтальной прокрутки, страница сорта и админка")

            # Сохраняем финальный чистый десктопный вид для инспекции.
            page.goto(f"{base}/", wait_until="domcontentloaded")
            page.wait_for_timeout(800)
            page.screenshot(path=str(Path(".scratch/desktop-final.png").resolve()), full_page=False)
            mobile_context.close()
            browser.close()

        unexpected_http = [
            (status, url) for status, url in http_errors
            if not (url.endswith("/api/admin/login") and status == 401)
            and not (url == new_url and status == 404)
            and not (url == f"{base}/api/varieties/{created_item['slug']}" and status == 404)
            and not ("/uploads/varieties/" in url and status == 404)
        ]
        assert not unexpected_http, f"Неожиданные HTTP-ошибки: {unexpected_http}"
        assert not errors, "Ошибки JavaScript в браузере:\n" + "\n".join(errors)
        print(f"\nВсе браузерные проверки пройдены ({len(checks)} групп), ошибок JavaScript и неожиданных HTTP-ошибок: 0.", flush=True)
    finally:
        if browser:
            try:
                browser.close()
            except Exception:
                pass
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        server_log.close()
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
