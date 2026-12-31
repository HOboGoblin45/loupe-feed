#!/usr/bin/env python3
"""Write loupe-feed/fast/ — the small, quick-to-read copies of the feed.

The app used to download catalog.json (11.7 MB) and embeddings.json (10.9 MB)
and decode both in one go, which froze the phone while it did. These files carry
the same catalog and the same look-alikes in a form the app can read in slices:

  fast/head.json     a few hundred pieces, for the first seconds of a first open
  fast/catalog.json  every piece, without the fields the app never reads
  fast/looks.json    the photo vectors, 128 numbers a piece instead of 768
  fast/stamp.json    sha1 and size of each, so an open can skip the download

catalog.json and embeddings.json stay exactly as they are: installed apps and the
price archive read them. This only ever reads those two files.

FORMAT. Every file is ordinary JSON, laid out one item to a line:
    [
    {header},
    [row, row, ...],
    ...
    ]
so the app can parse a line at a time and let the screen draw in between.
src/services/fastFeed.ts in loupe-app is the reader; keep the two in step and
raise FORMAT when a change would confuse an older reader.
"""
import base64
import hashlib
import json
import os
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "fast"
FORMAT = 1

ROWS_PER_LINE = 50
HEAD_SIZE = 240
HEAD_ACCESSORY_SHARE = 0.15

# ── Look-alikes ───────────────────────────────────────────────────────────────
DIM = 128
LEVELS = 45                 # each number is a whole step from -45 to 45
QUANTILE = 0.9995           # the step size; the few numbers past it are clipped
BASIS_MAX_LOSS = 0.01       # keep yesterday's basis until it explains this much less
VECTORS_PER_LINE = 100


def write_lines(path: Path, header: dict, lines: list) -> None:
    parts = [json.dumps(header, separators=(",", ":"))]
    parts += [json.dumps(x, separators=(",", ":")) for x in lines]
    # ensure_ascii (the default) is what makes characters == bytes, which the
    # app relies on to notice a stale copy from the CDN.
    path.write_text("[\n" + ",\n".join(parts) + "\n]\n", encoding="ascii")


# ── Catalog ───────────────────────────────────────────────────────────────────

def _prefix(strings: list) -> str:
    """The longest shared start, cut at a slash, of most of these addresses."""
    dirs = Counter(s[: s.rfind("/") + 1] for s in strings if "/" in s)
    return dirs.most_common(1)[0][0] if dirs else ""


class _Table:
    """Repeated values stored once; rows hold the position."""

    def __init__(self):
        self.values = []
        self._at = {}

    def add(self, value) -> int:
        key = json.dumps(value)
        if key not in self._at:
            self._at[key] = len(self.values)
            self.values.append(value)
        return self._at[key]


def pack_catalog(catalog: dict, products: list) -> tuple:
    """(header, rows). Everything but `products` in the catalog is passed through."""
    by_brand = {}
    for p in products:
        by_brand.setdefault(p["brand"], []).append(p)

    tails = Counter(p["affiliateUrl"].partition("?")[2] for p in products)
    tail = "?" + tails.most_common(1)[0][0] if tails else ""
    if tail == "?":
        tail = ""

    brands, brand_at = [], {}
    for name, rows in by_brand.items():
        pictures = [u for p in rows for u in (p.get("images") or [p["imageUrl"]])]
        links = [p["affiliateUrl"] for p in rows]
        brand_at[name] = len(brands)
        brands.append([name, _prefix(pictures), _prefix(links)])

    categories, colors, sizes = _Table(), _Table(), _Table()

    def short(url: str, prefix: str) -> str:
        # "~" marks an address whose start was cut off. No address starts with it.
        return "~" + url[len(prefix):] if prefix and url.startswith(prefix) else url

    rows = []
    for p in products:
        b = brand_at[p["brand"]]
        picture_start, link_start = brands[b][1], brands[b][2]
        images = p.get("images") or [p["imageUrl"]]
        link = short(p["affiliateUrl"], link_start)
        if tail and link.endswith(tail):
            link = link[: -len(tail)] + "~"
        extra = {}
        if images[0] != p["imageUrl"]:
            extra["im"] = p["imageUrl"]
        if p.get("cutoutStatus"):
            extra["cs"] = p["cutoutStatus"]
        if p.get("cutoutUrl"):
            extra["cu"] = p["cutoutUrl"]
        if p.get("cutoutAspect"):
            extra["ca"] = p["cutoutAspect"]
        if p.get("available") is False:
            extra["av"] = 0
        if p.get("retailer"):
            extra["re"] = p["retailer"]
        if p.get("accessorySubtype"):
            extra["as"] = p["accessorySubtype"]
        row = [
            p["id"], b, p["name"], p["price"],
            categories.add(p["category"]), colors.add(p.get("colorTags") or []),
            sizes.add(p.get("sizes") or []), link,
            [short(u, picture_start) for u in images],
            p.get("addedAt") or "",
        ]
        if extra:
            row.append(extra)
        rows.append(row)

    header = {k: v for k, v in catalog.items() if k not in ("products", "provenance")}
    header.update({
        "format": FORMAT, "count": len(rows), "linkTail": tail, "brands": brands,
        "categories": categories.values, "colors": colors.values, "sizes": sizes.values,
    })
    return header, rows


def unpack_catalog(header: dict, rows: list) -> list:
    """The reader's half, kept here so the round trip can be tested in one place."""
    out = []
    for r in rows:
        name, picture_start, link_start = header["brands"][r[1]]
        full = lambda s, start: start + s[1:] if s.startswith("~") else s
        link = r[7]
        if link.endswith("~") and header["linkTail"]:
            link = link[:-1] + header["linkTail"]
        images = [full(u, picture_start) for u in r[8]]
        extra = r[10] if len(r) > 10 else {}
        p = {
            "id": r[0], "brand": name, "name": r[2], "price": r[3],
            "category": header["categories"][r[4]], "colorTags": header["colors"][r[5]],
            "sizes": header["sizes"][r[6]], "affiliateUrl": full(link, link_start),
            "images": images, "imageUrl": extra.get("im", images[0]), "addedAt": r[9],
        }
        for short_key, key in (("cs", "cutoutStatus"), ("cu", "cutoutUrl"), ("ca", "cutoutAspect"),
                               ("re", "retailer"), ("as", "accessorySubtype")):
            if short_key in extra:
                p[key] = extra[short_key]
        if extra.get("av") == 0:
            p["available"] = False
        out.append(p)
    return out


def pick_head(products: list) -> list:
    """The first pieces a new phone sees: newest in-stock from every brand in turn."""
    shelves = {}
    for p in products:
        if p.get("available") is not False:
            shelves.setdefault(p["brand"], []).append(p)
    for rows in shelves.values():
        rows.sort(key=lambda p: (p["category"] == "accessories", _reverse(p.get("addedAt") or "")))
    room = int(HEAD_SIZE * HEAD_ACCESSORY_SHARE)
    out = []
    # The brand order changes with the catalog's own ids, not with a clock or a
    # random number, so the same catalog always gives the same file.
    order = sorted(shelves, key=lambda b: hashlib.sha1(shelves[b][0]["id"].encode()).hexdigest())
    while order and len(out) < HEAD_SIZE:
        left = []
        for b in order:
            if len(out) >= HEAD_SIZE:
                break
            p = shelves[b].pop(0)
            if p["category"] == "accessories":
                if room <= 0:
                    continue
                room -= 1
            out.append(p)
            if shelves[b]:
                left.append(b)
        order = left
    return out


def _reverse(date: str) -> str:
    return "".join(chr(255 - ord(c)) if ord(c) < 128 else c for c in date)


def in_lines(rows: list, size: int) -> list:
    return [rows[i:i + size] for i in range(0, len(rows), size)]


# ── Look-alikes ───────────────────────────────────────────────────────────────

def encode(steps) -> str:
    """One character a number: 80 + the step, so 35 to 125. 92 is a backslash,
    which JSON would write as two characters, so 126 stands in for it."""
    codes = (steps.astype("int16") + 80).ravel()
    codes[codes == 92] = 126
    return bytes(codes.astype("uint8")).decode("ascii")


def decode(text: str):
    import numpy as np
    codes = np.frombuffer(text.encode("ascii"), dtype="uint8").astype("int16")
    codes[codes == 126] = 92
    return codes - 80


def read_basis(path: Path, full_dim: int, model):
    """Yesterday's basis, or None when it does not fit today's vectors."""
    import numpy as np
    try:
        header = json.loads(path.read_text(encoding="ascii"))[0]
        if (header.get("format"), header.get("dim"), header.get("fullDim"), header.get("model")) != (
                FORMAT, DIM, full_dim, model):
            return None
        raw = np.frombuffer(base64.b64decode(header["basis"]), dtype="<i2")
        return raw.reshape(DIM, full_dim).astype("float32") * header["basisScale"]
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return None


def make_basis(units):
    """The 128 directions that keep the most of these vectors, then turned so
    every one carries about the same amount and one step size suits them all."""
    import numpy as np
    _, vectors = np.linalg.eigh(units.T @ units)
    best = vectors[:, ::-1][:, :DIM]
    turn, _ = np.linalg.qr(np.random.default_rng(1).normal(size=(DIM, DIM)))
    return (best @ turn).T.astype("float32")


def pack_looks(payload: dict, previous: Path) -> tuple:
    import numpy as np
    ids, full = payload["ids"], payload["dim"]
    units = np.frombuffer(base64.b64decode(payload["vectors"]), dtype="int8")
    units = units.reshape(len(ids), full).astype("float32")
    norms = np.linalg.norm(units, axis=1, keepdims=True)
    units = units / np.where(norms > 0, norms, 1)

    kept = lambda b: float((((units @ b.T) ** 2).sum(axis=1)).mean())
    fresh = make_basis(units)
    basis = read_basis(previous, full, payload.get("model"))
    if basis is None or kept(basis) < kept(fresh) - BASIS_MAX_LOSS:
        basis = fresh
    basis_scale = float(np.abs(basis).max()) / 32767
    basis = np.round(basis / basis_scale).astype("<i2")
    small = units @ (basis.astype("float32") * basis_scale).T

    step = float(np.quantile(np.abs(small), QUANTILE)) / LEVELS
    steps = np.clip(np.round(small / step), -LEVELS, LEVELS).astype("int8")
    header = {
        "format": FORMAT, "model": payload.get("model"), "generatedAt": payload.get("generatedAt"),
        "count": len(ids), "dim": DIM, "fullDim": full, "step": step,
        "basisScale": basis_scale, "basis": base64.b64encode(basis.tobytes()).decode("ascii"),
        "ids": ids,
    }
    lines = [encode(steps[i:i + VECTORS_PER_LINE]) for i in range(0, len(ids), VECTORS_PER_LINE)]
    return header, lines


# ── Everything ────────────────────────────────────────────────────────────────

def build(here: Path = HERE, out: Path = OUT) -> dict:
    out.mkdir(exist_ok=True)
    catalog = json.loads((here / "catalog.json").read_text(encoding="utf-8"))
    products = catalog["products"]
    if not products:
        raise SystemExit("catalog.json has no products; leaving the fast files alone")

    header, rows = pack_catalog(catalog, products)
    write_lines(out / "catalog.json", header, in_lines(rows, ROWS_PER_LINE))
    header, rows = pack_catalog(catalog, pick_head(products))
    write_lines(out / "head.json", header, in_lines(rows, ROWS_PER_LINE))

    embeddings = here / "embeddings.json"
    if embeddings.exists():
        payload = json.loads(embeddings.read_text(encoding="utf-8"))
        header, lines = pack_looks(payload, out / "looks.json")
        write_lines(out / "looks.json", header, lines)

    stamp = {"format": FORMAT}
    for name in ("head.json", "catalog.json", "looks.json"):
        path = out / name
        if path.exists():
            body = path.read_bytes()
            stamp[name] = {"sha1": hashlib.sha1(body).hexdigest(), "bytes": len(body)}
    tmp = out / "stamp.json.tmp"
    tmp.write_text(json.dumps(stamp, separators=(",", ":")) + "\n", encoding="ascii")
    os.replace(tmp, out / "stamp.json")
    return stamp


if __name__ == "__main__":
    for name, info in build().items():
        print(name, info)
