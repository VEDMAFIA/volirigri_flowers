from xml.sax.saxutils import escape

from flask import Blueprint, Response, abort, current_app, jsonify, redirect, render_template, request, send_from_directory, url_for

from .db import content_version, get_db, list_varieties, public_settings, variety_to_dict
from .utils import group_varieties

bp = Blueprint("public", __name__)


def _only_stock_param() -> bool:
    return request.args.get("only_in_stock", "").lower() in {"1", "true", "yes", "on"}


@bp.get("/")
def catalog_page():
    db = get_db()
    initial_varieties = list_varieties(db)
    return render_template(
        "catalog.html",
        page_title=f"Каталог сортов — {public_settings(db)['site_name']}",
        meta_description="Каталог коллекционных пеларгоний: фотографии и описания сортов, поиск по названию и номеру, группировка и наличие.",
        initial_varieties=initial_varieties,
        initial_groups=group_varieties(initial_varieties, "name"),
    )


@bp.get("/sort/<slug>")
def variety_page(slug: str):
    db = get_db()
    row = db.execute("SELECT * FROM varieties WHERE slug = ? COLLATE NOCASE", (slug,)).fetchone()
    if row is None:
        abort(404)
    variety = variety_to_dict(db, row, with_photos=True)
    settings = public_settings(db)
    import re
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", variety["description"]) if p.strip()]
    fallback_meta = variety["name"]
    meta = (paragraphs[0] if paragraphs else fallback_meta)[:180]
    return render_template(
        "variety.html",
        page_title=f"{variety['name']} — {settings['site_name']}",
        meta_description=meta,
        variety=variety,
        og_image=variety["cover"]["large"] if variety["cover"] else None,
    )


@bp.get("/my-list")
def my_list_page():
    db = get_db()
    settings = public_settings(db)
    return render_template(
        "my_list.html",
        page_title=f"Мой список — {settings['site_name']}",
        meta_description="Список выбранных сортов коллекционных пеларгоний.",
    )


@bp.get("/cart")
def cart_alias():
    return redirect(url_for("public.my_list_page"), code=301)


@bp.get("/api/public/bootstrap")
def api_bootstrap():
    db = get_db()
    return jsonify({
        "version": content_version(db),
        "settings": public_settings(db),
        "varieties": list_varieties(
            db,
            q=request.args.get("q", "")[:200],
            only_in_stock=_only_stock_param(),
            group_by=request.args.get("group", "name") if request.args.get("group") in {"name", "number"} else "name",
        ),
    })


@bp.get("/api/varieties/<slug>")
def api_variety(slug: str):
    db = get_db()
    row = db.execute("SELECT * FROM varieties WHERE slug = ? COLLATE NOCASE", (slug,)).fetchone()
    if row is None:
        return jsonify({"error": "Сорт не найден"}), 404
    return jsonify({
        "version": content_version(db),
        "settings": public_settings(db),
        "variety": variety_to_dict(db, row, with_photos=True),
    })


@bp.get("/api/public/version")
def api_public_version():
    return jsonify({"version": content_version(get_db())})


@bp.get("/uploads/<path:filename>")
def uploaded_file(filename: str):
    response = send_from_directory(current_app.config["UPLOAD_DIR"], filename, max_age=365 * 24 * 60 * 60)
    response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return response


@bp.get("/robots.txt")
def robots_txt():
    body = f"User-agent: *\nDisallow: /admin\nDisallow: /api/admin\nSitemap: {url_for('public.sitemap_xml', _external=True)}\n"
    return Response(body, mimetype="text/plain")


@bp.get("/sitemap.xml")
def sitemap_xml():
    db = get_db()
    urls = [url_for("public.catalog_page", _external=True)]
    urls += [url_for("public.variety_page", slug=item["slug"], _external=True) for item in list_varieties(db)]
    body = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
    body += "".join(f"  <url><loc>{escape(u)}</loc></url>\n" for u in urls)
    body += "</urlset>\n"
    return Response(body, mimetype="application/xml")
