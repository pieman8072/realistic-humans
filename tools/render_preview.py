"""Software preview renderer for Vintage Story shapes (orthographic, textured, z-buffered).

Usage: python3 tools/render_preview.py <shape.json> <texture.png> <out.png> [--tex-units 32x76] [--px 10]
       [--overlay extra_shape.json:texture.png ...]
Renders front, three-quarter, side and back views side by side. Only for checking proportions and texture
placement; lighting is a simple approximation of the game's.
"""
import argparse, math, sys, os

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(__file__))
from shapelib import load_json, world_boxes, FACE_BASIS, FACE_NORMAL, find  # noqa: E402


def collect_faces(shape, tex_images, tw, th, default_tex=None, parent_lookup=None, hidden=()):
    """Return list of (P00, Pu, Pv, normal, uvrect, rotation, image) in world coords."""
    out = []
    elems = shape["elements"]
    for e, M in world_boxes(elems):
        if e.get("name") in hidden:
            continue
        f = np.array(e.get("from", [0, 0, 0]), float)
        t = np.array(e.get("to", [0, 0, 0]), float)
        for fname, face in (e.get("faces") or {}).items():
            if face.get("enabled") is False:
                continue
            tex = (face.get("texture") or "").lstrip("#")
            img = tex_images.get(tex, default_tex)
            if img is None or tex == "null":
                continue
            b0, bu, bv = (np.array(c, float) for c in FACE_BASIS[fname])
            c0 = f + (t - f) * b0
            cu = f + (t - f) * bu
            cv = f + (t - f) * bv
            w = lambda p: (M @ np.append(p, 1.0))[:3]
            P0, Pu, Pv = w(c0), w(cu), w(cv)
            n = (M[:3, :3] @ np.array(FACE_NORMAL[fname], float))
            out.append((P0, Pu - P0, Pv - P0, n, face.get("uv", [0, 0, 0, 0]), int(face.get("rotation", 0) or 0), img, tw, th))
    return out


def render(faces, yaw_deg, px=10, size=(None, None), center=None):
    yaw = math.radians(yaw_deg)
    # camera looks from -X (the model's front) when yaw = 0
    cy, sy = math.cos(yaw), math.sin(yaw)
    R = np.array([[sy, 0, cy], [0, 1, 0], [-cy, 0, sy]])     # rows: screen-right, up, depth (towards viewer +)
    pts = []
    for P0, du, dv, n, uv, rot, img, tw, th in faces:
        pts += [R @ P0, R @ (P0 + du), R @ (P0 + dv), R @ (P0 + du + dv)]
    pts = np.array(pts)
    lo, hi = pts.min(0) - 1, pts.max(0) + 1
    W = int((hi[0] - lo[0]) * px) + 1
    H = int((hi[1] - lo[1]) * px) + 1
    color = np.zeros((H, W, 4), np.float32)
    zbuf = np.full((H, W), -1e9, np.float32)
    light = R.T @ np.array([0.35, 0.8, 0.6]); light /= np.linalg.norm(light)
    for P0, du, dv, n, uv, rot, img, tw, th in faces:
        nn = R @ n
        if nn[2] <= 1e-6:
            continue
        shade = 0.55 + 0.45 * max(0.0, float(n @ light) / (np.linalg.norm(n) + 1e-9))
        arr = img
        ih, iw = arr.shape[:2]
        lu, lv = np.linalg.norm(du), np.linalg.norm(dv)
        nu = max(2, int(lu * px * 2) + 2)
        nv = max(2, int(lv * px * 2) + 2)
        a = (np.arange(nu) + 0.5) / nu
        b = (np.arange(nv) + 0.5) / nv
        A, B = np.meshgrid(a, b)
        P = P0[None, None, :] + A[..., None] * du + B[..., None] * dv
        S = P @ R.T
        # texture coords with rotation
        ra, rb = A, B
        if rot == 90:
            ra, rb = B, 1 - A
        elif rot == 180:
            ra, rb = 1 - A, 1 - B
        elif rot == 270:
            ra, rb = 1 - B, A
        u = uv[0] + (uv[2] - uv[0]) * ra
        v = uv[1] + (uv[3] - uv[1]) * rb
        tx = np.clip((u / tw * iw).astype(int), 0, iw - 1)
        ty = np.clip((v / th * ih).astype(int), 0, ih - 1)
        c = arr[ty, tx].astype(np.float32) / 255.0
        X = ((S[..., 0] - lo[0]) * px).astype(int)
        Y = ((hi[1] - S[..., 1]) * px).astype(int)
        Z = S[..., 2]
        m = (c[..., 3] > 0.5) & (X >= 0) & (X < W) & (Y >= 0) & (Y < H)
        X, Y, Z, c = X[m], Y[m], Z[m], c[m]
        order = np.argsort(Z)
        X, Y, Z, c = X[order], Y[order], Z[order], c[order]
        upd = Z > zbuf[Y, X]
        X, Y, Z, c = X[upd], Y[upd], Z[upd], c[upd]
        zbuf[Y, X] = Z
        rgb = c[:, :3] * shade
        color[Y, X, :3] = rgb
        color[Y, X, 3] = 1.0
    return Image.fromarray((np.clip(color, 0, 1) * 255).astype(np.uint8), "RGBA")


def sheet(views, bg=(70, 78, 90)):
    H = max(v.height for v in views)
    W = sum(v.width for v in views) + 20 * (len(views) + 1)
    out = Image.new("RGBA", (W, H + 40), bg + (255,))
    x = 20
    for v in views:
        out.alpha_composite(v, (x, 20 + H - v.height))
        x += v.width + 20
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("shape")
    ap.add_argument("texture")
    ap.add_argument("out")
    ap.add_argument("--px", type=int, default=10)
    ap.add_argument("--overlay", action="append", default=[], help="shape.json:texture.png stepped onto the model")
    a = ap.parse_args()
    shape = load_json(a.shape)
    tw, th = shape.get("textureWidth", 32), shape.get("textureHeight", 76)
    img = np.array(Image.open(a.texture).convert("RGBA"))
    faces = collect_faces(shape, {"seraph": img}, tw, th, default_tex=img)
    views = [render(faces, y, a.px) for y in (0, 35, 90, 180)]
    sheet(views).save(a.out)
    print("wrote", a.out)


if __name__ == "__main__":
    main()
