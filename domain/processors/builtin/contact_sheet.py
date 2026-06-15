import math
from io import BytesIO
from typing import Any, Dict, List, Tuple

from fastapi import HTTPException
from PIL import Image, ImageDraw, ImageFont

from ..base import BaseProcessor

IMAGE_EXTS = {"jpg", "jpeg", "png", "bmp", "gif", "webp", "tiff"}
CELL_PADDING = 10
LABEL_PADDING = 8


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Try several common font paths, falling back to the Pillow default."""
    candidates = [
        "DejaVuSans.ttf",
        "arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/TTF/DejaVuSans.ttf",
        "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/PingFang.ttc",
    ]
    for name in candidates:
        try:
            return ImageFont.truetype(name, size)
        except (IOError, OSError):
            continue
    return ImageFont.load_default()


def _parse_color(raw: str) -> Tuple[int, int, int]:
    """Parse a '#rrggbb' hex colour string; fall back to white on failure."""
    if isinstance(raw, str):
        s = raw.strip().lstrip("#")
        if len(s) == 6:
            try:
                r = int(s[0:2], 16)
                g = int(s[2:4], 16)
                b = int(s[4:6], 16)
                return (r, g, b)
            except ValueError:
                pass
    return (255, 255, 255)


def _truncate_label(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont | ImageFont.ImageFont, max_width: int) -> str:
    """Truncate *text* with an ellipsis if it exceeds *max_width* pixels."""
    bbox = draw.textbbox((0, 0), text, font=font)
    if bbox[2] - bbox[0] <= max_width:
        return text
    ellipsis = "\u2026"
    while len(text) > 1:
        text = text[:-1]
        candidate = text + ellipsis
        bbox = draw.textbbox((0, 0), candidate, font=font)
        if bbox[2] - bbox[0] <= max_width:
            return candidate
    return ellipsis


class ContactSheetProcessor:
    name = "联系表生成"
    supported_exts = list(IMAGE_EXTS)
    config_schema: List[Dict[str, Any]] = [
        {"key": "columns", "label": "列数", "type": "number", "required": False, "default": 4},
        {"key": "thumb_size", "label": "缩略图大小", "type": "number", "required": False, "default": 200},
        {"key": "font_size", "label": "字体大小", "type": "number", "required": False, "default": 14},
        {"key": "bg_color", "label": "背景颜色", "type": "string", "required": False, "default": "#ffffff"},
        {"key": "save_as", "label": "输出文件名", "type": "string", "required": False, "default": "contact_sheet.jpg"},
    ]
    produces_file = True
    supports_directory = True
    requires_input_bytes = False

    async def process(self, input_bytes: bytes, path: str, config: Dict[str, Any]) -> Dict[str, Any]:
        from domain.virtual_fs import VirtualFSService

        columns = max(1, int(config.get("columns", 4)))
        thumb_size = max(32, int(config.get("thumb_size", 200)))
        font_size = max(8, int(config.get("font_size", 14)))
        bg_color = _parse_color(config.get("bg_color", "#ffffff"))
        save_as = str(config.get("save_as", "contact_sheet.jpg")).strip() or "contact_sheet.jpg"

        # Resolve the VFS adapter for the directory path.
        adapter_instance, adapter_model, root, rel = await VirtualFSService.resolve_adapter_and_rel(path)
        rel = rel.rstrip("/")

        list_dir = getattr(adapter_instance, "list_dir", None)
        if not callable(list_dir):
            raise HTTPException(501, detail="Adapter does not implement list_dir")

        # Build the absolute path helper (mirrors VirtualFSService._build_absolute_path).
        def build_absolute_path(mount_path: str, rel_path: str) -> str:
            rel_norm = rel_path.lstrip("/")
            mount_norm = mount_path.rstrip("/")
            if not mount_norm:
                return "/" + rel_norm if rel_norm else "/"
            return f"{mount_norm}/{rel_norm}" if rel_norm else mount_norm

        # Collect image entries from the directory (single level, no recursion).
        image_entries: List[Tuple[str, str]] = []  # (filename, absolute_path)
        page_size = 200
        page = 1
        while True:
            entries, total = await list_dir(root, rel, page, page_size, "name", "asc")
            entries = entries or []
            if not entries and (total or 0) == 0:
                break
            for entry in entries:
                name = entry.get("name")
                if not name:
                    continue
                if entry.get("is_dir"):
                    continue
                if name == save_as:
                    continue
                ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
                if ext not in IMAGE_EXTS:
                    continue
                child_rel = f"{rel}/{name}" if rel else name
                abs_path = build_absolute_path(adapter_model.path, child_rel)
                image_entries.append((name, abs_path))
            if total is None or page * page_size >= total:
                break
            page += 1

        if not image_entries:
            raise HTTPException(400, detail="目录中没有找到有效的图片文件")

        # Read and thumbnail each image.
        font = _load_font(font_size)
        thumbs: List[Tuple[str, Image.Image]] = []
        for filename, abs_path in image_entries:
            try:
                data = await VirtualFSService.read_file(abs_path)
                img = Image.open(BytesIO(data)).convert("RGB")
                img.thumbnail((thumb_size, thumb_size))
                thumbs.append((filename, img))
            except Exception:
                continue

        if not thumbs:
            raise HTTPException(400, detail="目录中没有可以成功读取的图片")

        # Compute grid dimensions.
        count = len(thumbs)
        rows = math.ceil(count / columns)

        # Measure label height using a sample character.
        tmp_draw = ImageDraw.Draw(Image.new("RGB", (1, 1)))
        sample_bbox = tmp_draw.textbbox((0, 0), "Ag\u5b57", font=font)
        label_height = sample_bbox[3] - sample_bbox[1]

        cell_w = thumb_size + 2 * CELL_PADDING
        cell_h = thumb_size + label_height + LABEL_PADDING + 2 * CELL_PADDING
        canvas_w = cell_w * columns
        canvas_h = cell_h * rows

        canvas = Image.new("RGB", (canvas_w, canvas_h), bg_color)
        draw = ImageDraw.Draw(canvas)

        for idx, (filename, thumb_img) in enumerate(thumbs):
            col = idx % columns
            row = idx // columns
            cell_x = col * cell_w
            cell_y = row * cell_h

            # Centre the thumbnail within the thumb_size x thumb_size area.
            tw, th = thumb_img.size
            paste_x = cell_x + CELL_PADDING + (thumb_size - tw) // 2
            paste_y = cell_y + CELL_PADDING + (thumb_size - th) // 2
            canvas.paste(thumb_img, (paste_x, paste_y))

            # Draw the filename label centred below the thumbnail.
            label = _truncate_label(draw, filename, font, cell_w - 4)
            label_bbox = draw.textbbox((0, 0), label, font=font)
            label_w = label_bbox[2] - label_bbox[0]
            label_x = cell_x + (cell_w - label_w) // 2
            label_y = cell_y + CELL_PADDING + thumb_size + LABEL_PADDING
            draw.text((label_x, label_y), label, font=font, fill=(0, 0, 0))

        # Encode the contact sheet as JPEG.
        buf = BytesIO()
        canvas.save(buf, format="JPEG", quality=90)
        output_bytes = buf.getvalue()

        # Write back to the same directory via VFS.
        dir_norm = path.rstrip("/")
        output_path = f"{dir_norm}/{save_as}"
        await VirtualFSService.write_file(output_path, output_bytes)

        return {
            "output": output_path,
            "images": count,
            "columns": columns,
            "rows": rows,
        }


PROCESSOR_TYPE = "contact_sheet"
PROCESSOR_NAME = ContactSheetProcessor.name
SUPPORTED_EXTS = ContactSheetProcessor.supported_exts
CONFIG_SCHEMA = ContactSheetProcessor.config_schema


def PROCESSOR_FACTORY():
    return ContactSheetProcessor()
