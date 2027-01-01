import re
from urllib.parse import urlsplit

TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}


def slug_base(name: str) -> str:
    lowered = name.strip().lower()
    latin = "".join(TRANSLIT.get(ch, ch) for ch in lowered)
    slug = re.sub(r"[^a-z0-9]+", "-", latin).strip("-")[:90].strip("-")
    return slug or "sort"


def unique_slug(conn, name: str, exclude_id: int | None = None) -> str:
    base = slug_base(name)
    candidate = base
    suffix = 2
    while True:
        row = conn.execute("SELECT id FROM varieties WHERE slug = ?", (candidate,)).fetchone()
        if row is None or (exclude_id is not None and row["id"] == exclude_id):
            return candidate
        candidate = f"{base}-{suffix}"[:100]
        suffix += 1


def validate_variety_payload(data: dict, current: dict | None = None) -> tuple[str, str, bool, str]:
    current = current or {}
    name = data.get("name", current.get("name", ""))
    description = data.get("description", current.get("description", ""))
    in_stock = data.get("in_stock", current.get("in_stock", True))
    catalog_number = data.get("catalog_number", current.get("catalog_number", ""))

    if not isinstance(name, str) or not name.strip():
        raise ValueError("Укажите название сорта")
    name = name.strip()
    if len(name) > 200:
        raise ValueError("Название сорта не должно быть длиннее 200 символов")
    if not isinstance(description, str):
        raise ValueError("Описание должно быть текстом")
    description = description.replace("\r\n", "\n").replace("\r", "\n")
    if len(description) > 50000:
        raise ValueError("Описание слишком длинное (максимум 50 000 символов)")
    if not isinstance(in_stock, bool):
        raise ValueError("Некорректное значение наличия")
    if not isinstance(catalog_number, str):
        raise ValueError("Номер сорта должен быть текстом или числом")
    catalog_number = catalog_number.strip().lstrip("№").strip()
    if len(catalog_number) > 30 or not re.fullmatch(r"[\w\s,./()\-]*", catalog_number):
        raise ValueError("Номер сорта: до 30 знаков — цифры, буквы и символы , / - ( )")
    return name, description.strip(), in_stock, catalog_number


def number_sort_key(value: str) -> tuple:
    match = re.search(r"\d+", value or "")
    first_num = int(match.group(0)) if match else None
    return (first_num is None, first_num or 0, (value or "").casefold())


def group_varieties(items: list[dict], mode: str = "name") -> list[tuple[str | None, list[dict]]]:
    if mode == "number":
        buckets: dict = {}
        for item in items:
            match = re.search(r"\d+", item.get("catalog_number", ""))
            start = (int(match.group(0)) // 10) * 10 if match else None
            label = f"№ {start}–{start + 9}" if start is not None else "Без номера"
            buckets.setdefault(start, (label, []))[1].append(item)
        result = []
        for start in sorted(k for k in buckets if k is not None):
            label, members = buckets[start]
            members.sort(key=lambda v: (number_sort_key(v.get("catalog_number", "")), v["name"].casefold()))
            result.append((label, members))
        if None in buckets:
            result.append(("Без номера", sorted(buckets[None][1], key=lambda v: v["name"].casefold())))
        return result

    buckets: dict[str, list[dict]] = {}
    for item in items:
        stripped = item["name"].strip()
        ch = stripped[0].upper() if stripped and stripped[0].isalpha() else "№"
        buckets.setdefault(ch, []).append(item)
    result = []
    for letter in sorted(buckets, key=lambda s: (s == "№", s.casefold())):
        members = sorted(buckets[letter], key=lambda v: v["name"].casefold())
        result.append((letter, members))
    return result


def validate_messenger_url(value, label: str, platform: str | None = None) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label}: ссылка должна быть текстом")
    value = value.strip()
    if value.startswith("@"):
        handle = value[1:].strip()
        if not handle or not re.fullmatch(r"[A-Za-z0-9_.\-]+", handle):
            raise ValueError(f"{label}: проверьте ник после символа @")
        bases = {
            "telegram": "https://t.me/",
            "instagram": "https://www.instagram.com/",
            "max": "https://max.ru/",
        }
        if platform not in bases:
            raise ValueError(f"{label}: вместо ника укажите ссылку, например https://wa.me/79000000000")
        value = bases[platform] + handle
    elif not value.startswith(("http://", "https://")) and value.startswith(
        ("t.me/", "wa.me/", "instagram.com/", "www.instagram.com/", "max.ru/")
    ):
        value = "https://" + value

    if not value or len(value) > 300 or any(ord(c) < 32 or c.isspace() for c in value):
        raise ValueError(f"{label}: некорректная ссылка")
    parsed = urlsplit(value)
    if parsed.scheme not in {"https", "http"} or not parsed.netloc:
        raise ValueError(f"{label}: ссылка должна начинаться с https:// или http://")
    return value
