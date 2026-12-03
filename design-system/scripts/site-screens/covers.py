"""Makes the invented abstract covers used by listener.js (no real artwork)."""
from pathlib import Path
import random
from PIL import Image, ImageDraw, ImageFilter
OUT = Path(__file__).with_name("covers"); OUT.mkdir(exist_ok=True)
PAL = [((18,18,18),(255,43,75)),((239,237,232),(179,18,46)),((74,10,22),(255,98,122)),((25,22,23),(247,196,201)),
       ((179,18,46),(239,237,232)),((30,24,26),(255,43,75)),((239,237,232),(74,10,22)),((18,18,18),(255,154,169))]
for i, (a, b) in enumerate(PAL):
    random.seed(i); im = Image.new("RGB", (240, 240), a); d = ImageDraw.Draw(im)
    for _ in range(5):
        r = random.randint(30, 120); x = random.randint(0, 240); y = random.randint(0, 240)
        tint = random.uniform(.4, 1)
        d.ellipse((x-r, y-r, x+r, y+r), fill=tuple(int(a[j]+(b[j]-a[j])*tint) for j in range(3)))
    im = im.filter(ImageFilter.GaussianBlur(18)); d = ImageDraw.Draw(im)
    if i % 2: d.ellipse((70, 70, 170, 170), outline=b, width=3)
    else: d.rectangle((40, 150, 200, 156), fill=b)
    im.save(OUT / f"c{i}.png")
