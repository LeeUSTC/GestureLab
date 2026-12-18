"""Render only the visible part of a photo, with a local fallback for offline use."""
import os
from pathlib import Path
from PIL import Image, ImageDraw, ImageOps, ImageTk

from gesturelab.zoom import clamp

BACKGROUND = "#101e30"


def load_photo(path):
    with Image.open(path) as image:
        image.draft("RGB", (2560, 1440))
        image.thumbnail((3200, 3200))
        return ImageOps.exif_transpose(image).convert("RGB")


def example():
    folder = Path(os.environ.get("WINDIR", "C:/Windows")) / "Web/Wallpaper"
    for name in ("ThemeD/img32.jpg", "ThemeA/img20.jpg", "Windows/img0.jpg"):
        try:
            return load_photo(folder / name)
        except (OSError, ValueError):
            pass
    image = Image.new("RGB", (1600, 1000), "#1b344e")
    draw = ImageDraw.Draw(image)
    for i in range(8):
        for j in range(5):
            x, y = i * 200 + 100, j * 200 + 100
            color = ("#72e2bf", "#ffaf65", "#87afff")[(i + j) % 3]
            for r in (76, 52, 28):
                draw.ellipse((x-r, y-r, x+r, y+r), outline=color, width=4)
            draw.text((x, y), f"{chr(65+i)}{j+1}", anchor="mm", font_size=24)
    return image


def viewport(image, view, w, h):
    ratio = min(w/image.width, h/image.height) * view.scale
    def offset(length, centre, pixels):
        # Keep at least a quarter of the smaller of viewport and image visible.
        size = pixels * ratio
        margin = .25 * min(length, size)
        return clamp(length * centre - size/2, margin - size, length - margin)
    x = offset(w, view.x, image.width)
    y = offset(h, view.y, image.height)
    return image.transform((w, h), Image.Transform.EXTENT,
                           (-x/ratio, -y/ratio, (w-x)/ratio, (h-y)/ratio),
                           resample=Image.Resampling.BILINEAR, fillcolor=BACKGROUND)


class PhotoView:
    def __init__(self):
        self.source = example()
        self.name = "示例图片"
        self.key = None

    def open(self, path):
        self.source = load_photo(path)
        self.name = Path(path).name
        self.key = None

    def render(self, view, w, h):
        key = (view, w, h)
        if key != self.key:
            self.photo = ImageTk.PhotoImage(viewport(self.source, view, w, h))
            self.key = key
        return self.photo
