"""Extract Shiyan brand assets from the embedded images in the design HTML."""

from __future__ import annotations

import base64
import os
import re
import struct
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SOURCE = PROJECT_ROOT / "docs" / "shiyan_logo_design" / "code.html"
OUTPUT = PROJECT_ROOT / "assets" / "branding"

_IMAGE_TAG = re.compile(r"<img\s+[^>]*>", re.IGNORECASE)
_SRC = re.compile(r'src="data:image/(svg\+xml|png);base64,([^"]+)"', re.IGNORECASE)
_ALT = re.compile(r'alt="([^"]*)"')

# Light foreground palette from the horizontal lockup designed for dark surfaces.
_LIGHT_PALETTE = {
    "#D8CCB8": "#E6DAC6",
    "#E6DCCB": "#F2E9DA",
    "#6E4F3A": "#8A654B",
    "#85624A": "#A1795D",
    "#7A5840": "#A1795D",
    "#543B2A": "#684A35",
    "#B83B2A": "#C94634",
    "#3B332E": "#4D433D",
    "#2B2521": "#3B332E",
    "#DFD4C0": "#EAE0CE",
    "#E2D7C3": "#EAE0CE",
    "#C7B9A1": "#D4C7B0",
    "#292522": "#231F1D",
    "#B88D48": "#C89B54",
    "#C4964A": "#C89B54",
}


def _light_variant(svg: str) -> str:
    for original, light in _LIGHT_PALETTE.items():
        svg = svg.replace(original, light)
    return svg


def _extract() -> tuple[dict[str, str], dict[int, bytes]]:
    svg_by_alt: dict[str, str] = {}
    png_by_size: dict[int, bytes] = {}
    for tag in _IMAGE_TAG.findall(SOURCE.read_text(encoding="utf-8")):
        src = _SRC.search(tag)
        if src is None:
            continue
        alt_match = _ALT.search(tag)
        alt = alt_match.group(1) if alt_match else ""
        payload = base64.b64decode(src.group(2))
        if src.group(1).lower() == "svg+xml":
            svg_by_alt[alt] = payload.decode("utf-8")
        else:
            image = QImage.fromData(QByteArray(payload), "PNG")
            if not image.isNull() and image.width() == image.height():
                png_by_size[image.width()] = payload
    return svg_by_alt, png_by_size


def _render(svg: str, size: int) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    if not renderer.isValid():
        raise RuntimeError("Invalid SVG data")
    painter = QPainter(image)
    try:
        renderer.render(painter)
    finally:
        painter.end()
    return image


def _save_png(image: QImage, path: Path) -> None:
    if not image.save(str(path), "PNG"):
        raise RuntimeError(f"Failed to save {path}")


def _write_ico(images: dict[int, bytes], path: Path) -> None:
    """Write a multi-image ICO with PNG-compressed entries (Windows Vista+)."""
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries: list[bytes] = []
    for size, payload in images.items():
        dimension = 0 if size == 256 else size
        entries.append(
            struct.pack("<BBBBHHII", dimension, dimension, 0, 0, 1, 32, len(payload), offset)
        )
        offset += len(payload)
    path.write_bytes(header + b"".join(entries) + b"".join(images.values()))


def main() -> int:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    svg, embedded_png = _extract()

    main_svg = svg["拾言 浅色背景预览"]
    small_svg = svg["48px"]
    (OUTPUT / "shiyan-logo.svg").write_text(main_svg, encoding="utf-8")
    (OUTPUT / "shiyan-logo-small.svg").write_text(small_svg, encoding="utf-8")
    light_svg = _light_variant(main_svg)
    (OUTPUT / "shiyan-logo-light.svg").write_text(light_svg, encoding="utf-8")
    (OUTPUT / "shiyan-logo-small-light.svg").write_text(_light_variant(small_svg), encoding="utf-8")
    (OUTPUT / "shiyan-horizontal-light.svg").write_text(
        svg["横向品牌组合 浅色版"], encoding="utf-8"
    )
    (OUTPUT / "shiyan-horizontal-dark.svg").write_text(svg["横向品牌组合 深色版"], encoding="utf-8")

    png_payloads: dict[int, bytes] = {}
    for size in (16, 20, 24, 32, 40, 48, 64, 96, 128, 256, 512, 1024):
        output = OUTPUT / f"shiyan-logo-{size}.png"
        if size in embedded_png:
            payload = embedded_png[size]
            output.write_bytes(payload)
        else:
            source = small_svg if size <= 48 else main_svg
            image = _render(source, size)
            _save_png(image, output)
            payload = output.read_bytes()
        png_payloads[size] = payload

    _save_png(_render(light_svg, 64), OUTPUT / "shiyan-logo-light-64.png")

    _write_ico(
        {size: payload for size, payload in png_payloads.items() if size <= 256},
        OUTPUT / "shiyan.ico",
    )

    print(f"Exported branding assets to {OUTPUT}")
    print(f"Embedded PNG sizes: {sorted(embedded_png)}")
    print(f"ICO sizes: {sorted(size for size in png_payloads if size <= 256)}")
    return 0


if __name__ == "__main__":
    app = QGuiApplication.instance() or QGuiApplication([])
    raise SystemExit(main())
