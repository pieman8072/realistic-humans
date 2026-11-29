"""Validate the Realistic Humans assets.

Usage: python3 tools/validate_assets.py <repo_root> <game_dir> [<client_assets_dir>]

<game_dir> is the folder with VintagestoryAPI.dll (the server archive: vanilla shapes and entities).
<client_assets_dir> is an `assets` folder from the client archive (vanilla textures and sounds); without it,
`game:` texture and sound paths are only warned about.

Checks: every JSON parses; the generated assets are up to date (re-running tools/gen_assets.py changes nothing);
the Player Model Lib config's shapes, textures, icons and sounds exist (ours in the repo, game: ones in the game
files); shapes keep every vanilla element and the vanilla head size; textures have the expected size; every
model, group, skin part and variant has an English name; lang strings only use characters the game font has and
no < or >.
"""
import glob, hashlib, json, os, re, shutil, subprocess, sys, tempfile

sys.path.insert(0, os.path.dirname(__file__))
from shapelib import load_json, walk  # noqa: E402

MODID = "realistichumans"
errors, warnings = [], []


def err(m):
    errors.append(m)
    print(f"::error::{m}")


def warn(m):
    warnings.append(m)
    print(f"::warning::{m}")


def find_game_assets(game_dir):
    for cand in glob.glob(os.path.join(game_dir, "**", "assets", "game"), recursive=True):
        if os.path.isdir(os.path.join(cand, "shapes")):
            return cand
    return None


def asset_path(loc, category, ext, roots):
    dom, _, path = loc.partition(":") if ":" in loc else ("game", None, loc)
    if not path.startswith(category + "/"):
        path = category + "/" + path
    if not path.endswith(ext):
        path += ext
    return dom, [os.path.join(r, path) for r in roots.get(dom, [])]


def exists(loc, category, ext, roots, what):
    dom, paths = asset_path(loc, category, ext, roots)
    if dom not in roots:
        return None            # domain we can't see here (e.g. playermodellib): checked by the in-game self-test
    if not paths:
        warn(f"{what}: can't check {loc} ({category} for '{dom}' not available here)")
        return None
    ok = any(os.path.exists(p) for p in paths)
    if not ok:
        err(f"{what}: {loc} not found ({category})")
    return ok


VANILLA_PARTS = {"baseskin", "eyecolor", "underwear", "voicetype", "voicepitch", "hairbase", "hairextra", "mustache",
                 "beard", "haircolor", "facialexpression"}
ALLOWED = set(chr(c) for c in range(32, 127)) | set(chr(c) for c in range(0xA0, 0x100)) | set("…•–—‘’“”«»×·")


def main():
    root = sys.argv[1]
    game_dir = sys.argv[2] if len(sys.argv) > 2 else ""
    client = sys.argv[3] if len(sys.argv) > 3 else ""
    A = os.path.join(root, "assets", MODID)

    # ---- JSON parses
    for p in glob.glob(os.path.join(root, "assets", "**", "*.json"), recursive=True):
        try:
            load_json(p)
        except Exception as e:
            err(f"{os.path.relpath(p, root)} does not parse: {e}")

    gassets = find_game_assets(game_dir) if game_dir else None
    if not gassets:
        warn("vanilla assets not found next to the game; game: paths are not checked")
    caroot = None
    if client:
        cg = os.path.join(client, "game")
        caroot = cg if os.path.isdir(cg) else client

    # shapes: ours + server's game assets; textures/sounds: ours + client game assets
    shape_roots = {MODID: [A]}
    tex_roots = {MODID: [A]}
    if gassets:
        shape_roots["game"] = [gassets]
    if caroot:
        tex_roots["game"] = [caroot]
        if "game" not in shape_roots:
            shape_roots["game"] = [caroot]

    # ---- generated assets are up to date
    vdir = gassets
    if vdir:
        tmp = tempfile.mkdtemp()
        vv = os.path.join(tmp, "vanilla")
        os.makedirs(os.path.join(vv, "shapes", "entity", "humanoid"))
        os.makedirs(os.path.join(vv, "entities", "humanoid"))
        shutil.copy(os.path.join(vdir, "shapes", "entity", "humanoid", "seraph-faceless.json"),
                    os.path.join(vv, "shapes", "entity", "humanoid"))
        pj = glob.glob(os.path.join(os.path.dirname(vdir), "*", "entities", "humanoid", "player.json")) + \
            glob.glob(os.path.join(vdir, "entities", "humanoid", "player.json"))
        if pj:
            shutil.copy(pj[0], os.path.join(vv, "entities", "humanoid", "player.json"))
            for kind in ("nose", "ears"):
                shutil.copytree(os.path.join(vdir, "shapes", "entity", "humanoid", "seraphskinparts", kind),
                                os.path.join(vv, "shapes", "entity", "humanoid", "seraphskinparts", kind))
            out = os.path.join(tmp, "out")
            os.makedirs(out)
            r = subprocess.run([sys.executable, os.path.join(root, "tools", "gen_assets.py"), out, vv],
                               capture_output=True, text=True)
            if r.returncode != 0:
                err("tools/gen_assets.py failed:\n" + r.stdout + r.stderr)
            else:
                print(r.stdout.strip())
                diff = compare_trees(os.path.join(out, "assets"), os.path.join(root, "assets"))
                if diff:
                    err("generated assets are out of date (re-run tools/gen_assets.py and commit): " + ", ".join(diff[:12]))
                else:
                    print("Generated assets are up to date")
        else:
            warn("player.json not found: generated assets not re-checked")

    # ---- model config
    cfg_path = os.path.join(A, "config", "customplayermodels", f"{MODID}.json")
    if not os.path.exists(cfg_path):
        err("config/customplayermodels/realistichumans.json missing")
        return finish()
    cfg = load_json(cfg_path)
    lang = load_json(os.path.join(A, "lang", "en.json"))
    vanilla_lang = {}
    if caroot:
        lp = os.path.join(caroot, "lang", "en.json")
        if os.path.exists(lp):
            try:
                vanilla_lang = load_json(lp)
            except Exception:
                pass

    def has_lang(key):
        if key in lang:
            return True
        k = key.split(":", 1)[1] if key.startswith("game:") else key
        return k in vanilla_lang or f"game:{k}" in vanilla_lang

    for g in {m.get("Group") for m in cfg.values()}:
        if not (has_lang(f"game:playermodelgroup-{g}") or has_lang(f"{MODID}:playermodel-{g}")):
            err(f"group '{g}' has no name in lang/en.json")

    vanilla_shape = None
    if gassets:
        vanilla_shape = load_json(os.path.join(gassets, "shapes", "entity", "humanoid", "seraph-faceless.json"))

    for code, m in cfg.items():
        what = f"model '{code}'"
        for k in ("playermodel", "modeldesc"):
            if not has_lang(f"{MODID}:{k}-{code}"):
                err(f"{what}: no lang entry {MODID}:{k}-{code}")
        exists(m["ShapePath"], "shapes", ".json", shape_roots, what)
        for k in ("Icon", "GroupIcon"):
            if m.get(k):
                exists(m[k], "textures", ".png", tex_roots, f"{what} {k}")
        sp = asset_path(m["ShapePath"], "shapes", ".json", shape_roots)[1]
        shape = load_json(sp[0]) if sp and os.path.exists(sp[0]) else None
        if shape:
            check_shape(what, shape, vanilla_shape, tex_roots)
        for part in m.get("SkinnableParts", []):
            pc = part["code"]
            pw = f"{what} part '{pc}'"
            if not has_lang(f"game:skinpart-{pc}") and not (pc in VANILLA_PARTS and not vanilla_lang):
                err(f"{pw}: no lang entry skinpart-{pc}")
            typ = part.get("type", "").lower()
            for v in part.get("variants", []):
                vc = v["code"]
                if typ != "voice" and not has_lang(f"game:skinpart-{pc}-{vc}") and pc not in ("hairbase", "hairextra", "mustache", "beard", "haircolor", "eyecolor", "facialexpression", "voicetype", "voicepitch"):
                    err(f"{pw}: variant '{vc}' has no lang entry skinpart-{pc}-{vc}")
                if typ == "texture":
                    t = v.get("texture") or (part.get("textureTemplate", "").replace("{code}", vc) if part.get("textureTemplate") else None)
                    if not t:
                        err(f"{pw}: variant '{vc}' has no texture")
                    elif ":" not in t:
                        err(f"{pw}: texture '{t}' has no domain (Player Model Lib would look in the wrong mod)")
                    else:
                        ok = exists(t, "textures", ".png", tex_roots, f"{pw} '{vc}'")
                        if ok and t.startswith(MODID + ":"):
                            check_texture_size(t, tex_roots, f"{pw} '{vc}'")
                elif typ == "shape":
                    s = (v.get("shape") or {}).get("base") or (part.get("shapeTemplate") or {}).get("base", "").replace("{code}", vc)
                    if ":" not in s:
                        err(f"{pw}: shape '{s}' has no domain")
                    else:
                        exists(s, "shapes", ".json", shape_roots, f"{pw} '{vc}'")
                elif typ == "voice":
                    if v.get("sound"):
                        if ":" not in v["sound"]:
                            err(f"{pw}: sound '{v['sound']}' has no domain")
                        else:
                            check_sound(v["sound"], tex_roots, f"{pw} '{vc}'")
            if typ == "texture" and part.get("textureTarget") == "seraph":
                check_overlay_targets(pw, part, m, shape_roots, tex_roots)
            tt = part.get("targetSkinParts")
            if tt:
                codes = {p["code"] for p in m["SkinnableParts"]}
                bad = [x for x in tt if x != "base" and x not in codes]
                if bad:
                    err(f"{pw}: targetSkinParts names unknown parts {bad}")

    # ---- lang text
    for k, v in lang.items():
        if "<" in v or ">" in v:
            err(f"lang {k}: no < or > (the game reads them as tags)")
        bad = sorted({c for c in v if c not in ALLOWED})
        if bad:
            err(f"lang {k}: characters the game font can't draw: {bad}")
    return finish()


def check_shape(what, shape, vanilla, tex_roots):
    names = {e["name"] for e, _ in walk(shape["elements"])}
    if vanilla:
        vnames = [e["name"] for e, _ in walk(vanilla["elements"])]
        missing = [n for n in vnames if n not in names]
        if missing:
            err(f"{what}: shape lost seraph elements {missing}")
        vh = next(e for e, _ in walk(vanilla["elements"]) if e["name"] == "Head")
        h = next((e for e, _ in walk(shape["elements"]) if e["name"] == "Head"), None)
        if h:
            vs = [round(b - a, 3) for a, b in zip(vh["from"], vh["to"])]
            s = [round(b - a, 3) for a, b in zip(h["from"], h["to"])]
            if vs != s:
                err(f"{what}: head is {s}, vanilla is {vs}: vanilla hair, beards and Player Model Lib faces won't fit")
    for code, t in (shape.get("textures") or {}).items():
        exists(t, "textures", ".png", tex_roots, f"{what} shape texture '{code}'")


def check_overlay_targets(pw, part, model, shape_roots, tex_roots):
    """Player Model Lib blends a texture part over its target pixel for pixel, without resizing: every shape it
    targets must give the target texture code a texture of the same size as the part's own textures."""
    from PIL import Image
    sizes = set()
    for v in part.get("variants", []):
        ps = asset_path(v.get("texture", ""), "textures", ".png", tex_roots)[1]
        if ps and os.path.exists(ps[0]):
            sizes.add(Image.open(ps[0]).size)
    code = part["textureTarget"]
    byc = {p["code"]: p for p in model["SkinnableParts"]}
    for t in part.get("targetSkinParts") or ["base"]:
        shapes = []
        if t == "base":
            shapes = [model["ShapePath"]]
        elif t in byc:
            sp = byc[t]
            for v in sp.get("variants", []):
                shapes.append((v.get("shape") or {}).get("base") or sp.get("shapeTemplate", {}).get("base", "").replace("{code}", v["code"]))
        for sh in shapes:
            ps = asset_path(sh, "shapes", ".json", shape_roots)[1]
            if not ps or not os.path.exists(ps[0]):
                continue
            tex = (load_json(ps[0]).get("textures") or {}).get(code)
            if not tex:
                continue
            tp = asset_path(tex if ":" in tex else "game:" + tex, "textures", ".png", tex_roots)[1]
            if tp and os.path.exists(tp[0]):
                size = Image.open(tp[0]).size
                bad = [s for s in sizes if s != size]
                if bad:
                    err(f"{pw}: target '{t}' shape {sh} has a {size[0]}x{size[1]} '{code}' texture but the part's "
                        f"textures are {bad[0][0]}x{bad[0][1]} (Player Model Lib doesn't resize overlays)")


def check_sound(loc, roots, what):
    """Voice sounds are folders of notes (sounds/voice/<instrument>/...) or single .ogg files."""
    dom, _, path = loc.partition(":")
    if dom not in roots or not roots[dom]:
        return
    for r in roots[dom]:
        base = os.path.join(r, path if path.startswith("sounds/") else "sounds/" + path)
        if os.path.isdir(base) or os.path.exists(base + ".ogg") or glob.glob(base + "*.ogg"):
            return
    err(f"{what}: sound {loc} not found")


def check_texture_size(loc, roots, what):
    from PIL import Image
    dom, paths = asset_path(loc, "textures", ".png", roots)
    for p in paths:
        if os.path.exists(p):
            w, h = Image.open(p).size
            if (w, h) != (256, 608):
                err(f"{what}: {loc} is {w}x{h}, expected 256x608 (8 px per unit of the 32x76 seraph layout)")


def compare_trees(a, b):
    diff = []
    fa = {os.path.relpath(p, a) for p in glob.glob(os.path.join(a, "**", "*"), recursive=True) if os.path.isfile(p)}
    fb = {os.path.relpath(p, b) for p in glob.glob(os.path.join(b, "**", "*"), recursive=True) if os.path.isfile(p)}
    for f in sorted(fa ^ fb):
        diff.append(("missing in repo: " if f in fa else "not generated: ") + f)
    for f in sorted(fa & fb):
        pa, pb = os.path.join(a, f), os.path.join(b, f)
        if f.endswith(".png"):
            from PIL import Image
            import numpy as np
            ia, ib = np.array(Image.open(pa).convert("RGBA")), np.array(Image.open(pb).convert("RGBA"))
            if "/icons/" in f.replace(os.sep, "/"):
                continue   # icons are downscaled with Lanczos, which differs between Pillow versions
            d = np.abs(ia.astype(int) - ib.astype(int)) if ia.shape == ib.shape else None
            if d is None or d.max() > 1:
                diff.append("differs: " + f)
        elif open(pa, "rb").read() != open(pb, "rb").read():
            diff.append("differs: " + f)
    return diff


def finish():
    print(f"{len(errors)} error(s), {len(warnings)} warning(s)")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
