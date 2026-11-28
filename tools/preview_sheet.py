"""Render preview pictures of a model (front, three-quarter, side, back) with its default skin and underwear.

Usage: python3 tools/preview_sheet.py <repo_root> <male|female> <out.png> [--tone 04] [--underwear <code>]
       python3 tools/preview_sheet.py <repo_root> modicon <out.png>     (both models side by side, 256x256)
"""
import argparse, os, sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(__file__))
from shapelib import load_json  # noqa: E402
from render_preview import collect_faces, render, sheet  # noqa: E402

MODID = "realistichumans"


def textured(root, sex, tone, underwear):
    tdir = os.path.join(root, "assets", MODID, "textures", "entity", "humanoid", MODID, sex)
    img = Image.open(os.path.join(tdir, f"skin-tone{tone}.png")).convert("RGBA")
    if underwear:
        img.alpha_composite(Image.open(os.path.join(tdir, f"underwear-{underwear}.png")).convert("RGBA"))
    return np.array(img)


def faces(root, sex, tone, underwear):
    shape = load_json(os.path.join(root, "assets", MODID, "shapes", "entity", "humanoid", MODID, f"{sex}.json"))
    arr = textured(root, sex, tone, underwear)
    return collect_faces(shape, {"seraph": arr}, 32, 76, default_tex=arr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("model")
    ap.add_argument("out")
    ap.add_argument("--tone", default="04")
    ap.add_argument("--underwear", default=None)
    a = ap.parse_args()
    if a.model == "modicon":
        views = [render(faces(a.root, "male", "05", "shorts"), 20, px=7),
                 render(faces(a.root, "female", "08", "leotard"), -20, px=7)]
        W = sum(v.width for v in views) + 10
        H = max(v.height for v in views)
        strip = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        x = 0
        for v in views:
            strip.alpha_composite(v, (x, H - v.height))
            x += v.width + 10
        strip = strip.crop(strip.getbbox())
        icon = Image.new("RGBA", (256, 256), (52, 63, 74, 255))
        strip.thumbnail((236, 236), Image.LANCZOS)
        icon.alpha_composite(strip, ((256 - strip.width) // 2, 256 - 10 - strip.height))
        icon.save(a.out)
        return
    uw = a.underwear or {"male": "briefs", "female": "bikini"}[a.model]
    f = faces(a.root, a.model, a.tone, uw)
    sheet([render(f, y, 10) for y in (0, 35, 90, 180)]).save(a.out)
    print("wrote", a.out)


if __name__ == "__main__":
    main()
