"""Generate the Realistic Humans assets (shapes, skin textures, underwear, Player Model Lib config, lang, icons).

Usage: python3 tools/gen_assets.py <repo_root> <vanilla_assets_dir>

<vanilla_assets_dir> must contain the game's `shapes/entity/humanoid/seraph-faceless.json` (the `assets/game` folder of
a Vintage Story install, or the folder the inspect workflow extracts). Everything under assets/realistichumans is
generated: edit this file and re-run it instead of hand-editing the output.

How the bodies are made
- The vanilla seraph shape is reshaped element by element (tools/shapelib.reshape): each element is scaled about its
  joint, children follow, so the joint hierarchy, element names and attachment points stay the same. That keeps
  vanilla and modded animations, held items and Player Model Lib's clothing adjustment ("BaseShapeCode") working.
- The head keeps the vanilla size, so every vanilla hairstyle, beard, nose and ear part and Player Model Lib's
  facial expressions fit without copies. The rest of the body is made longer and leaner around it and the whole
  model is scaled down (ModelSizeFactor), so the head ends up about 1/7.4 of the body height.
- The texture keeps the vanilla UV layout (so vanilla noses and ears, which sample the skin texture, match the skin)
  but is painted at 8 pixels per unit (256x608, vanilla is 64x152) with anatomy, shading and skin detail.
"""
import json, math, os, sys, copy

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(__file__))
from shapelib import load_json, reshape, walk, world_boxes, find  # noqa: E402

MODID = "realistichumans"
RES = 8                       # pixels per texture unit
TEX_W, TEX_H = 32, 76         # vanilla texture units
KEY = ["LowerTorso", "UpperTorso", "UpperArmR", "LowerArmR", "UpperArmL", "LowerArmL", "Neck", "Head",
       "UpperFootL", "LowerFootL", "UpperFootR", "LowerFootR"]

# Vanilla element sizes (x = depth front-back, y = height, z = width left-right). The model faces -x.
VANILLA = {
    "LowerTorso": (5, 5, 6), "UpperTorso": (5, 5, 6.2), "UpperArmR": (3, 7, 2), "UpperArmL": (3, 7, 2),
    "LowerArmR": (2.5, 8, 2), "LowerArmL": (2.5, 8, 2), "Neck": (3, 4, 3), "Head": (5.5, 5, 5),
    "UpperFootR": (4.2, 9, 3.2), "UpperFootL": (4.2, 9, 3.2), "LowerFootR": (4, 10, 3), "LowerFootL": (4, 10, 3),
}

# Target sizes in the same units (head unchanged). See CLAUDE.md for the reasoning.
BODIES = {
    "male": {
        "LowerTorso": (4.4, 5.4, 7.0), "UpperTorso": (4.8, 6.4, 8.0),
        "UpperArm": (2.4, 8.8, 2.1), "LowerArm": (2.1, 10.0, 1.85),
        "Neck": (2.8, 3.7, 2.9),
        "UpperFoot": (3.5, 11.6, 3.4), "LowerFoot": (4.0, 12.4, 2.6),
        "neck_lift": 0.9, "height_m": 1.84, "collision": [0.6, 1.85],
    },
    "female": {
        "LowerTorso": (4.3, 5.2, 7.0), "UpperTorso": (4.4, 6.0, 6.6),
        "UpperArm": (2.0, 8.2, 1.75), "LowerArm": (1.8, 9.4, 1.6),
        "Neck": (2.5, 3.8, 2.5),
        "UpperFoot": (3.4, 11.2, 3.5), "LowerFoot": (3.7, 12.0, 2.45),
        "neck_lift": 1.0, "height_m": 1.72, "collision": [0.6, 1.75],
    },
}
VANILLA_UNIT_M = 1.7 / 27.45   # vanilla: eyes at 27.45 units <-> eye height 1.7 m


def body_scales(body):
    sc = {}
    for name, (vx, vy, vz) in VANILLA.items():
        base = name.rstrip("RL") if name[-1] in "RL" and name not in body else name
        if base not in body:
            continue          # the head keeps the vanilla size
        tx, ty, tz = body[base]
        sc[name] = (tx / vx, ty / vy, tz / vz)
    # LowerArmL in vanilla is 2.5 x 8 x 2 like the right one
    sc["LowerArmL"] = sc["LowerArmR"]
    return sc


def make_shape(vanilla, sex):
    body = BODIES[sex]
    shape = copy.deepcopy(vanilla)
    shape.pop("animations", None)   # Player Model Lib adds every seraph animation (vanilla and modded) that is missing
    shape["editor"] = {"allAngles": True, "entityTextureMode": True}
    shape["textureWidth"], shape["textureHeight"] = TEX_W, TEX_H
    shape["textureSizes"] = {"seraph": [TEX_W, TEX_H]}
    shape["textures"] = {"seraph": f"{MODID}:entity/humanoid/{MODID}/{sex}/skin-tone04"}
    scale = body_scales(body)
    shift = {"Neck": (0, body["neck_lift"], 0)}
    reshape(shape["elements"], scale, shift)
    # stand on y = 0 like vanilla
    lo = min_y(shape)
    lt = find(shape["elements"], "LowerTorso")
    for k in ("from", "to", "rotationOrigin"):
        lt[k][1] = round(lt[k][1] - lo, 4)
    return shape


def min_y(shape):
    lo = 1e9
    for e, M in world_boxes(shape["elements"]):
        if not e.get("faces") or e["name"] in ("root",):
            continue
        if not any(f.get("texture") == "#seraph" for f in e["faces"].values()):
            continue
        if e["name"] in ("Knife", "saw", "saw2", "saw3", "saw4", "Shovel1", "Shovel2"):
            continue
        f, t = np.array(e["from"], float), np.array(e["to"], float)
        for c in [(x, y, z) for x in (f[0], t[0]) for y in (f[1], t[1]) for z in (f[2], t[2])]:
            lo = min(lo, (M @ np.array([*c, 1.0]))[1])
    return lo


def head_metrics(shape):
    top, eye = -1e9, None
    head = find(shape["elements"], "Head")
    for e, M in world_boxes(shape["elements"]):
        if e is head:
            f, t = np.array(e["from"], float), np.array(e["to"], float)
            ys = [(M @ np.array([x, y, z, 1.0]))[1] for x in (f[0], t[0]) for y in (f[1], t[1]) for z in (f[2], t[2])]
            top = max(ys)
            eye = (M @ np.array([f[0], f[1] + 2.15, (f[2] + t[2]) / 2, 1.0]))[1]
    return top, eye


# ============================================================== painting

SKIN_TONES = [  # (base rgb, lip rgb)
    ((247, 224, 208), (214, 136, 136)),
    ((240, 208, 184), (208, 124, 118)),
    ((231, 191, 162), (198, 116, 106)),
    ((220, 175, 141), (186, 104, 92)),
    ((206, 156, 120), (172, 96, 84)),
    ((196, 152, 109), (164, 98, 80)),
    ((178, 128, 92), (150, 84, 70)),
    ((160, 109, 75), (132, 74, 62)),
    ((138, 91, 61), (112, 62, 54)),
    ((113, 73, 49), (92, 52, 48)),
    ((89, 57, 39), (74, 44, 42)),
    ((67, 43, 31), (58, 36, 36)),
]


class Canvas:
    """Painting in texture space. `shade` multiplies the base colour, `tint` blends towards a colour."""

    def __init__(self, tone, lip, seed=7):
        self.h, self.w = TEX_H * RES, TEX_W * RES
        self.base = np.array(tone, np.float32) / 255.0
        self.lip = np.array(lip, np.float32) / 255.0
        self.shade = np.ones((self.h, self.w), np.float32)
        self.tint = np.zeros((self.h, self.w, 3), np.float32)
        self.tint_a = np.zeros((self.h, self.w), np.float32)
        rng = np.random.default_rng(seed)
        self.noise_fine = rng.normal(0, 1, (self.h, self.w)).astype(np.float32)
        self.noise_mid = smooth_noise(rng, self.h, self.w, 3)
        self.noise_low = smooth_noise(rng, self.h, self.w, 24)
        self.noise_red = smooth_noise(rng, self.h, self.w, 10)

    def region(self, uv):
        u1, v1, u2, v2 = uv
        x1, x2 = int(round(min(u1, u2) * RES)), int(round(max(u1, u2) * RES))
        y1, y2 = int(round(min(v1, v2) * RES)), int(round(max(v1, v2) * RES))
        return x1, y1, x2, y2

    def render(self):
        rgb = self.base[None, None, :] * self.shade[..., None]
        # skin is not grey: shadows go warmer, highlights a little cooler
        dark = np.clip(1.0 - self.shade, 0, 1)[..., None]
        rgb = rgb * (1 - 0.35 * dark) + rgb * np.array([1.08, 0.92, 0.86]) * 0.35 * dark
        rgb = rgb * (1 - self.tint_a[..., None]) + self.tint * self.tint_a[..., None]
        lum = 0.012 * self.noise_fine + 0.012 * self.noise_mid + 0.012 * self.noise_low
        rgb = rgb * (1 + lum[..., None])
        rgb[..., 0] *= 1 + 0.012 * self.noise_red
        rgb[..., 1] *= 1 - 0.006 * self.noise_red
        out = np.clip(rgb, 0, 1)
        return (out * 255 + 0.5).astype(np.uint8)


def smooth_noise(rng, h, w, cell):
    small = rng.normal(0, 1, (h // cell + 2, w // cell + 2)).astype(np.float32)
    im = Image.fromarray(small, "F").resize((w + cell * 2, h + cell * 2), Image.BICUBIC)
    a = np.array(im)[cell:cell + h, cell:cell + w]
    return a / (a.std() + 1e-6)


class Face:
    """One face of one element in texture space. a: 0..1 across (u), b: 0..1 down (v).
    w, h: real size of the face in model units (after reshaping), so features keep their size."""

    def __init__(self, cv, uv, w, h):
        self.cv = cv
        self.x1, self.y1, self.x2, self.y2 = cv.region(uv)
        self.w, self.h = w, h
        ys, xs = np.mgrid[self.y1:self.y2, self.x1:self.x2]
        self.a = (xs - self.x1 + 0.5) / max(1, self.x2 - self.x1)
        self.b = (ys - self.y1 + 0.5) / max(1, self.y2 - self.y1)
        self.sl = (slice(self.y1, self.y2), slice(self.x1, self.x2))

    # coordinates in units: z/u across, y up from the bottom
    @property
    def U(self):
        return self.a * self.w

    @property
    def Y(self):
        return (1 - self.b) * self.h

    def mul(self, m):
        self.cv.shade[self.sl] *= m.astype(np.float32)

    def blend(self, color, alpha):
        alpha = np.clip(alpha, 0, 1).astype(np.float32)
        c = np.array(color, np.float32)
        old_a = self.cv.tint_a[self.sl]
        new_a = old_a + alpha * (1 - old_a)
        mix = np.where(new_a[..., None] > 0, (self.cv.tint[self.sl] * old_a[..., None] * (1 - alpha[..., None]) +
                                              c * alpha[..., None]) / np.maximum(new_a[..., None], 1e-6), 0)
        self.cv.tint[self.sl] = mix
        self.cv.tint_a[self.sl] = new_a

    # ---- primitives (units) ----
    def blob(self, u, y, su, sy, amount):
        g = np.exp(-(((self.U - u) / su) ** 2 + ((self.Y - y) / sy) ** 2) / 2)
        self.mul(1 + amount * g)
        return g

    def tint_blob(self, color, u, y, su, sy, amount):
        g = np.exp(-(((self.U - u) / su) ** 2 + ((self.Y - y) / sy) ** 2) / 2)
        self.blend(color, amount * g)

    def line(self, p0, p1, width, amount):
        d = seg_dist(self.U, self.Y, p0, p1)
        g = np.exp(-(d / width) ** 2 / 2)
        self.mul(1 + amount * g)
        return g

    def band_y(self, y0, y1, soft, amount):
        m = smoothstep(y0 - soft, y0 + soft, self.Y) * (1 - smoothstep(y1 - soft, y1 + soft, self.Y))
        self.mul(1 + amount * m)

    def cylinder(self, k=0.10):
        self.mul(1 - k * (2 * self.a - 1) ** 2)

    def ends(self, top=0.0, bottom=0.0, soft=0.6):
        if top:
            self.mul(1 + top * np.exp(-(self.h - self.Y) / soft))
        if bottom:
            self.mul(1 + bottom * np.exp(-self.Y / soft))


def seg_dist(X, Y, p0, p1):
    p0, p1 = np.array(p0, float), np.array(p1, float)
    d = p1 - p0
    L2 = max(1e-9, d @ d)
    t = np.clip(((X - p0[0]) * d[0] + (Y - p0[1]) * d[1]) / L2, 0, 1)
    return np.hypot(X - (p0[0] + t * d[0]), Y - (p0[1] + t * d[1]))


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0 + 1e-9), 0, 1)
    return t * t * (3 - 2 * t)


def face_dims(shape, ename, fname):
    e = find(shape["elements"], ename)
    f, t = np.array(e["from"], float), np.array(e["to"], float)
    sx, sy, sz = np.abs(t - f)
    return {"north": (sx, sy), "south": (sx, sy), "east": (sz, sy), "west": (sz, sy),
            "up": (sx, sz), "down": (sx, sz)}[fname]


def faces_of(shape, ename):
    e = find(shape["elements"], ename)
    return {k: v for k, v in (e.get("faces") or {}).items() if v.get("enabled", True)}


def paint_skin(shape, sex, tone, lip):
    cv = Canvas(tone, lip)
    female = sex == "female"
    skin = cv.base
    rose = np.clip(skin * np.array([1.05, 0.78, 0.78]), 0, 1)
    lipc = cv.lip

    def F(ename, fname):
        uv = faces_of(shape, ename)[fname]["uv"]
        w, h = face_dims(shape, ename, fname)
        return Face(cv, uv, w, h)

    # ------------------------------------------------ head (front = west)
    f = F("Head", "west")                      # 5 x 5, u along +z
    W, H = f.w, f.h
    c = W / 2
    f.cylinder(0.12)
    f.blob(c, 4.2, 1.3, 0.6, 0.035)                                   # forehead
    f.band_y(2.62, 2.78, 0.08, -0.05)                                 # under the brow
    for s in (-1, 1):
        ex = c + s * 1.0
        f.blob(ex, 2.15, 0.75, 0.42, -0.10)                           # eye sockets
        f.blob(ex + s * 0.2, 1.55, 0.55, 0.3, -0.03)                  # under-eye
        f.tint_blob(rose, c + s * 1.35, 1.45, 0.55, 0.42, 0.20 if female else 0.13)   # cheeks
        f.line((c + s * 0.42, 1.35), (c + s * 0.72, 0.72), 0.07, -0.07)               # nasolabial fold
        f.blob(c + s * 2.2, 0.55, 0.45, 0.6, -0.07)                   # jaw corners
        f.blob(c + s * 1.7, 2.65, 0.5, 0.12, 0.03)                    # brow highlight
    # nose: bridge highlight, sides, tip, nostrils
    f.line((c, 2.45), (c, 1.45), 0.13, 0.07)
    for s in (-1, 1):
        f.line((c + s * 0.32, 2.3), (c + s * 0.42, 1.38), 0.1, -0.08)
        f.blob(c + s * 0.27, 1.2, 0.09, 0.06, -0.30)                  # nostril
    f.blob(c, 1.38, 0.22, 0.14, 0.06)                                  # tip
    f.band_y(1.08, 1.2, 0.05, -0.05)
    # philtrum and lips (Player Model Lib's mouth sits at y 0.65-0.95)
    for s in (-1, 1):
        f.line((c + s * 0.12, 1.12), (c + s * 0.14, 0.96), 0.04, -0.06)
    lip_amt = 0.55 if female else 0.40
    ul = np.exp(-(((f.U - c) / 0.48) ** 4 + ((f.Y - 1.0) / 0.07) ** 2))
    ll = np.exp(-(((f.U - c) / 0.42) ** 4 + ((f.Y - 0.55) / 0.1) ** 2))
    f.blend(lipc, lip_amt * np.maximum(ul, ll))
    f.mul(1 - 0.06 * ul + 0.05 * ll * (f.Y > 0.55))
    f.blob(c, 0.38, 0.35, 0.12, -0.06)                                 # under the lower lip
    f.blob(c, 0.18, 0.45, 0.18, 0.04)                                  # chin
    f.ends(bottom=-0.10, soft=0.25)

    for side in ("north", "south"):        # sides of the head, 5.5 deep; front is at a=1 (north) / a=0 (south)
        f = F("Head", side)
        front = (lambda a: a) if side == "north" else (lambda a: 1 - a)
        fa = front(f.a)
        f.mul(1 - 0.08 * np.exp(-((fa - 0.7) / 0.12) ** 2) * smoothstep(0.0, 1.2, f.Y) * (1 - smoothstep(1.5, 2.5, f.Y)))  # jaw
        ear_u = (1 - 0.55) if side == "north" else 0.55   # a = 1 is the front on north faces, 0 on south
        g = np.exp(-(((f.a - ear_u) * f.w / 0.55) ** 2 + ((f.Y - 2.25) / 0.85) ** 2))
        f.mul(1 - 0.06 * g + 0.05 * np.exp(-(((f.a - ear_u) * f.w / 0.3) ** 2 + ((f.Y - 2.3) / 0.5) ** 2)))
        f.tint_blob(rose, ear_u * f.w, 2.25, 0.4, 0.7, 0.12)
        f.blob(front(0.78) * f.w, 3.3, 0.5, 0.5, -0.04)                # temple
        f.ends(bottom=-0.10, soft=0.3)
        f.cylinder(0.06)
    f = F("Head", "east"); f.cylinder(0.08); f.ends(bottom=-0.08, soft=0.4)
    f = F("Head", "up"); f.mul(np.full_like(f.a, 1.02))
    f = F("Head", "down"); f.mul(np.full_like(f.a, 0.80))

    # ------------------------------------------------ neck
    for side in faces_of(shape, "Neck"):
        f = F("Neck", side)
        f.cylinder(0.10)
        f.ends(top=-0.25, soft=0.6)       # shadow under the jaw
        if side == "west":
            c = f.w / 2
            if not female:
                f.blob(c, f.h * 0.52, 0.22, 0.3, 0.07)
                f.blob(c, f.h * 0.40, 0.25, 0.15, -0.06)
            for s in (-1, 1):
                f.line((c + s * 0.95, f.h * 0.85), (c + s * 0.25, f.h * 0.08), 0.12, 0.04)  # neck muscles
            f.blob(c, 0.25, 0.3, 0.2, -0.08)            # notch
        if side == "east":
            f.line((f.w / 2, f.h), (f.w / 2, 0), 0.12, -0.04)

    # ------------------------------------------------ upper torso (chest / upper back)
    f = F("UpperTorso", "west")
    c = f.w / 2; H = f.h
    f.cylinder(0.08)
    for s in (-1, 1):
        # collarbones: highlight on the bone, shadow below
        f.line((c + s * 0.35, H - 0.45), (c + s * (c - 0.3), H - 0.25), 0.12, 0.07)
        f.line((c + s * 0.35, H - 0.75), (c + s * (c - 0.3), H - 0.6), 0.15, -0.06)
        if not female:
            px = c + s * f.w * 0.23
            f.blob(px, H * 0.62, f.w * 0.18, H * 0.16, 0.05)                    # pecs
            d = np.hypot((f.U - px) / (f.w * 0.24), (f.Y - H * 0.60) / (H * 0.24))
            f.mul(1 - 0.10 * np.exp(-((d - 1.0) / 0.12) ** 2) * (f.Y < H * 0.62))   # lower edge of the pec
            f.tint_blob(np.clip(lipc * 0.85, 0, 1), px, H * 0.47, 0.17, 0.15, 0.55)  # nipple
            f.blob(px, H * 0.47, 0.1, 0.1, -0.12)
            f.blob(c + s * f.w * 0.40, H * 0.70, 0.5, 0.9, -0.06)              # armpit edge
        else:
            px = c + s * f.w * 0.22
            f.blob(px, H * 0.50, f.w * 0.17, H * 0.17, 0.07)                    # bust highlight
            d = np.hypot((f.U - px) / (f.w * 0.21), (f.Y - H * 0.50) / (H * 0.21))
            f.mul(1 - 0.13 * np.exp(-((d - 1.0) / 0.14) ** 2) * (f.Y < H * 0.50))
            f.blob(c + s * f.w * 0.44, H * 0.55, 0.4, 1.0, -0.06)
    if female:
        f.line((c, H * 0.62), (c, H * 0.36), 0.18, -0.10)                      # cleavage
    else:
        f.line((c, H * 0.72), (c, H * 0.25), 0.12, -0.06)                      # sternum
        f.band_y(-1, H * 0.16, 0.3, -0.02)
    f.ends(bottom=-0.04, soft=0.4)

    f = F("UpperTorso", "east")             # back
    c = f.w / 2; H = f.h
    f.cylinder(0.08)
    f.line((c, H), (c, 0), 0.16, -0.07)                     # spine
    for s in (-1, 1):
        f.blob(c + s * f.w * 0.27, H * 0.55, f.w * 0.12, H * 0.2, 0.05)   # shoulder blades
        f.line((c + s * f.w * 0.17, H * 0.75), (c + s * f.w * 0.34, H * 0.32), 0.18, -0.07)
        f.blob(c + s * f.w * 0.3, H * 0.92, f.w * 0.18, 0.4, 0.04)        # trapezius
    for side in ("north", "south"):
        f = F("UpperTorso", side)
        f.cylinder(0.12)
        f.ends(top=0.04, soft=0.5)
        f.blob(f.w / 2, f.h * 0.78, f.w * 0.35, f.h * 0.15, -0.10)        # armpit
        if not female:
            f.blob(f.w / 2, f.h * 0.4, f.w * 0.3, f.h * 0.25, 0.03)        # lats
    f = F("UpperTorso", "up"); f.mul(np.full_like(f.a, 1.03))

    # ------------------------------------------------ lower torso (abdomen / hips)
    f = F("LowerTorso", "west")
    c = f.w / 2; H = f.h
    f.cylinder(0.10)
    navel_y = H * (0.60 if female else 0.55)
    f.blob(c, navel_y, 0.13, 0.17, -0.35)
    f.blob(c, navel_y - 0.18, 0.18, 0.08, 0.05)
    if not female:
        f.line((c, H), (c, navel_y + 0.2), 0.08, -0.07)                    # linea alba
        for yy in (H * 0.88, H * 0.73):
            f.line((c - f.w * 0.2, yy), (c + f.w * 0.2, yy - 0.05), 0.07, -0.05)
        for s in (-1, 1):
            f.blob(c + s * f.w * 0.12, H * 0.8, f.w * 0.08, H * 0.1, 0.03)
            f.line((c + s * f.w * 0.36, H * 0.55), (c + s * f.w * 0.16, H * 0.06), 0.14, -0.07)   # obliques / V
    else:
        for s in (-1, 1):
            f.line((c + s * f.w * 0.40, H * 0.4), (c + s * f.w * 0.2, H * 0.04), 0.16, -0.05)
            f.blob(c + s * f.w * 0.47, H * 0.85, 0.35, 0.8, -0.07)        # waist
            f.blob(c + s * f.w * 0.42, H * 0.25, 0.5, 0.6, 0.04)           # hips
        f.blob(c, H * 0.4, f.w * 0.25, H * 0.2, 0.03)
    f = F("LowerTorso", "east")
    c = f.w / 2; H = f.h
    f.cylinder(0.10)
    f.line((c, H), (c, H * 0.35), 0.14, -0.06)
    for s in (-1, 1):
        f.blob(c + s * 0.6, H * 0.42, 0.18, 0.16, -0.12)                  # lower back dimples
        f.blob(c + s * f.w * 0.28, H * 0.75, f.w * 0.12, H * 0.2, 0.03)
    f.line((c, H * 0.3), (c, 0), 0.1, -0.12)                              # top of the cleft (under the underwear)
    for side in ("north", "south"):
        f = F("LowerTorso", side)
        f.cylinder(0.12)
        if female:
            f.blob(f.w / 2, f.h * 0.85, f.w * 0.5, f.h * 0.15, -0.05)
    f = F("LowerTorso", "down"); f.mul(np.full_like(f.a, 0.85))

    # ------------------------------------------------ arms
    for side_name, s in (("R", -1), ("L", 1)):
        outer, inner = ("north", "south") if side_name == "R" else ("south", "north")
        # upper arm
        for fn in faces_of(shape, "UpperArm" + side_name):
            f = F("UpperArm" + side_name, fn)
            if fn in ("up", "down"):
                f.mul(np.full_like(f.a, 1.0 if fn == "up" else 0.92))
                continue
            f.cylinder(0.12)
            H = f.h
            if fn in ("west", outer):
                f.blob(f.w / 2, H * 0.82, f.w * 0.45, H * 0.16, 0.06)        # deltoid
                f.line((0.1, H * 0.62), (f.w - 0.1, H * 0.72), 0.2, -0.04)
            if fn == "west" and not female:
                f.blob(f.w / 2, H * 0.45, f.w * 0.3, H * 0.18, 0.05)          # biceps
            if fn == "east":
                f.blob(f.w / 2, H * 0.55, f.w * 0.3, H * 0.2, 0.035)          # triceps
                f.blob(f.w / 2, H * 0.05, f.w * 0.3, 0.2, -0.05)
            if fn == inner:
                f.ends(top=-0.15, soft=0.8)                                  # armpit
        # lower arm + hand
        en = "LowerArm" + side_name
        hand = 2.0 if not female else 1.85
        for fn in faces_of(shape, en):
            f = F(en, fn)
            if fn == "up":
                continue
            if fn == "down":            # fingertips
                f.tint_blob(rose, f.w / 2, f.h / 2, f.w, f.h, 0.25)
                f.mul(np.full_like(f.a, 1.04))
                continue
            H = f.h
            f.cylinder(0.12)
            wrist = hand
            f.band_y(wrist - 0.12, wrist + 0.05, 0.06, -0.06)                # wrist crease
            m = 1 - smoothstep(wrist - 0.3, wrist + 0.4, f.Y)               # hand mask
            f.blend(np.clip(skin * np.array([1.03, 0.97, 0.95]), 0, 1), 0.25 * m)
            if fn == "west":
                f.line((0.2, H - 0.25), (f.w - 0.2, H - 0.3), 0.08, -0.07)   # elbow crease
                # thumb
                f.line((f.w * 0.5, wrist - 0.2), (f.w * 0.5, wrist - 1.1), 0.12, -0.06)
                f.blob(f.w * 0.5, wrist - 1.15, 0.25, 0.1, 0.05)
            if fn == "east":
                f.blob(f.w / 2, H - 0.35, 0.35, 0.3, 0.06)                   # elbow
            if fn == outer:              # back of the hand: knuckles, fingers, nails
                k = wrist - hand * 0.48
                for i in range(4):
                    u = f.w * (0.16 + 0.226 * i)
                    f.blob(u, k, 0.16, 0.12, 0.06)
                    if i < 3:
                        g = f.w * (0.273 + 0.226 * i)
                        f.line((g, k - 0.1), (g, 0.0), 0.045, -0.12)
                    f.tint_blob(np.clip(rose * 1.08, 0, 1), u, 0.17, 0.14, 0.13, 0.45)   # nail
                    f.blob(u, 0.05, 0.16, 0.05, 0.06)
                    f.line((u - 0.12, k - 0.75), (u + 0.12, k - 0.75), 0.04, -0.07)    # finger joint
                f.line((0.1, wrist - 0.15), (f.w * 0.5, wrist - 0.35), 0.18, 0.03)        # tendons
            if fn == inner:              # palm
                pm = 1 - smoothstep(wrist - 0.1, wrist + 0.1, f.Y)
                f.blend(np.clip(skin * 1.06 + np.array([0.04, 0.0, 0.0]), 0, 1), 0.35 * pm)
                f.line((0.15, wrist - 0.55), (f.w - 0.2, wrist - 0.7), 0.04, -0.12)
                f.line((0.2, wrist - 0.85), (f.w - 0.15, wrist - 0.75), 0.04, -0.10)
                f.line((f.w * 0.6, wrist - 0.15), (f.w * 0.25, wrist - 0.9), 0.04, -0.10)  # life line
                for i in range(3):
                    g = f.w * (0.273 + 0.226 * i)
                    f.line((g, wrist - hand * 0.55), (g, 0.0), 0.04, -0.10)
                for yy in (0.35, 0.75):
                    f.band_y(yy - 0.02, yy + 0.02, 0.03, -0.06)

    # ------------------------------------------------ legs
    for side_name in ("R", "L"):
        outer, inner = ("north", "south") if side_name == "R" else ("south", "north")
        en = "UpperFoot" + side_name
        for fn in faces_of(shape, en):
            f = F(en, fn)
            if fn in ("up", "down"):
                f.mul(np.full_like(f.a, 0.9))
                continue
            f.cylinder(0.12)
            H = f.h
            if fn == "west":
                f.blob(f.w / 2, 0.55, 0.65, 0.5, 0.07)                       # knee cap
                f.blob(f.w / 2, 1.2, 0.8, 0.25, -0.05)
                f.blob(f.w * 0.5, H * 0.55, f.w * 0.3, H * 0.25, 0.035)      # quads
                f.line((f.w * 0.15, H * 0.95), (f.w * 0.75, H * 0.2), 0.25, -0.025)
            if fn == inner:
                f.ends(top=-0.12, soft=1.0)
            if fn == "east":
                f.ends(top=-0.10, soft=0.8)                                  # under the buttock
                f.band_y(0.25, 0.45, 0.1, -0.05)                             # back of the knee
        en = "LowerFoot" + side_name
        foot = 1.7 if not female else 1.55
        for fn in faces_of(shape, en):
            f = F(en, fn)
            H = f.h
            if fn == "up":
                continue
            if fn == "down":                                                  # sole
                f.blend(np.clip(skin * np.array([1.06, 1.0, 0.94]), 0, 1), 0.4)
                f.blob(f.w * 0.2, f.h / 2, f.w * 0.15, f.h * 0.3, 0.04)
                f.blob(f.w * 0.8, f.h / 2, f.w * 0.15, f.h * 0.35, 0.04)
                continue
            f.cylinder(0.12)
            f.band_y(foot - 0.1, foot + 0.15, 0.1, -0.04)                    # ankle
            if fn == "west":                                                  # shin and toes
                f.blob(f.w / 2, H - 0.5, 0.6, 0.45, 0.06)
                f.line((f.w / 2, H - 1.0), (f.w / 2, foot + 0.6), 0.22, 0.04)
                toe_w = f.w / 5.4
                big = 0 if side_name == "L" else 1      # big toe on the inner side
                for i in range(5):
                    t = i if big == 0 else 4 - i
                    u = toe_w * (0.6 + i * 1.05)
                    size = 1.25 if t == 0 else 1.0 - 0.06 * t
                    top = 0.55 * size
                    f.blob(u, top * 0.5, toe_w * 0.35, top * 0.45, 0.04)
                    if i < 4:
                        f.line((u + toe_w * 0.52, top + 0.05), (u + toe_w * 0.52, 0), 0.04, -0.15)
                    f.tint_blob(np.clip(rose * 1.08, 0, 1), u, top * 0.35, toe_w * 0.27, top * 0.22, 0.4)
                f.band_y(0.55, 0.7, 0.06, -0.06)                              # toe line
                for i in range(4):
                    f.line((toe_w * (0.7 + i * 1.05), 0.8), (toe_w * (0.9 + i * 0.6), foot - 0.2), 0.05, 0.035)
            if fn == "east":                                                  # calf and heel
                f.blob(f.w / 2, H * 0.72, f.w * 0.35, H * 0.14, 0.06)
                f.blob(f.w / 2, H * 0.52, f.w * 0.35, H * 0.08, -0.05)
                f.line((f.w / 2, H * 0.45), (f.w / 2, foot + 0.3), 0.12, 0.04)  # achilles
                f.blob(f.w / 2, 0.4, f.w * 0.3, 0.35, 0.05)
            if fn in (inner, outer):
                fu = f.a if fn == "north" else (1 - f.a)   # 0 at the back ... 1 at the front (toes)
                f.mul(1 + 0.05 * np.exp(-(((fu - 0.25) * f.w / 0.35) ** 2 + ((f.Y - foot - 0.15) / 0.22) ** 2)))  # ankle bone
                f.mul(1 + 0.05 * smoothstep(0.55, 0.9, fu) * (1 - smoothstep(foot, foot + 0.6, f.Y)))
                if fn == inner:                                              # arch
                    ar = np.exp(-(((fu - 0.55) * f.w / 0.9) ** 2 + ((f.Y - 0.15) / 0.22) ** 2))
                    f.mul(1 - 0.10 * ar)
                f.mul(1 + 0.04 * np.exp(-((fu - 0.85) * f.w / 0.7) ** 2) * (f.Y < H * 0.6) * (f.Y > foot + 0.4))  # shin

    img = cv.render()
    alpha = np.full(img.shape[:2] + (1,), 255, np.uint8)
    rgba = np.concatenate([img, alpha], axis=2)
    return Image.fromarray(rgba, "RGBA")


# ============================================================== underwear overlays

LINEN = (224, 212, 188)
UNDERWEAR = {
    "male": ["briefs", "shorts", "wrap"],
    "female": ["bikini", "leotard", "shortsandtop"],
}


def paint_underwear(shape, sex, kind, color=LINEN, seed=3):
    h, w = TEX_H * RES, TEX_W * RES
    alpha = np.zeros((h, w), np.float32)
    shade = np.ones((h, w), np.float32)
    rng = np.random.default_rng(seed)
    weave = 0.5 * rng.normal(0, 1, (h, w)).astype(np.float32)
    ys, xs = np.mgrid[0:h, 0:w]
    weave += 0.6 * np.sin(xs * 1.6) * np.sin(ys * 1.6)
    # the top of each thigh is hidden inside the hips: measure how much, so leg openings land on visible skin
    hidden = float(find(shape["elements"], "UpperFootR")["to"][1])

    def face(ename, fname):
        e = find(shape["elements"], ename)
        uv = e["faces"][fname]["uv"]
        fw, fh = face_dims(shape, ename, fname)
        return Face(_Dummy(), uv, fw, fh)

    def put(fc, mask, seam_top=None, seam_bottom=None):
        sl = fc.sl
        alpha[sl] = np.maximum(alpha[sl], mask)
        s = 1 - 0.08 * (2 * fc.a - 1) ** 2
        if seam_top is not None:
            s *= 1 - 0.18 * np.exp(-((fc.Y - seam_top) / 0.06) ** 2)
            s *= 1 + 0.08 * np.exp(-((fc.Y - seam_top + 0.14) / 0.05) ** 2)
        if seam_bottom is not None:
            s *= 1 - 0.18 * np.exp(-((fc.Y - seam_bottom) / 0.06) ** 2)
        shade[sl] = np.where(mask > 0, s, shade[sl])

    def step(x, e0, e1):
        return smoothstep(e0, e1, x)

    lower_sides = ["west", "east", "north", "south"]
    leg_sides = ["west", "east", "north", "south"]

    def briefs(top_frac, leg_cut, leg_len):
        for fn in lower_sides:
            fc = face("LowerTorso", fn)
            top = fc.h * top_frac
            if fn in ("north", "south"):   # leg opening rises on the hips
                top = fc.h * top_frac
            m = 1 - step(fc.Y, top - 0.04, top + 0.04)
            put(fc, m, seam_top=top)
        fc = face("LowerTorso", "down")
        put(fc, np.ones_like(fc.a))
        for side in ("R", "L"):
            outer = "north" if side == "R" else "south"
            for fn in leg_sides:
                fc = face("UpperFoot" + side, fn)
                bottom = fc.h - hidden - leg_len
                if fn == outer:
                    bottom = fc.h - hidden - leg_len * leg_cut
                m = step(fc.Y, bottom - 0.04, bottom + 0.04)
                put(fc, m, seam_bottom=bottom)

    def shorts(top_frac, length):
        briefs(top_frac, 1.0, length)
        for fn in ("west",):                      # drawstring
            fc = face("LowerTorso", fn)
            top = fc.h * top_frac
            g = np.exp(-(((fc.U - fc.w / 2) / 0.07) ** 2 + ((fc.Y - top + 0.5) / 0.35) ** 2))
            shade[fc.sl] *= 1 - 0.25 * g * (alpha[fc.sl] > 0)

    def top_band(y0_frac, y1_frac, front_cups=False):
        for fn in ("west", "east", "north", "south"):
            fc = face("UpperTorso", fn)
            y0, y1 = fc.h * y0_frac, fc.h * y1_frac
            if fn != "west":
                y1 = y0 + (y1 - y0) * 0.45
                y1 = y1 + 0 * fc.U
            elif front_cups:
                c = fc.w / 2
                cup = np.exp(-((np.abs(fc.U - c) - fc.w * 0.22) / (fc.w * 0.16)) ** 2)
                y1 = y0 + (y1 - y0) * (0.55 + 0.45 * cup)
            m = step(fc.Y, y0 - 0.04, y0 + 0.04) * (1 - step(fc.Y - y1, -0.04, 0.04))
            if front_cups and fn in ("west", "east"):      # shoulder straps
                c = fc.w / 2
                for sgn in (-1, 1):
                    su = c + sgn * fc.w * 0.27
                    st = np.exp(-((fc.U - su) / 0.16) ** 8) * (fc.Y > y0)
                    m = np.maximum(m, st)
            put(fc, m, seam_bottom=y0)
            if front_cups and fn == "west":
                c = fc.w / 2
                for s in (-1, 1):
                    g = np.exp(-(((fc.U - c - s * fc.w * 0.22) / (fc.w * 0.16)) ** 2 + ((fc.Y - fc.h * 0.52) / (fc.h * 0.12)) ** 2))
                    shade[fc.sl] *= 1 + 0.06 * g * (alpha[fc.sl] > 0)
                g = np.exp(-(((fc.U - c) / 0.18) ** 2))
                shade[fc.sl] *= 1 - 0.18 * g * (alpha[fc.sl] > 0)

    if kind == "briefs":
        briefs(0.42, 0.25, 1.0)
    elif kind == "shorts":
        shorts(0.62, 4.0)
    elif kind == "wrap":
        briefs(0.40, 0.6, 1.6)
        for fn in ("west", "east"):
            fc = face("LowerTorso", fn)
            d = np.abs((fc.U - fc.w / 2) * 0.35 - (fc.Y - fc.h * 0.2))
            shade[fc.sl] *= 1 - 0.12 * np.exp(-(d / 0.06) ** 2) * (alpha[fc.sl] > 0)
    elif kind == "bikini":
        briefs(0.36, 0.15, 0.7)
        top_band(0.30, 0.66, front_cups=True)
    elif kind == "leotard":
        for fn in lower_sides:
            fc = face("LowerTorso", fn)
            put(fc, np.ones_like(fc.a))
        fc = face("LowerTorso", "down"); put(fc, np.ones_like(fc.a))
        for fn in ("west", "east", "north", "south"):
            fc = face("UpperTorso", fn)
            if fn == "west":
                c = fc.w / 2
                neck = fc.h * 0.62 - 0.6 * np.exp(-((fc.U - c) / (fc.w * 0.25)) ** 2)
            elif fn == "east":
                neck = fc.h * 0.55 + 0 * fc.U
            else:
                neck = fc.h * 0.62 + 0 * fc.U
            m = 1 - step(fc.Y - neck, -0.04, 0.04)
            put(fc, m)
            if fn == "west":
                c = fc.w / 2
                for s in (-1, 1):
                    g = np.exp(-(((fc.U - c - s * fc.w * 0.22) / (fc.w * 0.16)) ** 2 + ((fc.Y - fc.h * 0.5) / (fc.h * 0.13)) ** 2))
                    shade[fc.sl] *= 1 + 0.06 * g * (alpha[fc.sl] > 0)
        for side in ("R", "L"):
            for fn in leg_sides:
                fc = face("UpperFoot" + side, fn)
                bottom = fc.h - hidden - (0.5 if fn in ("west", "east") else 0.2)
                put(fc, step(fc.Y, bottom - 0.04, bottom + 0.04), seam_bottom=bottom)
    elif kind == "shortsandtop":
        shorts(0.55, 3.2)
        top_band(0.32, 0.68, front_cups=True)

    rgb = np.array(color, np.float32)[None, None, :] / 255.0 * shade[..., None]
    rgb *= (1 + 0.022 * weave)[..., None]
    rgba = np.concatenate([np.clip(rgb, 0, 1) * 255, (alpha * 255)[..., None]], axis=2).astype(np.uint8)
    rgba[alpha <= 0] = 0
    return Image.fromarray(rgba, "RGBA")


class _Dummy:
    def region(self, uv):
        u1, v1, u2, v2 = uv
        return (int(round(min(u1, u2) * RES)), int(round(min(v1, v2) * RES)),
                int(round(max(u1, u2) * RES)), int(round(max(v1, v2) * RES)))


# ============================================================== Player Model Lib config

EYES = ["smokyquartz", "corundum", "black", "cadmium-orange", "goldenrod", "sand", "aquamarine", "azure",
        "sapphire", "phthalo-blue", "forest-green", "dark-green", "malachite"]
FACES = ["neutral", "kind", "smirk", "grin", "serious", "thoughtful", "determined", "caring", "mellow",
         "adequate", "indifferent", "tired", "weary", "exhausted", "sad", "very-sad", "upset", "angry", "fierce"]
NOSES = ["straight", "snub", "pointy", "hawk", "eagle", "broken", "none"]
EARS = ["round", "cup", "none"]


def parts_from_vanilla(player_json):
    def walkp(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k.lower() == "skinnableparts":
                    return v
                r = walkp(v)
                if r:
                    return r
        if isinstance(o, list):
            for v in o:
                r = walkp(v)
                if r:
                    return r
    return {p["code"]: p for p in walkp(player_json)}


def gameloc(p):
    return p if ":" in p else "game:" + p


def model_config(sex, vparts, shape):
    tex = f"{MODID}:entity/humanoid/{MODID}/{sex}"
    parts = []
    parts.append({
        "code": "baseskin", "type": "texture", "textureTarget": "seraph",
        "targetSkinParts": ["base", "nose", "ears"], "overlayTexture": False, "priority": 0,
        "variants": [{"code": f"tone{i + 1:02d}", "texture": f"{tex}/skin-tone{i + 1:02d}",
                      "color": int("%03d%03d%03d" % SKIN_TONES[i][0])} for i in range(len(SKIN_TONES))],
    })
    parts.append({
        "code": "eyecolor", "type": "texture", "textureTarget": "playermodellib-iris",
        "targetSkinParts": ["facialexpression"],
        "variants": [{"code": e, "texture": f"playermodellib:eyes/{e}"} for e in EYES],
    })
    parts.append({
        "code": "underwear", "type": "texture", "textureTarget": "seraph", "targetSkinParts": ["base"],
        "overlayTexture": True, "overlayMode": "Normal", "useDropDown": True, "priority": 1,
        "variants": [{"code": u, "texture": f"{tex}/underwear-{u}"} for u in UNDERWEAR[sex]],
    })
    for code in ("voicetype", "voicepitch"):
        p = copy.deepcopy(vparts[code])
        for v in p["variants"]:
            if "sound" in v:
                v["sound"] = gameloc(v["sound"])
        p.pop("colbreak", None)
        parts.append(p)
    parts[-1]["colBreak"] = True
    for code in ("hairbase", "hairextra", "mustache", "beard"):
        p = copy.deepcopy(vparts[code])
        p["shapeTemplate"]["base"] = gameloc(p["shapeTemplate"]["base"])
        if sex == "female" and code in ("mustache", "beard"):
            pass  # left available: players decide
        parts.append(p)
    hc = copy.deepcopy(vparts["haircolor"])
    hc["textureTemplate"] = gameloc(hc["textureTemplate"])
    hc["targetSkinParts"] = ["hairbase", "hairextra", "mustache", "beard"]
    parts.append(hc)
    parts.append({"code": "facialexpression", "type": "shape",
                  "variants": [{"code": c, "shape": {"base": f"playermodellib:seraphfaces/{c}"}} for c in FACES]})
    parts.append({"code": "nose", "type": "shape", "useDropDown": True,
                  "shapeTemplate": {"base": f"{MODID}:entity/humanoid/{MODID}/nose/{{code}}"},
                  "variants": [{"code": n} for n in NOSES]})
    parts.append({"code": "ears", "type": "shape", "useDropDown": True,
                  "shapeTemplate": {"base": f"{MODID}:entity/humanoid/{MODID}/ears/{{code}}"},
                  "variants": [{"code": n} for n in EARS]})
    # female: beard/mustache default to none (first variant); hair defaults are the vanilla order

    body = BODIES[sex]
    top, eye = head_metrics(shape)
    msf = body["height_m"] / (top * VANILLA_UNIT_M)
    eye_m = eye * VANILLA_UNIT_M * msf
    return {
        "ShapePath": f"{MODID}:entity/humanoid/{MODID}/{sex}",
        "BaseShapeCode": "playermodellib:seraph",
        "Group": MODID,
        "Icon": f"{MODID}:icons/{sex}",
        "GroupIcon": f"{MODID}:icons/group",
        "SkinnableParts": parts,
        # Player Model Lib multiplies EyeHeight and CollisionBox by ModelSizeFactor (and the size slider),
        # so these are the unscaled values that come out right after that.
        "CollisionBox": [round(body["collision"][0] / msf, 3), round(body["collision"][1] / msf, 3)],
        "EyeHeight": round(eye_m / msf, 3),
        "SizeRange": [0.9, 1.1],
        "MaxCollisionBox": [0.8, 1.99],
        "MinCollisionBox": [0.1, 0.1],
        "MaxEyeHeight": 1.95,
        "MinEyeHeight": 0.1,
        "ModelSizeFactor": round(msf, 4),
        "GuiModelScale": 1.0,
        "StepHeight": 0.6,
    }, {"height_units": top, "eye_units": eye, "msf": msf, "eye_m": eye_m}


def lang():
    L = {
        f"{MODID}:playermodel-male": "Human (male)",
        f"{MODID}:playermodel-female": "Human (female)",
        f"{MODID}:modeldesc-male": "A realistically proportioned man: human height, longer legs, broader shoulders and detailed skin.",
        f"{MODID}:modeldesc-female": "A realistically proportioned woman: human height, longer legs, a defined waist and hips and detailed skin.",
        f"game:playermodelgroup-{MODID}": "Realistic Humans",
        f"{MODID}:playermodel-{MODID}": "Realistic Humans",
        "game:skinpart-nose": "Nose",
        "game:skinpart-ears": "Ears",
    }
    names = ["Porcelain", "Fair", "Light", "Light beige", "Beige", "Olive", "Tan", "Caramel", "Brown",
             "Dark brown", "Deep brown", "Ebony"]
    for i, n in enumerate(names):
        L[f"game:skinpart-baseskin-tone{i + 1:02d}"] = n
        L[f"game:color-tone{i + 1:02d}"] = n
    for k, v in {"briefs": "Linen briefs", "shorts": "Linen shorts", "wrap": "Loin wrap", "bikini": "Linen two-piece",
                 "leotard": "Linen leotard", "shortsandtop": "Linen shorts and top"}.items():
        L[f"game:skinpart-underwear-{k}"] = v
    for n in NOSES:
        L[f"game:skinpart-nose-{n}"] = n.capitalize() if n != "none" else "None (flat)"
    for n in EARS:
        L[f"game:skinpart-ears-{n}"] = {"round": "Round", "cup": "Cupped", "none": "None (flat)"}[n]
    return L


# ============================================================== icons

def make_icons(root, shapes, skins):
    from render_preview import collect_faces, render
    out = os.path.join(root, "assets", MODID, "textures", "icons")
    os.makedirs(out, exist_ok=True)
    busts = {}
    for sex in ("male", "female"):
        arr = np.array(skins[sex])
        faces = collect_faces(shapes[sex], {"seraph": arr}, TEX_W, TEX_H, default_tex=arr)
        full = render(faces, 20, px=6)
        busts[sex] = full
        bbox = full.getbbox()
        full = full.crop(bbox)
        # head and shoulders
        w, h = full.size
        bust = full.crop((0, 0, w, int(w * 1.0)))
        icon = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
        b = bust.copy(); b.thumbnail((32, 32), Image.LANCZOS)
        icon.alpha_composite(b, ((32 - b.width) // 2, 32 - b.height))
        icon.save(os.path.join(out, f"{sex}.png"))
    g = Image.new("RGBA", (32, 44), (0, 0, 0, 0))
    for i, sex in enumerate(("male", "female")):
        f = busts[sex].crop(busts[sex].getbbox())
        f.thumbnail((15, 42), Image.LANCZOS)
        g.alpha_composite(f, (1 + i * 16, 43 - f.height))
    g.save(os.path.join(out, "group.png"))
    return busts


# ============================================================== nose and ear shapes

def copy_face_parts(vdir, A):
    """Copies of the vanilla nose and ear shapes that use our skin texture.

    The vanilla ones use the 64x152 vanilla skin, and Player Model Lib lays the skin colour over a part's texture
    pixel for pixel without resizing, so our 256x608 skin would land on the wrong pixels (a black nose). With our
    texture as their base the sizes match. Geometry and UVs are unchanged.
    """
    for kind, codes in (("nose", NOSES), ("ears", EARS)):
        src = None
        for cand in (os.path.join(vdir, "shapes", "entity", "humanoid", "seraphskinparts", kind),
                     os.path.join(vdir, "shapes", "seraphskinparts", kind)):
            if os.path.isdir(cand):
                src = cand
        if src is None:
            raise SystemExit(f"vanilla {kind} shapes not found under {vdir}")
        out = os.path.join(A, "shapes", "entity", "humanoid", MODID, kind)
        os.makedirs(out, exist_ok=True)
        for code in codes:
            shape = load_json(os.path.join(src, f"{code}.json"))
            shape.pop("editor", None)
            shape["textureWidth"], shape["textureHeight"] = TEX_W, TEX_H
            shape["textureSizes"] = {"seraph": [TEX_W, TEX_H]}
            shape["textures"] = {"seraph": f"{MODID}:entity/humanoid/{MODID}/male/skin-tone04"}
            with open(os.path.join(out, f"{code}.json"), "w", encoding="utf-8") as fh:
                json.dump(shape, fh, indent=1)


# ============================================================== main

def main():
    root, vdir = sys.argv[1], sys.argv[2]
    vanilla = load_json(os.path.join(vdir, "shapes", "entity", "humanoid", "seraph-faceless.json")) \
        if os.path.exists(os.path.join(vdir, "shapes", "entity", "humanoid")) else load_json(os.path.join(vdir, "shapes", "seraph-faceless.json"))
    pj = os.path.join(vdir, "entities", "humanoid", "player.json")
    if not os.path.exists(pj):
        pj = os.path.join(vdir, "entities", "player.json")
    vparts = parts_from_vanilla(load_json(pj))
    A = os.path.join(root, "assets", MODID)
    shapes, skins, configs, info = {}, {}, {}, {}
    for sex in ("male", "female"):
        shape = make_shape(vanilla, sex)
        shapes[sex] = shape
        d = os.path.join(A, "shapes", "entity", "humanoid", MODID)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, f"{sex}.json"), "w", encoding="utf-8") as fh:
            json.dump(shape, fh, indent=1)
        td = os.path.join(A, "textures", "entity", "humanoid", MODID, sex)
        os.makedirs(td, exist_ok=True)
        for i, (tone, lip) in enumerate(SKIN_TONES):
            img = paint_skin(shape, sex, tone, lip)
            img.save(os.path.join(td, f"skin-tone{i + 1:02d}.png"), optimize=True)
            if i == 3:
                skins[sex] = img
        for u in UNDERWEAR[sex]:
            paint_underwear(shape, sex, u).save(os.path.join(td, f"underwear-{u}.png"), optimize=True)
        configs[sex], info[sex] = model_config(sex, vparts, shape)

    copy_face_parts(vdir, A)

    cd = os.path.join(A, "config", "customplayermodels")
    os.makedirs(cd, exist_ok=True)
    with open(os.path.join(cd, f"{MODID}.json"), "w", encoding="utf-8") as fh:
        json.dump(configs, fh, indent=2)
    ld = os.path.join(A, "lang")
    os.makedirs(ld, exist_ok=True)
    with open(os.path.join(ld, "en.json"), "w", encoding="utf-8") as fh:
        json.dump(lang(), fh, indent=2, ensure_ascii=False)
    make_icons(root, shapes, skins)
    for sex, i in info.items():
        print(f"{sex}: model {i['height_units']:.2f} units tall, ModelSizeFactor {i['msf']:.3f}, eye height {i['eye_m']:.2f} m")


if __name__ == "__main__":
    main()
