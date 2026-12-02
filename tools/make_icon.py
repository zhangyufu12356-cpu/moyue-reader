from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
ASSETS.mkdir(parents=True, exist_ok=True)
SCALE = 4
SIZE = 1024
W = SIZE * SCALE

image = Image.new("RGBA", (W, W), (0, 0, 0, 0))
draw = ImageDraw.Draw(image)

# 圆角底
margin = 72 * SCALE
radius = 220 * SCALE
background = Image.new("RGBA", (W, W), (0, 0, 0, 0))
background_draw = ImageDraw.Draw(background)
for y in range(W):
    ratio = y / W
    start = (47, 102, 89)
    end = (27, 59, 51)
    color = tuple(int(start[i] + (end[i] - start[i]) * ratio) for i in range(3)) + (255,)
    background_draw.line([(0, y), (W, y)], fill=color)
mask = Image.new("L", (W, W), 0)
ImageDraw.Draw(mask).rounded_rectangle(
    [margin, margin, W - margin, W - margin], radius=radius, fill=255
)
image.paste(background, (0, 0), mask)

# 纸张留白
paper = (247, 241, 227, 255)
gold = (215, 183, 125, 255)
soft = (247, 241, 227, 55)

# 内侧细金边
inset = 122 * SCALE
draw.rounded_rectangle(
    [inset, inset, W - inset, W - inset],
    radius=150 * SCALE,
    outline=(215, 183, 125, 120),
    width=2 * SCALE,
)

# 书页
cx = W // 2
left_page = [
    (cx - 235 * SCALE, 375 * SCALE),
    (cx - 24 * SCALE, 435 * SCALE),
    (cx - 24 * SCALE, 710 * SCALE),
    (cx - 235 * SCALE, 640 * SCALE),
]
right_page = [
    (cx + 24 * SCALE, 435 * SCALE),
    (cx + 235 * SCALE, 375 * SCALE),
    (cx + 235 * SCALE, 640 * SCALE),
    (cx + 24 * SCALE, 710 * SCALE),
]
draw.polygon(left_page, fill=paper)
draw.polygon(right_page, fill=paper)

# 书脊阴影
draw.line(
    [(cx, 447 * SCALE), (cx, 705 * SCALE)],
    fill=(198, 188, 166, 255),
    width=7 * SCALE,
)

# 书页上的细线
for i in range(3):
    y = (500 + i * 47) * SCALE
    draw.line(
        [(cx - 184 * SCALE, y - 12 * SCALE), (cx - 62 * SCALE, y + 7 * SCALE)],
        fill=(122, 117, 104, 95),
        width=3 * SCALE,
    )
    draw.line(
        [(cx + 62 * SCALE, y + 7 * SCALE), (cx + 184 * SCALE, y - 12 * SCALE)],
        fill=(122, 117, 104, 95),
        width=3 * SCALE,
    )

# 金色书签带
draw.polygon(
    [
        (cx + 130 * SCALE, 392 * SCALE),
        (cx + 168 * SCALE, 401 * SCALE),
        (cx + 168 * SCALE, 560 * SCALE),
        (cx + 149 * SCALE, 532 * SCALE),
        (cx + 130 * SCALE, 545 * SCALE),
    ],
    fill=gold,
)

# 右上角一点星
draw.ellipse(
    [735 * SCALE, 190 * SCALE, 792 * SCALE, 247 * SCALE],
    fill=gold,
)
draw.ellipse(
    [756 * SCALE, 211 * SCALE, 771 * SCALE, 226 * SCALE],
    fill=(247, 241, 227, 210),
)

# 底部弧线
draw.arc(
    [cx - 300 * SCALE, 725 * SCALE, cx + 300 * SCALE, 875 * SCALE],
    start=198,
    end=342,
    fill=(215, 183, 125, 130),
    width=4 * SCALE,
)

image = image.resize((SIZE, SIZE), Image.LANCZOS)
image.save(ASSETS / "app.png")
image.save(
    ASSETS / "app.ico",
    format="ICO",
    sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
)
print("wrote", ASSETS / "app.ico", (ASSETS / "app.ico").stat().st_size)
print("wrote", ASSETS / "app.png", (ASSETS / "app.png").stat().st_size)
