"""Shared helpers for the Realistic Humans generator and preview renderer.

Vintage Story shape JSON: elements with from/to/rotationOrigin in the parent's local frame (relative to the
parent's `from`), rotationX/Y/Z in degrees about rotationOrigin, faces north/east/south/west/up/down with
uv = [u1, v1, u2, v2] in texture units (textureWidth x textureHeight).
"""
import json, math, re

import numpy as np


def load_json(path):
    """Load VS JSON (JSON5-ish: comments, trailing commas, unquoted keys are tolerated for the common cases)."""
    s = open(path, encoding="utf-8-sig").read()
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        pass
    s = re.sub(r"(?m)^\s*//.*$", "", s)
    s = re.sub(r"/\*.*?\*/", "", s, flags=re.S)
    s = re.sub(r'(?<=[{,\s])([A-Za-z_][A-Za-z0-9_]*)\s*:', r'"\1":', s)
    s = re.sub(r",(\s*[}\]])", r"\1", s)
    return json.loads(s)


def walk(elements, parent=None):
    for e in elements:
        yield e, parent
        yield from walk(e.get("children", []), e)


def find(elements, name):
    for e, _ in walk(elements):
        if e.get("name") == name:
            return e
    return None


# ---------------------------------------------------------------- reshaping

def reshape(elements, scale, shift, parent_scale=(1.0, 1.0, 1.0)):
    """Resize elements in place.

    Every element is scaled about its own joint (rotationOrigin) by scale[name] (default 1,1,1) and moved by
    shift[name] (default 0). The joint itself follows the parent's scaling, so limbs stay attached where they
    were on the parent (proportionally), and children keep their place relative to the resized parent.
    Attachment points are scaled with their element.
    """
    ps = np.array(parent_scale, float)
    for e in elements:
        s = np.array(scale.get(e["name"], (1.0, 1.0, 1.0)), float)
        t = np.array(shift.get(e["name"], (0.0, 0.0, 0.0)), float)
        f = np.array(e.get("from", [0, 0, 0]), float)
        to = np.array(e.get("to", [0, 0, 0]), float)
        j = np.array(e.get("rotationOrigin", e.get("from", [0, 0, 0])), float)
        j2 = j * ps + t
        e["from"] = r3(j2 + (f - j) * s)
        e["to"] = r3(j2 + (to - j) * s)
        e["rotationOrigin"] = r3(j2)
        for ap in e.get("attachmentpoints", []) or []:
            for i, k in enumerate(("posX", "posY", "posZ")):
                if k in ap:
                    ap[k] = round(float(ap[k]) * s[i], 4)
        if e.get("children"):
            reshape(e["children"], scale, shift, s)


def r3(v):
    return [round(float(x), 4) for x in v]


# ---------------------------------------------------------------- transforms

def rot_matrix(e):
    rx, ry, rz = (math.radians(e.get(k, 0) or 0) for k in ("rotationX", "rotationY", "rotationZ"))
    cx, sx, cy, sy, cz, sz = math.cos(rx), math.sin(rx), math.cos(ry), math.sin(ry), math.cos(rz), math.sin(rz)
    Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return Rx @ Ry @ Rz


def world_boxes(elements, M=None, origin=None, pose=None):
    """Yield (element, 4x4 matrix mapping element-parent-local coords to world) for every element."""
    if M is None:
        M = np.eye(4)
    if origin is None:
        origin = np.zeros(3)
    for e in elements:
        ro = np.array(e.get("rotationOrigin", [0, 0, 0]), float)
        R = rot_matrix(e)
        if pose and e["name"] in pose:
            R = R @ rot_matrix(pose[e["name"]])
        L = np.eye(4)
        T1 = np.eye(4); T1[:3, 3] = ro
        Rm = np.eye(4); Rm[:3, :3] = R
        T2 = np.eye(4); T2[:3, 3] = -ro
        L = T1 @ Rm @ T2
        Me = M @ L                       # maps this element's (parent-local) coords to world
        yield e, Me
        if e.get("children"):
            f = np.array(e.get("from", [0, 0, 0]), float)
            Tc = np.eye(4); Tc[:3, 3] = f   # children are relative to this element's `from`
            yield from world_boxes(e["children"], Me @ Tc, None, pose)


# Face corner layout: for each face, the 3D corner for texture (u0,v0), (u1,v0), (u0,v1) in unit-box coords.
# Minecraft/VS convention: v grows downward on side faces.
FACE_BASIS = {
    "north": ((1, 1, 0), (0, 1, 0), (1, 0, 0)),
    "south": ((0, 1, 1), (1, 1, 1), (0, 0, 1)),
    "east":  ((1, 1, 1), (1, 1, 0), (1, 0, 1)),
    "west":  ((0, 1, 0), (0, 1, 1), (0, 0, 0)),
    "up":    ((0, 1, 0), (1, 1, 0), (0, 1, 1)),
    "down":  ((0, 0, 1), (1, 0, 1), (0, 0, 0)),
}
FACE_NORMAL = {"north": (0, 0, -1), "south": (0, 0, 1), "east": (1, 0, 0), "west": (-1, 0, 0),
               "up": (0, 1, 0), "down": (0, -1, 0)}
