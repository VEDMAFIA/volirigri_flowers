"""Проверка уже опубликованного сайта на GitHub Pages в реальном браузере (не меняет main)."""
import os
import subprocess
from pathlib import Path
from urllib.parse import urljoin

from playwright.sync_api import expect, sync_playwright

BASE = os.getenv("PAGES_URL", "https://vedmafia.github.io/volirigri_flowers/")
EDGE_PATH = os.getenv("EDGE_PATH", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
GH_PATH = os.getenv("GH_PATH", r"C:\Users\46AD~1\AppData\Local\Temp\gh-cli-portable\bin\gh.exe")


def main():
    env = dict(
        os.environ,
        GH_CONFIG_DIR=r"C:\Users\46AD~1\AppData\Local\Temp\gh-volirigri-config",
        GIT_CONFIG_GLOBAL=r"C:\Users\46AD~1\AppData\Local\Temp\gh-volirigri-gitconfig",
    )
    token = subprocess.check_output([GH_PATH, "auth", "token"], env=env, text=True, stderr=subprocess.DEVNULL).strip()

    bad_http, api_calls, js_errors = [], [], []
    with sync_playwright() as p:
        launch = {"headless": True, "args": ["--no-proxy-server"]}
        if Path(EDGE_PATH).exists():
            launch["executable_path"] = EDGE_PATH
        b = p.chromium.launch(**launch)
        ctx = b.new_context(viewport={"width": 1440, "height": 1000}, permissions=["clipboard-read", "clipboard-write"])
        page = ctx.new_page()
        page.on("response", lambda r: bad_http.append((r.status, r.url)) if r.status >= 400 else None)
        page.on("request", lambda r: api_calls.append(r.url) if ("127.0.0.1" in r.url or "localhost" in r.url or "/api/" in r.url) else None)
        page.on("pageerror", lambda e: js_errors.append(str(e)))

        r = page.goto(BASE, wait_until="domcontentloaded")
        assert r.status == 200, r.status
        expect(page.locator(".variety-card")).to_have_count(68)
        expect(page.locator("header [data-site-name]")).to_have_text("volirigri_flowers")
        assert page.title() == "Каталог сортов — volirigri_flowers", page.title()
        page.wait_for_timeout(1200)
        assert page.locator(".variety-card img").evaluate_all("imgs => imgs.slice(0,3).every(i => i.complete && i.naturalWidth > 0)")
        assert page.locator("header [data-messenger-link='instagram']").get_attribute("href") == "https://www.instagram.com/volirigri_flowers"
        assert page.locator("header [data-messenger-link='max']").get_attribute("href") == "https://max.ru/u/f9LHodD0cOJ0pltWjpQsnpIJ3C5Js5eu5yBKWy-vOmfiyMXvqL5_n6oMbPc"

        page.fill("#catalog-search", "№ 48")
        expect(page.locator(".variety-card")).to_have_count(1)
        page.fill("#catalog-search", "")
        page.locator('[data-group-mode="number"]').click()
        assert page.locator(".catalog-group-heading h2").first.inner_text() == "№ 0–9"
        page.locator('[data-group-mode="name"]').click()

        page.locator(".variety-card [data-add-button]").nth(0).click()
        page.locator(".variety-card [data-add-button]").nth(1).click()
        assert page.locator("[data-cart-count]").inner_text() == "2"
        page.locator("[data-cart-link]").first.click()
        page.wait_for_url("**/my-list/**")
        page.wait_for_selector(".list-row")
        assert page.locator(".list-row").count() == 2

        page.goto(BASE, wait_until="domcontentloaded")
        page.locator(".card-title a").first.click()
        page.wait_for_url("**/sort/**")
        page.wait_for_selector(".variety-detail")
        assert page.locator("link[rel='stylesheet']").first.evaluate("el => el.sheet !== null")
        thumbs = page.locator("[data-gallery-thumb]")
        if thumbs.count() > 1:
            src_before = page.locator("[data-gallery-main]").get_attribute("src")
            thumbs.nth(1).click()
            assert page.locator("[data-gallery-main]").get_attribute("src") != src_before
        print("Страница сорта на Pages открылась:", page.url, flush=True)

        m = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        mp = m.new_page()
        mp.goto(BASE, wait_until="domcontentloaded")
        expect(mp.locator(".variety-card")).to_have_count(68)
        mp.wait_for_timeout(700)
        cols = mp.locator("[data-catalog-grid]").evaluate("el => getComputedStyle(el).gridTemplateColumns.split(' ').length")
        assert cols == 2 and not mp.evaluate("document.documentElement.scrollWidth > window.innerWidth")

        admin = ctx.new_page()
        admin.on("pageerror", lambda e: js_errors.append("admin: " + str(e)))
        admin.goto(BASE + "admin/", wait_until="domcontentloaded")
        admin.fill('[data-st-login-form] [name="token"]', token)
        admin.locator("[data-st-login-submit]").click()
        admin.wait_for_selector("[data-st-panel]:not([hidden])", timeout=30000)
        expect(admin.locator(".admin-variety-row")).to_have_count(68)
        # Проверяем описания на живом публичном сайте: у названного — 4 абзаца, у номерного — скрытый блок.
        catalog_json = page.request.get(BASE + "data/catalog.json").json()
        named_v = next(v for v in catalog_json["varieties"] if v["slug"] == "anita-anita")
        code_v = next(v for v in catalog_json["varieties"] if not v["description"])
        page.goto(urljoin(BASE, named_v["url"]), wait_until="domcontentloaded")
        page.wait_for_selector(".variety-detail")
        assert page.locator("[data-variety-description] p").count() == 4
        assert page.locator("[data-description-block]").is_visible()
        page.goto(urljoin(BASE, code_v["url"]), wait_until="domcontentloaded")
        page.wait_for_selector(".variety-detail")
        assert page.locator("[data-description-block]").is_hidden(), "У номерного сорта блок описания виден"
        assert page.locator("[data-variety-description] p").count() == 0

        admin.locator('[data-st-tab="settings"]').click()
        assert admin.locator('[data-st-settings-form] [name="site_name"]').input_value() == "volirigri_flowers"
        assert admin.locator('[data-st-settings-form] [name="instagram_url"]').input_value() == "https://www.instagram.com/volirigri_flowers"

        # Сохраним скриншоты во временную папку вне репозитория.
        shots = Path(os.environ.get("TEMP", "/tmp")) / "pages-verify-shots"
        shots.mkdir(exist_ok=True)
        page.goto(BASE, wait_until="domcontentloaded")
        page.wait_for_timeout(800)
        page.screenshot(path=str(shots / "public-desktop.png"), full_page=False)
        mp.screenshot(path=str(shots / "public-mobile.png"), full_page=False)
        admin.locator('[data-st-tab="varieties"]').click()
        admin.screenshot(path=str(shots / "admin-list.png"), full_page=False)

        write_test = admin.evaluate(JS_GIT_CHECK, token)
        print("Запись Git Data API с домена Pages:", write_test, flush=True)
        assert write_test["refCreate"] == 201 and write_test["refDelete"] == 204, write_test

        assert not api_calls, f"Обращения витрины к бэкенду: {api_calls[:5]}"
        assert not js_errors, js_errors
        assert not bad_http, bad_http[:10]
        b.close()
    print(f"Скриншоты для просмотра: {shots}", flush=True)
    print("ЖИВОЙ публичный сайт на GitHub Pages и онлайн-админка полностью проверены!", flush=True)


JS_GIT_CHECK = """async (token) => {
  const H = (extra={}) => ({Authorization: `Bearer ${token}`, 'X-GitHub-Api-Version': '2022-11-28', ...extra});
  const repo = 'VEDMAFIA/volirigri_flowers';
  const refName = `pages-cors-check-${Date.now()}`;
  const headSha = (await (await fetch(`https://api.github.com/repos/${repo}/git/ref/heads/main`, {headers: H(), credentials:'omit'})).json()).object.sha;
  const baseTree = (await (await fetch(`https://api.github.com/repos/${repo}/git/commits/${headSha}`, {headers: H(), credentials:'omit'})).json()).tree.sha;
  const tree = await (await fetch(`https://api.github.com/repos/${repo}/git/trees`, {method:'POST', headers: H({'Content-Type':'application/json'}), body: JSON.stringify({base_tree: baseTree, tree:[{path:'pages_cors_check.txt', mode:'100644', type:'blob', content:'ok from pages'}]})})).json();
  const cm = await (await fetch(`https://api.github.com/repos/${repo}/git/commits`, {method:'POST', headers: H({'Content-Type':'application/json'}), body: JSON.stringify({message:'temp pages CORS check', tree: tree.sha, parents:[headSha]})})).json();
  const refR = await fetch(`https://api.github.com/repos/${repo}/git/refs`, {method:'POST', headers: H({'Content-Type':'application/json'}), body: JSON.stringify({ref: `refs/heads/${refName}`, sha: cm.sha})});
  const delR = await fetch(`https://api.github.com/repos/${repo}/git/refs/heads/${refName}`, {method:'DELETE', headers: H(), credentials:'omit'});
  return {refCreate: refR.status, refDelete: delR.status};
}"""


if __name__ == "__main__":
    main()
