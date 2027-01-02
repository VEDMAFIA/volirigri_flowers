"""
Сборка статической версии каталога для GitHub Pages из content/site.json и content/media/.

Запуск:
    python scripts/build_static_site.py --output _site --base-url https://user.github.io/repo/

В отличие от Flask-версии здесь нет серверного API: витрина читает data/catalog.json,
а админка admin/index.html сохраняет content/site.json через GitHub API.
"""

import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace
from xml.sax.saxutils import escape

from jinja2 import Environment, FileSystemLoader, select_autoescape
from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from app.utils import group_varieties  # noqa: E402

register_heif_opener()


def static_url_for(endpoint: str, **kwargs) -> str:
    if endpoint == "static":
        return "assets/" + kwargs["filename"].replace("\\", "/")
    if endpoint == "public.catalog_page":
        return "index.html"
    if endpoint == "public.my_list_page":
        return "my-list/"
    if endpoint == "public.variety_page":
        return "sort/" + kwargs["slug"] + "/"
    raise KeyError(f"Неизвестный маршрут шаблона для статики: {endpoint}")


def paragraphs(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", text or "") if p.strip()]


def make_variant(im: Image.Image, size: int, quality: int, path: Path) -> tuple[int, int]:
    variant = im.copy()
    variant.thumbnail((size, size), Image.Resampling.LANCZOS)
    variant.save(path, format="WEBP", quality=quality, method=4)
    return variant.size


def build_images(media_names: list[str], media_dir: Path, img_out: Path, base_url: str) -> dict[str, dict]:
    result = {}
    for media_name in dict.fromkeys(media_names):
        if Path(media_name).name != media_name:
            raise ValueError(f"Недопустимое имя медиафайла: {media_name}")
        source = media_dir / media_name
        if not source.is_file():
            raise FileNotFoundError(f"Не найден медиафайл контента: {source}")
        stem = Path(media_name).stem
        large_name = f"{stem}_large.webp"
        card_name = f"{stem}_card.webp"
        thumb_name = f"{stem}_thumb.webp"
        with Image.open(source) as raw:
            im = ImageOps.exif_transpose(raw).convert("RGB")
            large_size = make_variant(im, 1600, 85, img_out / large_name)
            make_variant(im, 720, 82, img_out / card_name)
            make_variant(im, 320, 80, img_out / thumb_name)
        result[media_name] = {
            "id": stem,
            "rel_large": f"assets/img/{large_name}",
            "rel_card": f"assets/img/{card_name}",
            "rel_thumb": f"assets/img/{thumb_name}",
            "width": large_size[0],
            "height": large_size[1],
        }
    return result


def public_photo(rel: dict, path_prefix: str) -> dict:
    return {
        "id": rel["id"],
        "large": path_prefix + rel["rel_large"],
        "card": path_prefix + rel["rel_card"],
        "thumb": path_prefix + rel["rel_thumb"],
        "width": rel["width"],
        "height": rel["height"],
    }


def public_variety(item: dict, images: dict, path_prefix: str, *, full_photos: bool) -> dict:
    media = item.get("media", [])
    rel_photos = [images[m] for m in media if m in images]
    photos = [public_photo(p, path_prefix) for p in rel_photos]
    cover = photos[0] if photos else None
    name = item["name"]
    catalog_number = item.get("catalog_number", "")
    show_number = bool(catalog_number and catalog_number != name and name.strip("()") != catalog_number)
    url = f"{path_prefix}sort/{item['slug']}/"
    result = {
        "id": item["id"],
        "slug": item["slug"],
        "name": name,
        "catalog_number": catalog_number,
        "show_number": show_number,
        "description": item.get("description", ""),
        "in_stock": bool(item.get("in_stock", True)),
        "cover": cover,
        "photo_count": len(photos),
        "url": url,
        "updated_at": str(item.get("updated_at", "")),
    }
    if full_photos:
        result["photos"] = photos
    return result


def build(output_dir: Path, base_url: str, repo_name: str) -> dict:
    from urllib.parse import urlsplit, urlunsplit
    parsed_base = urlsplit(base_url if base_url.endswith("/") else base_url + "/")
    base_url = urlunsplit((parsed_base.scheme, parsed_base.netloc.lower(), parsed_base.path, "", ""))
    base_path = parsed_base.path if parsed_base.path.endswith("/") else parsed_base.path + "/"
    output_dir = output_dir.resolve()
    content_path = BASE_DIR / "content" / "site.json"
    media_dir = BASE_DIR / "content" / "media"
    if output_dir in {BASE_DIR.resolve(), (BASE_DIR / "content").resolve()}:
        raise ValueError("Некорректная папка вывода сборки")
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True)
    img_out = output_dir / "assets" / "img"
    img_out.mkdir(parents=True)

    site = json.loads(content_path.read_text(encoding="utf-8"))
    settings = site["settings"]
    version = int(site.get("version", 1))
    all_media = [m for v in site["varieties"] for m in v.get("media", [])]
    images = build_images(all_media, media_dir, img_out, base_url)

    for sub in ("css", "js", "img"):
        shutil.copytree(BASE_DIR / "app" / "static" / sub, output_dir / "assets" / sub, dirs_exist_ok=True)
    for icon_name in ("favicon.png", "apple-touch-icon.png"):
        shutil.copy2(BASE_DIR / "app" / "static" / icon_name, output_dir / "assets" / icon_name)

    json_varieties = sorted(
        [public_variety(v, images, base_path, full_photos=True) for v in site["varieties"]],
        key=lambda v: v["name"].casefold(),
    )
    (output_dir / "data").mkdir(parents=True, exist_ok=True)
    (output_dir / "data" / "catalog.json").write_text(
        json.dumps({"version": version, "settings": settings, "varieties": json_varieties}, ensure_ascii=False),
        encoding="utf-8",
    )

    env = Environment(
        loader=FileSystemLoader(str(BASE_DIR / "app" / "templates")),
        autoescape=select_autoescape(["html", "xml"]),
    )
    env.filters["paragraphs"] = paragraphs
    env.globals["url_for"] = static_url_for
    request_stub = SimpleNamespace(url_root=base_url)

    def render(name: str, context: dict, target: Path) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        common = {
            "request": request_stub,
            "site_settings": settings,
            "site_name": settings["site_name"],
            "initial_version": version,
            "static_mode": True,
            "root_href": base_path,
        }
        common.update(context)
        target.write_text(env.get_template(name).render(**common), encoding="utf-8")

    ssr_varieties = sorted(
        [public_variety(v, images, "", full_photos=False) for v in site["varieties"]],
        key=lambda v: v["name"].casefold(),
    )
    render("catalog.html", {
        "page_title": f"Каталог сортов — {settings['site_name']}",
        "meta_description": "Каталог коллекционных пеларгоний: фотографии и описания сортов, поиск по названию и номеру, группировка и наличие.",
        "initial_varieties": ssr_varieties,
        "initial_groups": group_varieties(ssr_varieties, "name"),
    }, output_dir / "index.html")

    render("my_list.html", {
        "page_title": f"Мой список — {settings['site_name']}",
        "meta_description": "Список выбранных сортов коллекционных пеларгоний.",
    }, output_dir / "my-list" / "index.html")

    by_slug = {v["slug"]: v for v in site["varieties"]}
    for ssr_v in ssr_varieties:
        item = by_slug[ssr_v["slug"]]
        full_v = public_variety(item, images, "", full_photos=True)
        ps = paragraphs(full_v["description"])
        meta = (ps[0] if ps else full_v["name"])[:180]
        render("variety.html", {
            "page_title": f"{full_v['name']} — {settings['site_name']}",
            "meta_description": meta,
            "variety": full_v,
            "og_image": f"{base_url}{images[item['media'][0]]['rel_large']}" if item.get("media") else None,
        }, output_dir / "sort" / item["slug"] / "index.html")

    render("admin_static.html", {
        "page_title": f"Управление сайтом — {settings['site_name']}",
        "meta_description": "Панель управления каталогом через GitHub.",
        "github_repo": repo_name,
    }, output_dir / "admin" / "index.html")

    render("404.html", {
        "page_title": f"Страница не найдена — {settings['site_name']}",
        "meta_description": "Страница не найдена.",
        "message": "Такой страницы нет или сорт был удалён",
    }, output_dir / "404.html")

    (output_dir / ".nojekyll").write_text("", encoding="utf-8")
    (output_dir / "robots.txt").write_text(f"User-agent: *\nDisallow: {base_path}admin/\nSitemap: {base_url}sitemap.xml\n", encoding="utf-8")
    urls = [base_url, base_url + "my-list/"] + [f"{base_url}sort/{v['slug']}/" for v in site["varieties"]]
    sitemap = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
    sitemap += "".join(f"  <url><loc>{escape(u)}</loc></url>\n" for u in urls) + "</urlset>\n"
    (output_dir / "sitemap.xml").write_text(sitemap, encoding="utf-8")

    return {
        "varieties": len(site["varieties"]),
        "photos": len(images),
        "version": version,
        "output": str(output_dir),
        "base_url": base_url,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="_site")
    parser.add_argument("--base-url", default=os.getenv("SITE_BASE_URL", ""))
    parser.add_argument("--repo", default=os.getenv("GITHUB_REPOSITORY", "VEDMAFIA/volirigri_flowers"))
    args = parser.parse_args()

    base_url = args.base_url
    if not base_url:
        owner, name = args.repo.split("/", 1)
        base_url = f"https://{owner.lower()}.github.io/{name}/"

    stats = build(Path(args.output), base_url, args.repo)
    print(f"Статический сайт собран в {stats['output']}: {stats['varieties']} карточек, {stats['photos']} фото, base={stats['base_url']}")


if __name__ == "__main__":
    main()
