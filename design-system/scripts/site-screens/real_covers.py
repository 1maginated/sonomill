"""Real, freely licensed album covers for the website mockups (site/img/covers/*.webp).

Every cover is the front art of a netlabel release on the Internet Archive under CC BY, CC BY-SA, CC0 or the
Public Domain Mark. Each one is used once on the site. The script downloads the original art, crops it to a centred
square (wide art goes over a blurred fill), resizes it to 480 px and writes WebP plus site/img/covers/CREDITS.md (the attribution the licences ask for).

Run from the repo root:  python design-system/scripts/site-screens/real_covers.py [--src DIR]
  --src DIR  use already-downloaded originals named <identifier>__<file> (slashes as _) instead of fetching (needs Pillow).
"""
import argparse, io, pathlib, urllib.parse, urllib.request

from PIL import Image, ImageFilter

ROOT = pathlib.Path(__file__).resolve().parents[3]
OUT = ROOT / "site" / "img" / "covers"

LICENCES = {
    "by/2.5": ("CC BY 2.5", "https://creativecommons.org/licenses/by/2.5/"),
    "by/3.0": ("CC BY 3.0", "https://creativecommons.org/licenses/by/3.0/"),
    "by/4.0": ("CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/"),
    "by-sa/2.0/de": ("CC BY-SA 2.0 DE", "https://creativecommons.org/licenses/by-sa/2.0/de/"),
    "by-sa/2.5": ("CC BY-SA 2.5", "https://creativecommons.org/licenses/by-sa/2.5/"),
    "by-sa/3.0": ("CC BY-SA 3.0", "https://creativecommons.org/licenses/by-sa/3.0/"),
    "by-sa/4.0": ("CC BY-SA 4.0", "https://creativecommons.org/licenses/by-sa/4.0/"),
    "cc0": ("CC0 1.0", "https://creativecommons.org/publicdomain/zero/1.0/"),
    "pdm": ("Public Domain Mark 1.0", "https://creativecommons.org/publicdomain/mark/1.0/"),
}

# slug, Internet Archive identifier, image file, artist, release, year, licence key
COVERS = [
    ("paramo", "MNF041_Callejas--Paramo", "MNF041_Front.jpg", "Callejas", "Páramo", "2021", "by-sa/4.0"),
    ("sometimes", "MNF033_AFM--Sometimes_EP", "MNF033_Front.jpg", "AFM", "Sometimes EP", "2019", "by-sa/4.0"),
    ("autobiography", "TAM026-microfluid", "autobiography_cover.jpg", "Microfluid", "Autobiography", "2007", "by-sa/3.0"),
    ("intimate", "MNF027_Dsum--Intimate", "MNF027_Front.jpg", "Dsum", "Intimate", "", "by-sa/4.0"),
    ("elevacion", "MNF022_DCM--Elevacion", "MNF022_Front.png", "DCM", "Elevación", "2016", "by-sa/3.0"),
    ("novi-sad", "unfound88", "unfound88_artwork.jpg", "Various artists", "happy in novi sad", "2016", "by/4.0"),
    ("distant-transmissions", "mt002", "mt002_artwork_web_front.jpg", "Doc feat. Lena Selyanina", "Distant Transmissions", "2005", "by/2.5"),
    ("waltzes", "mt008", "mt008_artwork_front_400x400.jpg", "Doc & Lena Selyanina", "Noble, Sentimental & Ambient Waltzes", "2006", "by/2.5"),
    ("requiems", "mt005", "mt005_artwork_front_400x400.jpg", "Various artists", "Requiems for a Submerged City", "2005", "by/2.5"),
    ("comoedia", "Seetyca_Suite", "Seetyca_Suite.JPG", "Seetyca", "die comoedia von der zeit", "2006", "by/2.5"),
    ("sententia", "alma-sententia", "Sententia.png", "AlmA", "Sententia", "2012", "by-sa/3.0"),
    ("life-we-dance", "dmitriy-samoylenko-life-we-dance", "The Life We Dance.png", "Dmitriy Samoylenko", "The Life We Dance", "2013", "by-sa/3.0"),
    ("geo-sync", "BLUnderwood_Geo_Sync_Deluxe", "astro.jpg", "BLUnderwood", "Geo-Sync Deluxe", "", "by/3.0"),
    ("jade-furnace", "Jade_Furnace_I", "the_jade_furnace_I.jpg", "K.M. Krebs", "The Jade Furnace I", "2006", "by/2.5"),
    ("myriad", "USR-023", "USR-023large.jpg", "Massju", "Myriad", "2006", "by/2.5"),
    ("mahlers-cat", "mt009", "mt009_artwork_front_400x400.jpg", "Softspace", "Mahler's Cat", "2006", "by/2.5"),
    ("experiments", "mt007", "mt007_artwork_front_400x400.jpg", "Softspace", "Experiments at the Edge of Time", "2006", "by/2.5"),
    ("ice-mustard", "mt010", "mt010_artwork_front_400x400.jpg", "Various artists", "Ice Mustard", "2007", "by/2.5"),
    ("hirnwald", "TAM033-Ronan_Dec", "TAM033-Cover.jpg", "Ronan Dec.", "Hirnwald EP", "", "by-sa/2.0/de"),
    ("verrueckte-welt", "nore008", "kollektiv_turmstrasse_-_verrueckte_welt_-_nore008_frontcover.jpg", "Kollektiv Turmstrasse", "Verrückte Welt", "2006", "by-sa/2.5"),
    ("animal-economy", "USR-019", "USR-019large.jpg", "MonoCulture", "The Animal Economy", "2006", "by/2.5"),
    ("field-experience", "gt450FieldExperience", "cover.jpg", "Various artists", "Field Experience", "2012", "cc0"),
    ("notes", "lav83", "Lav83large.jpg", "Stefano Pasqualin", "Notes", "2020", "by-sa/4.0"),
    ("unreleased", "gt253Razxca-Unreleased1999-2010", "000cover.JPG", "Razxca", "Unreleased (1999-2010)", "", "cc0"),
    ("generative", "Generative_I", "a_front.jpg", "Edward J. Powley", "Generative I: Conway's Game of Life", "2006", "by/2.5"),
    ("sola-muusika", "mt001", "mt001_artwork_web_front.jpg", "Various artists", "Sola Muusika 2005", "2005", "by/2.5"),
    ("changes-of-life", "gt459AnchoreState-ChangesOfLifeEp", "0cover.jpg", "Anchore State", "Changes of Life EP", "2012", "cc0"),
    ("just-be-yourself", "USR-021", "USR-021large.jpg", "Various artists", "Just Be Yourself", "2006", "by/2.5"),
    ("travelling", "onmp071", "ZeroVfront.jpg", "Zero V", "Travelling (A Collection)", "2007", "by-sa/3.0"),
    ("elements-of-knowledge", "dmitriy-samoylenko-elements-knowledge", "The Elements of Knowledge.png", "Dmitriy Samoylenko", "The Elements of Knowledge", "2012", "by-sa/3.0"),
    ("hiding-place", "USR-017", "USR-017large.jpg", "CellarDoor", "Hiding Place", "2005", "by/2.5"),
    ("cat-eating-crickets", "USR-020", "USR-020large.jpg", "Teague Cullen", "Cat Eating Crickets", "2006", "by/2.5"),
    ("ghost-of-john", "laconia002_coldcolours", "front.jpg", "Cold Colours", "Have You Seen the Ghost of John?", "2005", "by/2.5"),
    ("the-passage", "gt536Maelstrom-ThePassage", "0frontCover.jpg", "Maelstrom", "The Passage", "2012", "cc0"),
    ("apple-juice", "dmitriy-samoylenko-apple-juice-in-my-mixer", "Apple Juice in My Mixer.png", "Dmitriy Samoylenko", "Apple Juice in My Mixer", "2012", "by-sa/3.0"),
    ("acidplanet", "PS-ACIDplanetCollection", "AP-Collection.jpg", "PsychoSID", "ACIDplanet Collection", "", "by/3.0"),
    ("room-with-a-view", "mt012", "mt012_artwork_front_400x400.jpg", "Softspace", "Room With A View", "2007", "by/3.0"),
]


def original(ident, name, src):
    if src:
        return (src / f"{ident}__{name.replace('/', '_')}").read_bytes()
    url = f"https://archive.org/download/{ident}/{urllib.parse.quote(name)}"
    req = urllib.request.Request(url, headers={"User-Agent": "sonomill-site-covers/1.0"})
    return urllib.request.urlopen(req, timeout=60).read()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", type=pathlib.Path)
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for slug, ident, name, artist, release, year, lic in COVERS:
        im = Image.open(io.BytesIO(original(ident, name, a.src))).convert("RGB")
        w, h = im.size
        if max(w, h) / min(w, h) > 1.08:
            # wide or tall art: fit it whole over a blurred fill, like Sonomill's own "blur fill" cover method
            fill = im.resize((480, 480), Image.LANCZOS).filter(ImageFilter.GaussianBlur(28))
            fit = im.copy(); fit.thumbnail((480, 480), Image.LANCZOS)
            fill.paste(fit, ((480 - fit.width) // 2, (480 - fit.height) // 2)); im = fill
            changed = "fitted to a square over a blurred copy of itself"
        else:
            s = min(w, h)
            im = im.crop(((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s)).resize((480, 480), Image.LANCZOS)
            changed = "resized" if w == h else "trimmed to a square and resized"
        im.save(OUT / f"{slug}.webp", quality=80, method=6)
        lname, lurl = LICENCES[lic]
        rows.append(f"| `{slug}.webp` | {release}{' (' + year + ')' if year else ''} | {artist} | "
                    f"[archive.org/details/{ident}](https://archive.org/details/{ident}) | [{lname}]({lurl}) | {changed} |")
    (OUT / "CREDITS.md").write_text(
        "# Cover art credits\n\n"
        "The covers on the website are the front art of real netlabel releases, shared on the Internet Archive under "
        "the licences below. Each cover stands for one song or mix on the site. Sonomill resized them and made the few "
        "non-square ones square, as the Changes column says, and the changed files keep their original licence. Redraw with "
        "`python design-system/scripts/site-screens/real_covers.py`.\n\n"
        "| File | Release | Artist | Source | Licence | Changes |\n|---|---|---|---|---|---|\n"
        + "\n".join(rows) + "\n", encoding="utf-8")
    print("wrote", len(rows), "covers to", OUT)


if __name__ == "__main__":
    main()
