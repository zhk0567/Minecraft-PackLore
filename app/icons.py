# -*- coding: utf-8 -*-
"""从本机整合包 mods/*.jar 与原版 client jar 解析物品/方块贴图。

立方体类方块优先合成 wiki 风格等距 3D 预览；否则回退 2D 物品贴图。
生成 PNG 写入 data/cache/（gitignore），不把模组资源提交进仓库。
"""
from __future__ import annotations

import json
import os
import re
import threading
import zipfile
from collections import OrderedDict
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from config import DATA_DIR, PACK_ROOT

_bytes_lock = threading.Lock()
_bytes_cache: OrderedDict[str, tuple[bytes, str] | None] = OrderedDict()
_jar_locks_guard = threading.Lock()
_jar_locks: dict[str, threading.Lock] = {}
_BYTES_CACHE_MAX = 4096

ISO_CACHE_DIR = DATA_DIR / "cache" / "iso_v1"
ISO_SIZE = 16
ISO_SHADE_LEFT = 0.82
ISO_SHADE_RIGHT = 0.62
GRASS_TINT = (0x91, 0xBD, 0x59)
FOLIAGE_TINT = (0x77, 0xAB, 0x2F)

_FLAT_PARENT_MARKERS = (
    "/item/generated",
    "/item/handheld",
    "/item/handheld_rod",
    "/item/handheld_mace",
    "/item/template_banner",
    "/item/template_bed",
    "/item/template_spawn_egg",
    "/item/template_skull",
    "builtin/generated",
    "builtin/entity",
)
_CUBE_PARENT_MARKERS = (
    "/block/cube_all",
    "/block/cube_bottom_top",
    "/block/cube_column",
    "/block/cube_column_horizontal",
    "/block/cube_directional",
    "/block/cube_mirrored_all",
    "/block/cube_mirrored",
    "/block/cube_top",
    "/block/cube",
    "/block/orientable_with_bottom",
    "/block/orientable_vertical",
    "/block/orientable",
    "/block/leaves",
    "/block/grass_block",
)

# 1x1 transparent PNG used for misses (also cached per id)
TRANSPARENT_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
    b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)

_JSON_COMMENT = re.compile(r"//.*?$", re.M)


def _candidates(item_id: str) -> list[str]:
    if ":" not in item_id:
        return []
    ns, path = item_id.split(":", 1)
    path = path.replace(".", "/")
    base = path.split("/")[-1]
    return [
        f"assets/{ns}/textures/block/{path}.png",
        f"assets/{ns}/textures/block/{base}.png",
        f"assets/{ns}/textures/block/{base}_front.png",
        f"assets/{ns}/textures/block/{base}_top.png",
        f"assets/{ns}/textures/block/{base}_side.png",
        f"assets/{ns}/textures/item/{path}.png",
        f"assets/{ns}/textures/item/{base}.png",
        f"assets/{ns}/textures/items/{base}.png",
        f"assets/{ns}/textures/blocks/{base}.png",
    ]


def _discover_extra_jars(root: Path) -> list[Path]:
    jars: list[Path] = []
    env_jar = os.environ.get("PACKLORE_VANILLA_JAR", "").strip()
    if env_jar:
        p = Path(env_jar)
        if p.exists():
            jars.append(p)

    fabric = root / ".fabric" / "remappedJars"
    if fabric.exists():
        jars.extend(fabric.rglob("client*.jar"))

    cur = root
    for _ in range(5):
        versions = cur / "versions"
        if versions.exists():
            for cand in versions.glob("*/1.20.1.jar"):
                jars.append(cand)
            for cand in versions.glob("*/*.jar"):
                if cand.stat().st_size > 10_000_000 and "forge" not in cand.name.lower():
                    jars.append(cand)
        if cur.parent == cur:
            break
        cur = cur.parent
    return jars


def _indexable_asset(norm: str) -> bool:
    if "/textures/" in norm and norm.endswith(".png"):
        return True
    if "/models/" in norm and norm.endswith(".json"):
        return True
    if "/blockstates/" in norm and norm.endswith(".json"):
        return True
    return False


@lru_cache(maxsize=1)
def _jar_index() -> dict[str, tuple[str, str | None]]:
    """asset_path_lower -> (jar_or_file_path, zip_member_or_None)."""
    root = Path(str(PACK_ROOT)) if str(PACK_ROOT) else None
    index: dict[str, tuple[str, str | None]] = {}
    if not root or not root.exists():
        return index

    jar_paths: list[Path] = []
    mods = root / "mods"
    if mods.exists():
        jar_paths.extend(mods.glob("*.jar"))
    jar_paths.extend(_discover_extra_jars(root))

    seen: set[str] = set()
    for jar in jar_paths:
        key = str(jar.resolve())
        if key in seen:
            continue
        seen.add(key)
        try:
            with zipfile.ZipFile(jar, "r") as zf:
                for name in zf.namelist():
                    norm = name.replace("\\", "/")
                    if _indexable_asset(norm.lower()):
                        index.setdefault(norm.lower(), (key, name))
        except Exception:
            continue

    kube = root / "kubejs" / "assets"
    if kube.exists():
        for fp in kube.rglob("*"):
            if not fp.is_file() or fp.suffix.lower() not in (".png", ".json"):
                continue
            try:
                rel = fp.relative_to(root / "kubejs")
            except Exception:
                continue
            tex = str(rel).replace("\\", "/").lower()
            if not tex.startswith("assets/"):
                tex = "assets/" + tex
            if _indexable_asset(tex):
                index.setdefault(tex, (str(fp), None))
    return index


def _lock_for(path: str) -> threading.Lock:
    with _jar_locks_guard:
        lock = _jar_locks.get(path)
        if lock is None:
            lock = threading.Lock()
            _jar_locks[path] = lock
        return lock


def _read_hit(hit: tuple[str, str | None]) -> tuple[bytes, str] | None:
    path, member = hit
    p = Path(path)
    if member is None:
        if not p.is_file():
            return None
        mime = "image/png" if p.suffix.lower() == ".png" else "application/json"
        return p.read_bytes(), mime
    lock = _lock_for(path)
    with lock:
        try:
            with zipfile.ZipFile(path, "r") as zf:
                raw = zf.read(member)
            mime = "image/png" if str(member).lower().endswith(".png") else "application/json"
            return raw, mime
        except Exception:
            return None


def _asset_bytes(rel_lower: str) -> bytes | None:
    hit = _jar_index().get(rel_lower.lower())
    if not hit:
        return None
    data = _read_hit(hit)
    return data[0] if data else None


def _parse_json_bytes(raw: bytes) -> dict | None:
    text = raw.decode("utf-8", errors="replace")
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        try:
            obj = json.loads(_JSON_COMMENT.sub("", text))
        except json.JSONDecodeError:
            return None
    return obj if isinstance(obj, dict) else None


def _parse_rl(rl: str, default_ns: str) -> tuple[str, str] | None:
    s = (rl or "").strip().replace("\\", "/")
    if not s or s.startswith("#") or s.startswith("builtin/"):
        return None
    if ":" in s:
        ns, path = s.split(":", 1)
    else:
        ns, path = default_ns, s
    path = path.strip().lstrip("/")
    if not ns or not path:
        return None
    return ns, path


def _has_asset(rel_lower: str) -> bool:
    return rel_lower.lower() in _jar_index()


def _parent_norm(parent: str, default_ns: str) -> str:
    parsed = _parse_rl(parent, default_ns)
    if not parsed:
        return (parent or "").replace("\\", "/").lower()
    ns, path = parsed
    return f"{ns}:{path}".lower()


def _is_flat_parent(norm: str) -> bool:
    n = "/" + norm.replace(":", "/")
    return any(m in n or m in norm for m in _FLAT_PARENT_MARKERS)


def _is_cube_parent(norm: str) -> bool:
    n = "/" + norm.replace(":", "/")
    return any(m in n for m in _CUBE_PARENT_MARKERS)


def _is_unit_cube_elements(elements: list | None) -> bool:
    if not elements:
        return False
    for el in elements:
        if not isinstance(el, dict):
            continue
        frm = el.get("from") or [0, 0, 0]
        to = el.get("to") or [16, 16, 16]
        try:
            if (
                float(frm[0]) <= 0.05
                and float(frm[1]) <= 0.05
                and float(frm[2]) <= 0.05
                and float(to[0]) >= 15.95
                and float(to[1]) >= 15.95
                and float(to[2]) >= 15.95
            ):
                return True
        except (TypeError, ValueError, IndexError):
            continue
    return False


def _load_model(rl: str, default_ns: str) -> dict | None:
    parsed = _parse_rl(rl, default_ns)
    if not parsed:
        return None
    ns, path = parsed
    raw = _asset_bytes(f"assets/{ns}/models/{path}.json")
    if not raw:
        return None
    return _parse_json_bytes(raw)


def _load_blockstate(ns: str, path: str) -> dict | None:
    raw = _asset_bytes(f"assets/{ns}/blockstates/{path}.json")
    if not raw:
        return None
    return _parse_json_bytes(raw)


def _first_blockstate_model(bs: dict) -> str | None:
    variants = bs.get("variants")
    if isinstance(variants, dict):
        for v in variants.values():
            if isinstance(v, list) and v:
                v = v[0]
            if isinstance(v, dict) and isinstance(v.get("model"), str):
                return v["model"]
    multipart = bs.get("multipart")
    if isinstance(multipart, list):
        for part in multipart:
            if not isinstance(part, dict):
                continue
            apply = part.get("apply")
            if isinstance(apply, list) and apply:
                apply = apply[0]
            if isinstance(apply, dict) and isinstance(apply.get("model"), str):
                return apply["model"]
    return None


def _walk_model(start_rl: str, default_ns: str) -> tuple[dict[str, str], list[str], list | None]:
    textures: dict[str, str] = {}
    parents: list[str] = []
    elements = None
    current: str | None = start_rl
    ns = default_ns
    seen: set[str] = set()
    for _ in range(14):
        if not current:
            break
        norm = _parent_norm(current, ns)
        if norm in seen:
            break
        seen.add(norm)
        parents.append(norm)
        model = _load_model(current, ns)
        if not model:
            break
        tex = model.get("textures")
        if isinstance(tex, dict):
            merged = {str(k): str(v) for k, v in tex.items() if isinstance(v, str)}
            textures = {**merged, **textures}
        if elements is None and isinstance(model.get("elements"), list):
            elements = model["elements"]
        parent = model.get("parent")
        if not isinstance(parent, str) or not parent:
            break
        parsed = _parse_rl(parent, ns)
        if parsed:
            ns = parsed[0]
        current = parent
    return textures, parents, elements


def _deref_tex(textures: dict[str, str], key: str) -> str | None:
    cur: str | None = key
    for _ in range(12):
        if not cur:
            return None
        if not cur.startswith("#"):
            return cur
        cur = textures.get(cur[1:])
    return None


def _pick_tex(textures: dict[str, str], *keys: str) -> str | None:
    for k in keys:
        raw = textures.get(k)
        if raw:
            val = _deref_tex(textures, raw)
            if val and not val.startswith("#"):
                return val
        val = _deref_tex(textures, "#" + k)
        if val:
            return val
    return None


def _texture_png_path(tex_rl: str, default_ns: str) -> str | None:
    parsed = _parse_rl(tex_rl, default_ns)
    if not parsed:
        return None
    ns, path = parsed
    if path.startswith("textures/"):
        path = path[len("textures/") :]
    return f"assets/{ns}/textures/{path}.png".lower()


def _pil():
    try:
        from PIL import Image
    except ImportError:
        return None
    return Image


def _open_png(rel_lower: str):
    Image = _pil()
    if Image is None:
        return None
    raw = _asset_bytes(rel_lower)
    if not raw:
        return None
    try:
        im = Image.open(BytesIO(raw)).convert("RGBA")
    except Exception:
        return None
    w, h = im.size
    if w <= 0 or h <= 0:
        return None
    side = min(w, h)
    if w != side or h != side:
        im = im.crop((0, 0, side, side))
    return im


def _nearest():
    Image = _pil()
    return Image.Resampling.NEAREST if hasattr(Image, "Resampling") else Image.NEAREST


def _prep_face(im, n: int):
    if im.size != (n, n):
        im = im.resize((n, n), _nearest())
    return im


def _shade(im, factor: float):
    r, g, b, a = im.split()
    r = r.point(lambda p: int(p * factor))
    g = g.point(lambda p: int(p * factor))
    b = b.point(lambda p: int(p * factor))
    return _pil().merge("RGBA", (r, g, b, a))


def _tint(im, rgb: tuple[int, int, int]):
    r, g, b, a = im.split()
    tr, tg, tb = rgb
    r = r.point(lambda p: p * tr // 255)
    g = g.point(lambda p: p * tg // 255)
    b = b.point(lambda p: p * tb // 255)
    return _pil().merge("RGBA", (r, g, b, a))


def _tint_for(tex_rl: str, parents: list[str]) -> tuple[int, int, int] | None:
    low = (tex_rl or "").lower()
    joined = " ".join(parents).lower()
    if "grass_block_top" in low or "grass_block_side_overlay" in low:
        return GRASS_TINT
    if "leaves" in low or any(p.replace(":", "/").endswith("/block/leaves") or "/block/leaves" in p.replace(":", "/") for p in parents):
        return FOLIAGE_TINT
    if "grass_block" in joined and "top" in low:
        return GRASS_TINT
    return None


def _compose_isometric(top, left, right) -> bytes:
    Image = _pil()
    n = ISO_SIZE
    top = _prep_face(top, n)
    left = _shade(_prep_face(left, n), ISO_SHADE_LEFT)
    right = _shade(_prep_face(right, n), ISO_SHADE_RIGHT)

    w = n * 2
    h = n * 2
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dst = out.load()
    lp, rp, tp = left.load(), right.load(), top.load()

    def put(x: int, y: int, col) -> None:
        if col[3] == 0:
            return
        if 0 <= x < w and 0 <= y < h:
            dst[x, y] = col

    for y in range(n):
        for x in range(n):
            col = lp[x, y]
            dy = n // 2 + y + x // 2
            put(x, dy, col)
            put(x, dy + 1, col)

    for y in range(n):
        for x in range(n):
            col = rp[x, y]
            dx = n + x
            dy = n // 2 + y + (n - 1 - x) // 2
            put(dx, dy, col)
            put(dx, dy + 1, col)

    for y in range(n):
        for x in range(n):
            col = tp[x, y]
            dx = n - 1 + x - y
            dy = (x + y) // 2
            put(dx, dy, col)
            put(dx + 1, dy, col)

    buf = BytesIO()
    out.resize((w * 2, h * 2), _nearest()).save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _iso_cache_path(item_id: str) -> Path:
    safe = item_id.replace(":", "_").replace("/", "_").replace("\\", "_")
    return ISO_CACHE_DIR / f"{safe}.png"


def _load_iso_cache(item_id: str) -> tuple[bytes, str] | None:
    p = _iso_cache_path(item_id)
    if p.is_file() and p.stat().st_size > 32:
        return p.read_bytes(), "image/png"
    return None


def _store_iso_cache(item_id: str, data: bytes) -> None:
    try:
        ISO_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        _iso_cache_path(item_id).write_bytes(data)
    except OSError:
        pass


def _face_image(tex_rl: str, default_ns: str, parents: list[str]):
    rel = _texture_png_path(tex_rl, default_ns)
    if not rel:
        return None
    im = _open_png(rel)
    if im is None:
        return None
    tint = _tint_for(tex_rl, parents)
    if tint:
        im = _tint(im, tint)
    return im


def _cube_faces(textures: dict[str, str], default_ns: str, parents: list[str]):
    top_rl = _pick_tex(textures, "up", "top", "end", "all", "particle")
    left_rl = _pick_tex(textures, "south", "west", "side", "north", "all", "particle")
    right_rl = _pick_tex(textures, "front", "east", "north", "side", "all", "particle")
    if not top_rl:
        return None
    left_rl = left_rl or top_rl
    right_rl = right_rl or left_rl
    top = _face_image(top_rl, default_ns, parents)
    left = _face_image(left_rl, default_ns, parents)
    right = _face_image(right_rl, default_ns, parents)
    if top is None:
        return None
    left = left if left is not None else top
    right = right if right is not None else left
    overlay_rl = _pick_tex(textures, "overlay")
    if overlay_rl:
        ov = _face_image(overlay_rl, default_ns, parents)
        if ov is not None:
            left = left.copy()
            left.alpha_composite(_prep_face(ov, left.size[0]))
    return top, left, right


def _looks_cube_like(parents: list[str], elements: list | None, textures: dict[str, str]) -> bool:
    if any(_is_cube_parent(p) for p in parents):
        return True
    if _is_unit_cube_elements(elements):
        return True
    keys = set(textures)
    if "all" in keys:
        return True
    if ("up" in keys or "top" in keys or "end" in keys) and (
        "side" in keys or "north" in keys or "south" in keys or "east" in keys or "west" in keys or "front" in keys
    ):
        return True
    return False


def _try_isometric(item_id: str) -> tuple[bytes, str] | None:
    if ":" not in item_id or _pil() is None:
        return None
    cached = _load_iso_cache(item_id)
    if cached:
        return cached

    ns, path = item_id.split(":", 1)
    path = path.replace(".", "/")
    base = path.split("/")[-1]

    item_rel = f"assets/{ns}/models/item/{path}.json"
    item_rel_base = f"assets/{ns}/models/item/{base}.json"
    block_rel = f"assets/{ns}/models/block/{path}.json"
    block_rel_base = f"assets/{ns}/models/block/{base}.json"
    bs_rel = f"assets/{ns}/blockstates/{path}.json"
    bs_rel_base = f"assets/{ns}/blockstates/{base}.json"

    has_item = _has_asset(item_rel) or _has_asset(item_rel_base)
    has_block = _has_asset(block_rel) or _has_asset(block_rel_base)
    has_bs = _has_asset(bs_rel) or _has_asset(bs_rel_base)

    textures: dict[str, str] = {}
    parents: list[str] = []
    elements = None

    if has_item:
        start = f"{ns}:item/{path}" if _has_asset(item_rel) else f"{ns}:item/{base}"
        textures, parents, elements = _walk_model(start, ns)
        if any(_is_flat_parent(p) for p in parents):
            points_block = any(":block/" in p for p in parents)
            if not (has_bs or has_block or points_block):
                return None
            textures, parents, elements = {}, [], None

    if not textures and (has_block or has_bs):
        model_rl = None
        if has_bs:
            bs = _load_blockstate(ns, path) or _load_blockstate(ns, base)
            if bs:
                model_rl = _first_blockstate_model(bs)
        if not model_rl and has_block:
            model_rl = f"{ns}:block/{path}" if _has_asset(block_rel) else f"{ns}:block/{base}"
        if model_rl:
            textures, parents, elements = _walk_model(model_rl, ns)

    if not textures and not parents:
        block_tex = f"assets/{ns}/textures/block/{path}.png"
        if not _has_asset(block_tex):
            block_tex = f"assets/{ns}/textures/block/{base}.png"
        item_tex = f"assets/{ns}/textures/item/{path}.png"
        if not _has_asset(item_tex):
            item_tex = f"assets/{ns}/textures/item/{base}.png"
        if _has_asset(block_tex) and (has_bs or has_block or not _has_asset(item_tex)):
            textures = {"all": f"{ns}:block/{base}"}
            parents = [f"{ns}:block/cube_all"]
        else:
            return None

    if not _looks_cube_like(parents, elements, textures):
        return None

    faces = _cube_faces(textures, ns, parents)
    if not faces:
        return None
    try:
        png = _compose_isometric(*faces)
    except Exception:
        return None
    if not png:
        return None
    _store_iso_cache(item_id, png)
    return png, "image/png"


_VARIANT_SUFFIXES = (
    "_attic_roof",
    "_upper_lower_roof",
    "_upper_steep_roof",
    "_lower_roof",
    "_steep_roof",
    "_top_roof",
    "_roof",
    "_strewn_rocky_path",
    "_basket_weave_path",
    "_windmill_weave_path",
    "_crystal_floor_path",
    "_flagstone_path",
    "_running_bond_path",
    "_honeycomb_path",
    "_clover_path",
    "_diamond_path",
    "_dumble_path",
    "_square_path",
    "_path",
    "_four_pane_window",
    "_four_window",
    "_pane_window",
    "_window",
    "_weather_vane",
    "_fence_gate",
    "_wall_gate",
    "_bridge",
)


def _fallback_item_ids(item_id: str) -> list[str]:
    """Parent / material ids for Macaw-style variants (attic roof → planks, etc.)."""
    if ":" not in item_id:
        return []
    ns, path = item_id.split(":", 1)
    base = path.replace("\\", "/").split("/")[-1]
    out: list[str] = []
    seen: set[str] = set()

    def add(iid: str) -> None:
        if not iid or iid == item_id or iid in seen:
            return
        seen.add(iid)
        out.append(iid)

    for suf in _VARIANT_SUFFIXES:
        if base.endswith(suf):
            stem = base[: -len(suf)].rstrip("_")
            if stem:
                add(f"minecraft:{stem}")
                add(f"{ns}:{stem}")
                # bricks_attic_roof → bricks; acacia_planks_… already covered
                if stem.endswith("_planks"):
                    add(f"minecraft:{stem}")
                if stem == "bricks":
                    add("minecraft:bricks")
                if stem.endswith("_plank"):
                    add(f"minecraft:{stem}s")
            break
    return out


def _model_start_rls(item_id: str) -> list[str]:
    if ":" not in item_id:
        return []
    ns, path = item_id.split(":", 1)
    path = path.replace(".", "/")
    base = path.split("/")[-1]
    starts: list[str] = []
    item_rel = f"assets/{ns}/models/item/{path}.json"
    item_rel_base = f"assets/{ns}/models/item/{base}.json"
    if _has_asset(item_rel):
        starts.append(f"{ns}:item/{path}")
    elif _has_asset(item_rel_base):
        starts.append(f"{ns}:item/{base}")
    bs_rel = f"assets/{ns}/blockstates/{path}.json"
    bs_rel_base = f"assets/{ns}/blockstates/{base}.json"
    if _has_asset(bs_rel) or _has_asset(bs_rel_base):
        bs = _load_blockstate(ns, path) or _load_blockstate(ns, base)
        if bs:
            model_rl = _first_blockstate_model(bs)
            if model_rl:
                starts.append(model_rl)
    block_rel = f"assets/{ns}/models/block/{path}.json"
    block_rel_base = f"assets/{ns}/models/block/{base}.json"
    if _has_asset(block_rel):
        starts.append(f"{ns}:block/{path}")
    elif _has_asset(block_rel_base):
        starts.append(f"{ns}:block/{base}")
    return starts


def _try_flat_from_model(item_id: str) -> tuple[bytes, str] | None:
    """Use item/block model textures (layer0 / particle / numbered) as 2D icon."""
    if ":" not in item_id:
        return None
    ns, _path = item_id.split(":", 1)
    textures: dict[str, str] = {}
    for start in _model_start_rls(item_id):
        tex, _parents, _elements = _walk_model(start, ns)
        if not tex:
            continue
        textures = {**tex, **textures}
        for key in ("layer0", "particle", "all", "side", "wool", "0", "1", "2", "texture"):
            rl = _pick_tex(textures, key)
            if not rl:
                continue
            rel = _texture_png_path(rl, ns)
            if not rel:
                continue
            raw = _asset_bytes(rel)
            if raw:
                return raw, "image/png"
    if not textures:
        return None
    for raw_rl in textures.values():
        if not isinstance(raw_rl, str) or raw_rl.startswith("#"):
            continue
        val = _deref_tex(textures, raw_rl) or raw_rl
        if not val or val.startswith("#"):
            continue
        rel = _texture_png_path(val, ns)
        if not rel:
            continue
        raw = _asset_bytes(rel)
        if raw:
            return raw, "image/png"
    return None


def _resolve_direct(item_id: str, *, allow_iso: bool = True) -> tuple[bytes, str] | None:
    idx = _jar_index()
    if not idx:
        return None
    if allow_iso:
        iso = _try_isometric(item_id)
        if iso:
            return iso
    for cand in _candidates(item_id):
        hit = idx.get(cand.lower())
        if not hit:
            continue
        data = _read_hit(hit)
        if data:
            return data
    flat = _try_flat_from_model(item_id)
    if flat:
        return flat
    return None


def _resolve_uncached(item_id: str, *, allow_iso: bool = True) -> tuple[bytes, str] | None:
    direct = _resolve_direct(item_id, allow_iso=allow_iso)
    if direct:
        return direct
    for fid in _fallback_item_ids(item_id):
        hit = _resolve_direct(fid, allow_iso=allow_iso)
        if hit:
            return hit
    return None


def resolve_icon(item_id: str, *, allow_iso: bool = True) -> tuple[bytes, str] | None:
    key = (item_id or "").strip()
    if not key:
        return None
    cache_key = key if allow_iso else f"{key}#flat"
    with _bytes_lock:
        if cache_key in _bytes_cache:
            _bytes_cache.move_to_end(cache_key)
            return _bytes_cache[cache_key]
    data = _resolve_uncached(key, allow_iso=allow_iso)
    with _bytes_lock:
        if cache_key in _bytes_cache:
            _bytes_cache.move_to_end(cache_key)
            return _bytes_cache[cache_key]
        _bytes_cache[cache_key] = data
        _bytes_cache.move_to_end(cache_key)
        while len(_bytes_cache) > _BYTES_CACHE_MAX:
            _bytes_cache.popitem(last=False)
    return data


def icon_url(item_id: str) -> str:
    from urllib.parse import quote

    return f"/api/icon?id={quote(item_id, safe=':')}"


def warmup_icon_index() -> None:
    threading.Thread(target=_jar_index, name="packlore-icon-index", daemon=True).start()


def clear_icon_cache() -> None:
    _jar_index.cache_clear()
    with _bytes_lock:
        _bytes_cache.clear()
