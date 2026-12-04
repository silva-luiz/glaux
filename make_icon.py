"""Draws Glaux's owl icon and writes assets/glaux.png, glaux.ico (Windows) and glaux.icns (macOS).

Requires Pillow. The icon is drawn at 1024 px and downscaled, which gives smooth edges.
"""
from pathlib import Path

from PIL import Image, ImageDraw

S = 1024
OUT = Path(__file__).parent / "assets"

BG_TOP, BG_BOTTOM = (58, 76, 140), (24, 32, 66)
BODY, WING, BELLY, FEATHER = (139, 94, 60), (108, 70, 42), (238, 212, 172), (201, 162, 122)
FACE, IRIS, PUPIL, BEAK = (248, 234, 206), (245, 178, 52), (30, 24, 22), (240, 132, 40)


def circle(d, cx, cy, r, fill):
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=fill)


def draw() -> Image.Image:
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))

    # background: rounded square with a vertical gradient
    grad = Image.new("RGBA", (S, S))
    gd = ImageDraw.Draw(grad)
    for y in range(S):
        t = y / S
        gd.line([(0, y), (S, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(BG_TOP, BG_BOTTOM)) + (255,))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle((24, 24, S - 24, S - 24), radius=230, fill=255)
    img.paste(grad, (0, 0), mask)

    d = ImageDraw.Draw(img)
    # crescent moon behind the owl
    circle(d, 760, 250, 120, (250, 236, 190, 255))
    circle(d, 815, 215, 105, (52, 70, 130, 255))

    # ear tufts
    d.polygon([(285, 400), (310, 175), (455, 330)], fill=BODY)
    d.polygon([(739, 400), (714, 175), (569, 330)], fill=BODY)
    # wings
    d.ellipse((210, 560, 370, 880), fill=WING)
    d.ellipse((654, 560, 814, 880), fill=WING)
    # body and head
    d.ellipse((262, 430, 762, 945), fill=BODY)
    d.ellipse((235, 255, 789, 700), fill=BODY)
    # belly with little feathers
    d.ellipse((355, 590, 669, 915), fill=BELLY)
    for row, y in enumerate((660, 730, 800)):
        xs = (430, 512, 594) if row != 1 else (471, 553)
        for x in xs:
            d.arc((x - 28, y - 18, x + 28, y + 26), start=20, end=160, fill=FEATHER, width=12)
    # feet
    for x in (430, 594):
        for dx in (-26, 0, 26):
            d.ellipse((x + dx - 16, 905, x + dx + 16, 955), fill=BEAK)

    # face: facial discs, big eyes with highlights
    for cx in (395, 629):
        circle(d, cx, 470, 135, FACE)
        circle(d, cx, 470, 92, IRIS)
        circle(d, cx + 6, 478, 58, PUPIL)
        circle(d, cx - 20, 448, 22, (255, 255, 255, 255))
        circle(d, cx + 26, 506, 9, (255, 255, 255, 230))
    # beak
    d.polygon([(478, 555), (546, 555), (512, 625)], fill=BEAK)
    # blushing cheeks
    for cx in (330, 694):
        circle(d, cx, 585, 26, (232, 150, 140, 200))
    return img


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    big = draw()
    big.resize((256, 256), Image.LANCZOS).save(OUT / "glaux.png")
    big.save(OUT / "glaux.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    big.save(OUT / "glaux.icns")
    print("icons written to", OUT)
