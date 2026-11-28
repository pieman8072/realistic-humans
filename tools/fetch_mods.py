"""Download Mod DB mods (and, recursively, the mods they depend on) into a Mods folder.

Usage: python3 tools/fetch_mods.py <mods_dir> <game_version> <modid,modid,...> [<log.json>]
Uses https://mods.vintagestory.at/api/v2/mods/install-information. A mod with no release for the exact game
version is retried without a version. Never fails the build by itself: missing mods are reported, and the
server test then shows what didn't load.
"""
import json, os, sys, urllib.request, zipfile, io

BASE = "https://mods.vintagestory.at"
mods_dir, gv, wanted = sys.argv[1], sys.argv[2], [m for m in sys.argv[3].split(",") if m.strip()]
log_path = sys.argv[4] if len(sys.argv) > 4 else None
os.makedirs(mods_dir, exist_ok=True)
log, done = {}, set()


def info(ids, version):
    url = f"{BASE}/api/v2/mods/install-information?ids={','.join(ids)}" + (f"&gv={version}" if version else "")
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.load(r).get("data", {})


def deps_of(path):
    try:
        with zipfile.ZipFile(path) as z:
            name = next((n for n in z.namelist() if n.lower() == "modinfo.json"), None)
            if not name:
                return []
            text = z.read(name).decode("utf-8-sig")
            import re
            text = re.sub(r",(\s*[}\]])", r"\1", text)
            mi = json.loads(text)
            d = {k.lower(): v for k, v in mi.items()}.get("dependencies", {}) or {}
            return [k for k in d if k.lower() not in ("game", "survival", "creative")]
    except Exception as e:
        print(f"::warning::could not read modinfo of {path}: {e}")
        return []


queue = list(wanted)
while queue:
    batch = [m for m in dict.fromkeys(queue) if m not in done]
    queue = []
    if not batch:
        break
    try:
        data = info(batch, gv)
    except Exception as e:
        print(f"::warning::Mod DB lookup failed for {batch}: {e}")
        break
    for mid in batch:
        done.add(mid)
        entry = data.get(mid) or {}
        if "fileUrl" not in entry:
            # no release tagged for this exact version: try older patch versions of the same minor, then none
            tries = []
            parts = gv.split(".") if gv else []
            if len(parts) >= 3 and parts[2].isdigit():
                tries = [f"{parts[0]}.{parts[1]}.{p}" for p in range(int(parts[2]) - 1, -1, -1)]
            for v in tries + [None]:
                try:
                    e2 = info([mid], v).get(mid) or {}
                except Exception:
                    e2 = {}
                if "fileUrl" in e2:
                    print(f"  {mid}: no release for {gv}, using the one for {v or 'any version'}")
                    entry = e2
                    break
        log[mid] = entry
        if "fileUrl" not in entry:
            print(f"::warning::{mid}: no download on the Mod DB ({entry})")
            continue
        url = entry["fileUrl"]
        if url.startswith("/"):
            url = BASE + url
        dest = os.path.join(mods_dir, entry.get("fileName") or os.path.basename(url))
        print(f"  {mid}: {url}")
        try:
            urllib.request.urlretrieve(url, dest)
        except Exception as e:
            print(f"::warning::{mid}: download failed: {e}")
            continue
        queue += deps_of(dest)

if log_path:
    json.dump(log, open(log_path, "w"), indent=2)
