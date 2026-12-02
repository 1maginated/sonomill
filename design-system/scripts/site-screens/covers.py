"""Makes the invented abstract covers used by listener.js (no real artwork)."""
from pathlib import Path
import random
from PIL import Image, ImageDraw, ImageFilter
OUT = Path(__file__).with_name("covers"); OUT.mkdir(exist_ok=True)
PAL = [((20,20,24),(120,130,150)),((235,232,226),(30,30,30)),((40,30,60),(200,120,90)),((15,40,45),(140,200,190)),
       ((60,20,20),(230,90,60)),((25,25,25),(210,210,210)),((90,70,40),(240,210,150)),((20,30,70),(110,150,240))]
for i, (a, b) in enumerate(PAL):
    random.seed(i); im = Image.new("RGB", (240, 240), a); d = ImageDraw.Draw(im)
    for _ in range(5):
        r = random.randint(30, 120); x = random.randint(0, 240); y = random.randint(0, 240)
        d.ellipse((x-r, y-r, x+r, y+r), fill=tuple(int(a[j]+(b[j]-a[j])*random.uniform(.4, 1)) for j in range(3)))
    im = im.filter(ImageFilter.GaussianBlur(18)); d = ImageDraw.Draw(im)
    if i % 2: d.ellipse((70, 70, 170, 170), outline=b, width=3)
    else: d.rectangle((40, 150, 200, 156), fill=b)
    im.save(OUT / f"c{i}.png")
