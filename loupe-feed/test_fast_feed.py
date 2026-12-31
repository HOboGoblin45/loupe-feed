#!/usr/bin/env python3
"""The fast files must say exactly what the full ones say, to the app."""
import base64
import json
import tempfile
from pathlib import Path

import numpy as np

import build_fast_feed as fast

HERE = Path(__file__).resolve().parent
# What loupe-app's toProduct() reads. lastSeenAt, publishedAt, priceRaw, currency,
# stale and provenance are archive fields the app has never used.
APP_FIELDS = ("id", "brand", "name", "price", "category", "colorTags", "imageUrl", "affiliateUrl",
              "cutoutUrl", "cutoutAspect", "cutoutStatus", "addedAt", "retailer", "accessorySubtype")


def as_app_sees_it(p):
    out = {k: p[k] for k in APP_FIELDS if p.get(k)}
    out["colorTags"] = p.get("colorTags") or []
    out["sizes"] = p.get("sizes") or []
    out["images"] = p.get("images") or [p["imageUrl"]]
    out["soldOut"] = p.get("available") is False
    return out


def read(path):
    text = path.read_bytes().decode("ascii")  # plain ASCII, or this throws
    lines = text.split("\n")
    assert lines[0] == "[" and lines[-2:] == ["]", ""], "one item to a line"
    items = [json.loads(line.rstrip(",")) for line in lines[1:-2]]
    assert items == json.loads(text), "the file is ordinary JSON too"
    return items[0], items[1:]


def main():
    catalog = json.loads((HERE / "catalog.json").read_text(encoding="utf-8"))
    payload = json.loads((HERE / "embeddings.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "fast"
        stamp = fast.build(HERE, out)

        header, lines = read(out / "catalog.json")
        rows = [r for line in lines for r in line]
        want = [as_app_sees_it(p) for p in catalog["products"]]
        got = [as_app_sees_it(p) for p in fast.unpack_catalog(header, rows)]
        assert len(got) == len(want) == header["count"]
        for a, b in zip(want, got):
            assert a == b, f"{a['id']} changed:\n{a}\n{b}"
        for key, value in catalog.items():
            if key not in ("products", "provenance", "count"):
                assert header[key] == value, f"{key} must travel with the products"
        print(f"PASS all {len(got)} pieces survive the round trip")

        header, lines = read(out / "head.json")
        head = fast.unpack_catalog(header, [r for line in lines for r in line])
        ids = {p["id"] for p in catalog["products"]}
        assert len(head) == min(fast.HEAD_SIZE, len(ids)) and all(p["id"] in ids for p in head)
        assert len({p["id"] for p in head}) == len(head), "no piece twice"
        assert not any(p.get("available") is False for p in head), "nothing sold out first"
        assert len({p["brand"] for p in head[:60]}) == 60, "sixty brands in the first sixty"
        assert (out / "head.json").stat().st_size < 250_000
        print("PASS the first pieces are in stock and from many brands")

        header, lines = read(out / "looks.json")
        assert header["ids"] == payload["ids"]
        small = np.concatenate([fast.decode(x) for x in lines]).reshape(-1, fast.DIM) * header["step"]
        full = np.frombuffer(base64.b64decode(payload["vectors"]), np.int8).reshape(len(small), -1).astype("float32")
        full /= np.linalg.norm(full, axis=1, keepdims=True)
        pick = np.random.default_rng(3).choice(len(small), min(400, len(small)), replace=False)
        true, near = full[pick] @ full.T, small[pick] @ small.T
        near[np.arange(len(pick)), pick] = true[np.arange(len(pick)), pick] = -1
        error = np.abs(true - near)
        assert error.mean() < 0.01, f"scores moved by {error.mean():.4f}"
        # The pieces it picks look as alike as the exact top twelve, within half a point.
        best = np.sort(true, axis=1)[:, -12:].mean()
        chosen = np.take_along_axis(true, np.argsort(-near, axis=1)[:, :12], 1).mean()
        assert best - chosen < 0.005, f"{best:.4f} against {chosen:.4f}"
        print(f"PASS look-alikes: scores within {error.mean():.4f}, picks {chosen:.4f} against {best:.4f}")

        again = fast.build(HERE, out)
        assert again == stamp, "the same inputs give the same files"
        print("PASS building twice changes nothing")

    every = np.arange(-fast.LEVELS, fast.LEVELS + 1, dtype="int8")
    text = fast.encode(every)
    assert json.dumps(text) == f'"{text}"', "no character needs escaping"
    assert (fast.decode(text) == every).all()
    print("PASS every step has its own plain character")


if __name__ == "__main__":
    main()
