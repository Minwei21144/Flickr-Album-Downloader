from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter


ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"


def make_icon(size: int = 1024) -> Image.Image:
    scale = size / 1024
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))

    background = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bg_draw = ImageDraw.Draw(background)
    for y in range(size):
        t = y / max(1, size - 1)
        r = int(25 + 16 * t)
        g = int(112 + 76 * t)
        b = int(185 + 42 * t)
        bg_draw.line([(0, y), (size, y)], fill=(r, g, b, 255))
    mask = Image.new("L", (size, size), 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.rounded_rectangle(
        [round(72 * scale), round(72 * scale), round(952 * scale), round(952 * scale)],
        radius=round(220 * scale),
        fill=255,
    )
    image.alpha_composite(Image.composite(background, Image.new("RGBA", (size, size), (0, 0, 0, 0)), mask))

    shadow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    shadow_draw = ImageDraw.Draw(shadow)
    shadow_draw.rounded_rectangle(
        [round(218 * scale), round(252 * scale), round(806 * scale), round(728 * scale)],
        radius=round(68 * scale),
        fill=(0, 31, 62, 80),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(round(24 * scale)))
    image.alpha_composite(shadow)

    draw = ImageDraw.Draw(image)

    # Back photo sheet.
    draw.rounded_rectangle(
        [round(210 * scale), round(220 * scale), round(742 * scale), round(646 * scale)],
        radius=round(58 * scale),
        fill=(215, 241, 255, 255),
    )
    draw.rounded_rectangle(
        [round(245 * scale), round(260 * scale), round(708 * scale), round(610 * scale)],
        radius=round(34 * scale),
        fill=(51, 151, 207, 255),
    )

    # Front photo sheet.
    draw.rounded_rectangle(
        [round(292 * scale), round(308 * scale), round(824 * scale), round(734 * scale)],
        radius=round(58 * scale),
        fill=(255, 255, 255, 255),
    )
    draw.rounded_rectangle(
        [round(330 * scale), round(350 * scale), round(786 * scale), round(694 * scale)],
        radius=round(34 * scale),
        fill=(39, 128, 181, 255),
    )
    draw.ellipse(
        [round(658 * scale), round(394 * scale), round(730 * scale), round(466 * scale)],
        fill=(255, 214, 92, 255),
    )
    draw.polygon(
        [
            (round(330 * scale), round(694 * scale)),
            (round(500 * scale), round(512 * scale)),
            (round(618 * scale), round(632 * scale)),
            (round(718 * scale), round(534 * scale)),
            (round(786 * scale), round(694 * scale)),
        ],
        fill=(35, 195, 150, 255),
    )
    draw.polygon(
        [
            (round(330 * scale), round(694 * scale)),
            (round(506 * scale), round(554 * scale)),
            (round(650 * scale), round(694 * scale)),
        ],
        fill=(23, 158, 132, 255),
    )

    # Download arrow.
    arrow_color = (255, 255, 255, 255)
    accent = (12, 91, 150, 255)
    draw.rounded_rectangle(
        [round(472 * scale), round(154 * scale), round(590 * scale), round(474 * scale)],
        radius=round(44 * scale),
        fill=arrow_color,
    )
    draw.polygon(
        [
            (round(374 * scale), round(430 * scale)),
            (round(688 * scale), round(430 * scale)),
            (round(531 * scale), round(596 * scale)),
        ],
        fill=arrow_color,
    )
    draw.rounded_rectangle(
        [round(386 * scale), round(666 * scale), round(676 * scale), round(742 * scale)],
        radius=round(38 * scale),
        fill=arrow_color,
    )
    draw.rounded_rectangle(
        [round(426 * scale), round(682 * scale), round(636 * scale), round(724 * scale)],
        radius=round(21 * scale),
        fill=accent,
    )

    return image


WINDOWS_SIZES = (16, 20, 24, 28, 30, 32, 36, 40, 42, 48, 54, 56, 60, 64, 72, 80, 96, 128, 256)
LINUX_SIZES = (16, 22, 24, 32, 48, 64, 96, 128, 256, 512)
MAC_POINTS = (16, 32, 128, 256, 512)
ICON_NAME = "flickr-album-downloader"


def render_frame(master: Image.Image, size: int, logical_size: int | None = None) -> Image.Image:
    logical = logical_size or size
    if logical >= 96:
        return master.resize((size, size), Image.Resampling.LANCZOS)

    # Snap straight edges to device pixels; supersample curves and diagonals only.
    ss = 4
    image = Image.new("RGBA", (size * ss, size * ss))
    draw = ImageDraw.Draw(image)

    def grid(value: int) -> int:
        return ((size * value + 16) // 32) * ss

    def box(left, top, right, bottom):
        return grid(left), grid(top), grid(right) - 1, grid(bottom) - 1

    draw.rounded_rectangle(box(2, 2, 30, 30), radius=grid(6), fill="#1178B8")
    if logical >= 32:
        draw.rounded_rectangle(box(6, 9, 26, 26), radius=grid(3), fill="#D9F4FF")
        draw.rounded_rectangle(box(8, 11, 24, 24), radius=grid(2), fill="#116AA1")
        draw.polygon([(grid(8), grid(23)), (grid(12), grid(19)), (grid(17), grid(23)),
                      (grid(21), grid(18)), (grid(24), grid(23))], fill="#26BD92")
    else:
        draw.rectangle(box(7, 21, 9, 26), fill="white")
        draw.rectangle(box(23, 21, 25, 26), fill="white")
        draw.rectangle(box(8, 24, 24, 26), fill="white")
    draw.rectangle(box(13, 6, 19, 15), fill="white")
    draw.polygon([(grid(9), grid(14)), (grid(23) - 1, grid(14)),
                  (grid(16) - 0.5, grid(21) - 1)], fill="white")
    return image.resize((size, size), Image.Resampling.LANCZOS)


def generate(assets: Path, build: Path, platform: str) -> None:
    assets.mkdir(parents=True, exist_ok=True)
    master = make_icon(2048).resize((1024, 1024), Image.Resampling.LANCZOS)
    master.save(assets / "icon.png")
    frames = [render_frame(master, size) for size in WINDOWS_SIZES]
    frames[-1].save(assets / "icon.ico", sizes=[f.size for f in frames], append_images=frames[:-1])

    if platform == "macos":
        iconset = build / "icon.iconset"
        iconset.mkdir(parents=True, exist_ok=True)
        for points in MAC_POINTS:
            for scale, suffix in ((1, ""), (2, "@2x")):
                render_frame(master, points * scale, points).save(iconset / f"icon_{points}x{points}{suffix}.png")
    elif platform == "linux":
        for size in LINUX_SIZES:
            directory = build / "hicolor" / f"{size}x{size}" / "apps"
            directory.mkdir(parents=True, exist_ok=True)
            render_frame(master, size).save(directory / f"{ICON_NAME}.png")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--platform", choices=("windows", "macos", "linux"), default="windows")
    generate(ASSETS, ROOT / "build" / "icons", parser.parse_args().platform)
