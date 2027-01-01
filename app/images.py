import io
import shutil
import uuid
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener

register_heif_opener()

Image.MAX_IMAGE_PIXELS = 50_000_000
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".avif"}


class ImageValidationError(ValueError):
    pass


def _open_rgb(source) -> Image.Image:
    try:
        im = Image.open(source)
        im.load()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ImageValidationError("Файл не является корректным изображением") from exc

    im = ImageOps.exif_transpose(im)
    if im.width < 200 or im.height < 200:
        raise ImageValidationError("Фото слишком маленькое — минимальный размер 200×200 пикселей")
    if im.width * im.height > 45_000_000:
        raise ImageValidationError("Разрешение фото слишком велико (максимум 45 мегапикселей)")

    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        rgba = im.convert("RGBA")
        background = Image.new("RGB", rgba.size, "#ffffff")
        background.paste(rgba, mask=rgba.split()[-1])
        return background
    return im.convert("RGB")


def _save_variant(im: Image.Image, max_side: int, quality: int, path: Path) -> tuple[int, int]:
    variant = im.copy()
    variant.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    tmp_path = path.with_suffix(".tmp.webp")
    variant.save(tmp_path, format="WEBP", quality=quality, method=4)
    tmp_path.replace(path)
    return variant.size


def save_photo(source, variety_id: int, upload_root: Path, *, original_name: str = "photo.jpg", is_bytes: bool = False) -> dict:
    if is_bytes:
        if len(source) > 20 * 1024 * 1024:
            raise ImageValidationError(f"{original_name}: файл больше 20 МБ")
        source_obj = io.BytesIO(source)
    else:
        source_obj = source

    im = _open_rgb(source_obj)
    photo_id = uuid.uuid4().hex[:16]
    relative_dir = Path("varieties") / str(int(variety_id))
    target_dir = upload_root / relative_dir
    target_dir.mkdir(parents=True, exist_ok=True)

    created = []
    try:
        large_rel = relative_dir / f"{photo_id}_large.webp"
        card_rel = relative_dir / f"{photo_id}_card.webp"
        thumb_rel = relative_dir / f"{photo_id}_thumb.webp"
        large_size = _save_variant(im, 1600, 84, upload_root / large_rel)
        created.append(large_rel)
        _save_variant(im, 720, 82, upload_root / card_rel)
        created.append(card_rel)
        _save_variant(im, 320, 80, upload_root / thumb_rel)
        created.append(thumb_rel)
    except Exception:
        for rel in created:
            (upload_root / rel).unlink(missing_ok=True)
        raise

    return {
        "id": photo_id,
        "large_path": large_rel.as_posix(),
        "card_path": card_rel.as_posix(),
        "thumb_path": thumb_rel.as_posix(),
        "width": large_size[0],
        "height": large_size[1],
    }


def delete_photo_files(photo_row: dict, upload_root: Path) -> None:
    root = upload_root.resolve()
    for key in ("large_path", "card_path", "thumb_path"):
        value = photo_row[key] if isinstance(photo_row, dict) else photo_row[key]
        candidate = (upload_root / value).resolve()
        if candidate.is_relative_to(root):
            candidate.unlink(missing_ok=True)


def delete_variety_dir(variety_id: int, upload_root: Path) -> None:
    root = upload_root.resolve()
    target = (upload_root / "varieties" / str(int(variety_id))).resolve()
    if target.parent == root / "varieties" and target.exists():
        shutil.rmtree(target)
