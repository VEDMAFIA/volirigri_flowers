"""
Проверка статической сборки GitHub Pages в реальном браузере на подпути /<repo>/.

Без аргументов проверяет только публичную статику. С --github-check дополнительно проверяет
CORS и Git Data API из браузера на временной ветке (main не изменяется, ветка удаляется).
"""
import argparse
import os
import subprocess
import threading
import urllib.parse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE_DIR = Path(__file__).resolve().parent.parent
EDGE_PATH = os.getenv("EDGE_PATH", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--site-dir", default=str(BASE_DIR / "_site_test"))
    parser.add_argument("--subpath", default="/volirigri_flowers")
    parser.add_argument("--github-check", action="store_true")
    parser.add_argument("--gh-path", default=r"C:\Users\46AD~1\AppData\Local\Temp\gh-cli-portable\bin\gh.exe")
    args = parser.parse_args()

    site_dir = Path(args.site_dir).resolve()
    subpath = args.subpath

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(site_dir), **kw)

        def translate_path(self, path):
            clean = urllib.parse.urlparse(path).path
            if clean == subpath or clean.startswith(subpath + "/"):
                clean = clean[len(subpath):] or "/"
            return super().translate_path(clean)

        def log_message(self, *a):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    token = ""
    if args.github_check:
        env = dict(os.environ, GH_CONFIG_DIR=r"C:\Users\46AD~1\AppData\Local\Temp\gh-volirigri-config",
                   GIT_CONFIG_GLOBAL=r"C:\Users\46AD~1\AppData\Local\Temp\gh-volirigri-gitconfig")
        token = subprocess.check_output([args.gh_path, "auth", "token"], env=env, text=True, stderr=subprocess.DEVNULL).strip()

    bad_http, api_calls, js_errors = [], [], []
    try:
        with sync_playwright() as p:
            launch = {"headless": True, "args": ["--no-proxy-server"]}
            if Path(EDGE_PATH).exists():
                launch["executable_path"] = EDGE_PATH
            b = p.chromium.launch(**launch)
            page = b.new_page(viewport={"width": 1440, "height": 1000})
            page.on("response", lambda r: bad_http.append((r.status, r.url)) if r.status >= 400 else None)
            page.on("request", lambda r: api_calls.append(r.url) if "/api/" in r.url else None)
            page.on("pageerror", lambda e: js_errors.append(str(e)))

            r = page.goto(f"http://127.0.0.1:{port}{subpath}/", wait_until="domcontentloaded")
            assert r.status == 200
            expect(page.locator(".variety-card")).to_have_count(90)
            expect(page.locator("header [data-site-name]")).to_have_text("volirigri_flowers")
            page.wait_for_timeout(1000)
            loaded = page.locator(".variety-card img").evaluate_all("imgs => imgs.slice(0, 3).every(i => i.complete && i.naturalWidth > 0)")
            assert loaded, "Первые фото экрана не загрузились"
            fourth = page.locator(".variety-card img").nth(4)
            fourth.scroll_into_view_if_needed()
            page.wait_for_function("el => el.complete && el.naturalWidth > 0", arg=fourth.element_handle(), timeout=10000)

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
            page.wait_for_url(f"**{subpath}/my-list/**")
            page.wait_for_selector(".list-row")
            assert page.locator(".list-row").count() == 2
            page.reload(wait_until="domcontentloaded")
            page.wait_for_selector(".list-row")
            assert page.locator(".list-row").count() == 2

            page.goto(f"http://127.0.0.1:{port}{subpath}/", wait_until="domcontentloaded")
            page.locator(".card-title a").first.click()
            page.wait_for_url(f"**{subpath}/sort/**")
            page.wait_for_selector(".variety-detail")
            assert page.locator("link[rel='stylesheet']").first.evaluate("el => el.sheet !== null"), "CSS не применился на странице сорта"

            admin = b.new_page()
            admin.on("pageerror", lambda e: js_errors.append("admin: " + str(e)))
            admin.goto(f"http://127.0.0.1:{port}{subpath}/admin/", wait_until="domcontentloaded")
            expect(admin.locator("[data-st-login]")).to_be_visible()

            if args.github_check:
                api_test = admin.evaluate("""async ({token, repo}) => {
                  const H = (extra={}) => ({Authorization: `Bearer ${token}`, 'X-GitHub-Api-Version': '2022-11-28', ...extra});
                  const u = await fetch('https://api.github.com/user', {headers: H(), credentials: 'omit'});
                  if (!u.ok) return {step: 'user-cors', status: u.status};
                  const siteR = await fetch(`https://api.github.com/repos/${repo}/contents/content/site.json?ref=main&t=${Date.now()}`, {headers: H({Accept: 'application/vnd.github.raw+json'}), credentials: 'omit'});
                  const site = await siteR.json();
                  const refName = `cms-browser-test-${Date.now()}`;
                  const headR = await fetch(`https://api.github.com/repos/${repo}/git/ref/heads/main`, {headers: H(), credentials: 'omit'});
                  const headSha = (await headR.json()).object.sha;
                  const cR = await fetch(`https://api.github.com/repos/${repo}/git/commits/${headSha}`, {headers: H(), credentials: 'omit'});
                  const baseTree = (await cR.json()).tree.sha;
                  const tR = await fetch(`https://api.github.com/repos/${repo}/git/trees`, {method:'POST', headers: H({'Content-Type':'application/json'}), body: JSON.stringify({base_tree: baseTree, tree:[{path:'cms_test_marker.txt', mode:'100644', type:'blob', content:'ok'}]})});
                  const treeSha = (await tR.json()).sha;
                  const cmR = await fetch(`https://api.github.com/repos/${repo}/git/commits`, {method:'POST', headers: H({'Content-Type':'application/json'}), body: JSON.stringify({message:'temp browser API check', tree: treeSha, parents:[headSha]})});
                  const cm = await cmR.json();
                  const refR = await fetch(`https://api.github.com/repos/${repo}/git/refs`, {method:'POST', headers: H({'Content-Type':'application/json'}), body: JSON.stringify({ref: `refs/heads/${refName}`, sha: cm.sha})});
                  const patchR = await fetch(`https://api.github.com/repos/${repo}/git/refs/heads/${refName}`, {method:'PATCH', headers: H({'Content-Type':'application/json'}), body: JSON.stringify({sha: cm.sha, force:false})});
                  const delR = await fetch(`https://api.github.com/repos/${repo}/git/refs/heads/${refName}`, {method:'DELETE', headers: H(), credentials:'omit'});
                  return {login: (await u.json()).login, siteVarieties: site.varieties.length, refCreate: refR.status, refPatchStatus: patchR.status, refDeleteStatus: delR.status};
                }""", {"token": token, "repo": "VEDMAFIA/volirigri_flowers"})
                print("Браузерный GitHub CORS + Git Data:", api_test, flush=True)
                assert api_test.get("siteVarieties") == 90 and api_test.get("refCreate") == 201
                assert api_test.get("refPatchStatus") == 200 and api_test.get("refDeleteStatus") == 200, api_test

            assert not api_calls, f"На статике были запросы к /api/: {api_calls}"
            assert not js_errors, js_errors
            assert not bad_http, bad_http
            b.close()
        print("Все проверки статического GitHub Pages сайта прошли!", flush=True)
    finally:
        httpd.shutdown()


if __name__ == "__main__":
    main()
