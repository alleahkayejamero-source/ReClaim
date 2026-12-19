"""Generates simple illustrative item photos with Pillow (used for demo data and tests)."""
import hashlib
import random

from PIL import Image, ImageDraw

BACKGROUNDS = [(245, 235, 224), (250, 241, 233), (236, 241, 238)]
PALETTE = {
    "black": (35, 35, 38), "dark gray": (85, 85, 90), "gray": (140, 140, 145), "white": (240, 240, 240),
    "red": (200, 60, 60), "navy blue": (35, 50, 105), "blue": (60, 110, 200), "light blue": (150, 195, 235),
    "brown": (110, 75, 50), "light brown": (190, 150, 110), "beige": (225, 205, 175), "pink": (240, 160, 185),
    "green": (70, 150, 95), "silver": (195, 195, 200), "gold": (212, 175, 70), "purple": (130, 80, 170),
    "yellow": (240, 210, 70), "maroon": (115, 35, 50), "orange": (235, 135, 40), "teal": (40, 130, 130),
}


def _rng(seed):
    return random.Random(int(hashlib.md5(str(seed).encode()).hexdigest()[:8], 16))


def make_item_image(path, category, color="gray", seed="x", marks=3, size=(480, 360)):
    """Draw a stylised item. The same *seed* gives the same marks, so a lost and a found
    photo of the 'same' item look alike, while different seeds look different."""
    rnd = _rng(seed)
    base = PALETTE.get(color.lower(), (150, 150, 150))
    img = Image.new("RGB", size, BACKGROUNDS[rnd.randrange(len(BACKGROUNDS))])
    d = ImageDraw.Draw(img)
    w, h = size
    cx, cy = w // 2, h // 2
    dark = tuple(max(0, c - 40) for c in base)
    light = tuple(min(255, c + 45) for c in base)

    if category == "Mobile Phones":
        d.rounded_rectangle((cx - 70, cy - 135, cx + 70, cy + 135), 22, fill=base, outline=dark, width=4)
        d.rounded_rectangle((cx - 58, cy - 115, cx + 58, cy + 105), 10, fill=light)
        d.ellipse((cx - 8, cy + 112, cx + 8, cy + 128), fill=dark)
    elif category in ("Wallets and Purses", "Identification Cards"):
        if category == "Identification Cards":
            d.rounded_rectangle((cx - 120, cy - 75, cx + 120, cy + 75), 12, fill=base, outline=dark, width=3)
            d.rectangle((cx - 100, cy - 50, cx - 40, cy + 20), fill=light)
            d.line((cx - 20, cy - 30, cx + 90, cy - 30), fill=dark, width=5)
            d.line((cx - 20, cy, cx + 70, cy), fill=dark, width=5)
        else:
            d.rounded_rectangle((cx - 120, cy - 70, cx + 120, cy + 70), 14, fill=base, outline=dark, width=4)
            d.line((cx - 120, cy - 20, cx + 120, cy - 20), fill=dark, width=3)
            d.ellipse((cx + 85, cy - 10, cx + 105, cy + 10), fill=light)
    elif category == "Bags and Backpacks":
        d.rounded_rectangle((cx - 90, cy - 120, cx + 90, cy + 130), 40, fill=base, outline=dark, width=4)
        d.rounded_rectangle((cx - 60, cy + 10, cx + 60, cy + 100), 16, fill=light, outline=dark, width=3)
        d.arc((cx - 50, cy - 160, cx + 50, cy - 80), 180, 360, fill=dark, width=8)
    elif category == "Electronic Devices":
        d.rounded_rectangle((cx - 140, cy - 90, cx + 140, cy + 60), 10, fill=dark)
        d.rectangle((cx - 125, cy - 76, cx + 125, cy + 46), fill=light)
        d.polygon([(cx - 160, cy + 60), (cx + 160, cy + 60), (cx + 140, cy + 85), (cx - 140, cy + 85)], fill=base)
    elif category == "Keys":
        d.ellipse((cx - 110, cy - 40, cx - 30, cy + 40), outline=base, width=10)
        d.rectangle((cx - 30, cy - 8, cx + 120, cy + 8), fill=base)
        for i in range(4):
            d.rectangle((cx + 60 + i * 15, cy + 8, cx + 70 + i * 15, cy + 28), fill=base)
    elif category == "Clothing":
        d.polygon([(cx - 60, cy - 110), (cx + 60, cy - 110), (cx + 140, cy - 40), (cx + 100, cy - 10),
                   (cx + 70, cy - 40), (cx + 70, cy + 120), (cx - 70, cy + 120), (cx - 70, cy - 40),
                   (cx - 100, cy - 10), (cx - 140, cy - 40)], fill=base, outline=dark)
    elif category == "Books and Notebooks":
        d.rectangle((cx - 90, cy - 120, cx + 90, cy + 120), fill=base, outline=dark, width=4)
        d.rectangle((cx - 90, cy - 120, cx - 70, cy + 120), fill=dark)
        d.rectangle((cx - 50, cy - 80, cx + 60, cy - 40), fill=light)
    elif category == "Jewelry":
        d.ellipse((cx - 80, cy - 80, cx + 80, cy + 80), outline=base, width=14)
        d.polygon([(cx, cy - 110), (cx + 25, cy - 80), (cx, cy - 55), (cx - 25, cy - 80)], fill=light, outline=dark)
    else:
        d.rounded_rectangle((cx - 110, cy - 80, cx + 110, cy + 80), 20, fill=base, outline=dark, width=4)
        d.ellipse((cx - 25, cy - 25, cx + 25, cy + 25), fill=light)

    # distinguishing "stickers" and scratches drawn from the seed
    for _ in range(marks):
        x, y = cx + rnd.randint(-80, 80), cy + rnd.randint(-80, 80)
        r = rnd.randint(8, 18)
        col = (rnd.randint(60, 240), rnd.randint(60, 240), rnd.randint(60, 240))
        if rnd.random() < 0.5:
            d.ellipse((x - r, y - r, x + r, y + r), fill=col, outline=(255, 255, 255))
        else:
            d.polygon([(x, y - r), (x + r, y + r), (x - r, y + r)], fill=col, outline=(255, 255, 255))
        d.line((x - 30, y + r + 4, x + 25, y + r + 10), fill=(250, 250, 250), width=2)
    img.save(path, "JPEG", quality=90)
    return path
