#!/usr/bin/env python3
"""
Loupe - what each aesthetic looks like, for Create a Look.

Turns aesthetics.txt and aesthetic_words.txt into vectors in the SAME space as the
product photos in embeddings.json (Marqo-FashionSigLIP reads words and pictures), so
the app can rank every piece by how much it looks like "Office Siren", or like a mix,
or like words someone typed. Growing the list needs no app update.

Every vector has the average of all the aesthetics taken out. What is left is what
makes one different from the others, not what makes it "clothes".
"""
import base64, json, sys
from pathlib import Path

HERE = Path(__file__).parent
NAMES = HERE / "aesthetics.txt"
WORDS = HERE / "aesthetic_words.txt"
OUT = HERE / "aesthetics.json"
MODEL_REF = "hf-hub:Marqo/marqo-fashionSigLIP"


def rows_of(text):
    return [l.strip() for l in text.splitlines() if l.strip() and not l.lstrip().startswith("#")]


def parse_names(text):
    """A name belongs to one aesthetic. An other name goes to the first that lists it."""
    out = []
    for line in rows_of(text):
        parts = [p.strip() for p in line.split("|")]
        if len(parts) != 3 or not parts[2]:
            raise ValueError(f"needs three parts: {line}")
        out.append({
            "name": parts[0].lstrip("* ").strip(),
            "also": [a.strip().lower() for a in parts[1].split(",") if a.strip()],
            "first": parts[0].startswith("*"),
            "looks": parts[2],
        })
    taken = [n["name"].lower() for n in out]
    if len(set(taken)) != len(taken):
        raise ValueError("the same name twice")
    used = set(taken)
    for n in out:
        n["also"] = [a for a in dict.fromkeys(n["also"]) if not (a in used or used.add(a))]
    return out


def parse_words(text):
    out = []
    for line in rows_of(text):
        for w in line.split(":", 1)[1].split():
            w = w.replace("-", " ")
            if w not in out:
                out.append(w)
    return out


def prompts_for_name(a):
    return [f"a {a['name']} aesthetic outfit", f"{a['name']} style clothing", a["looks"],
            f"a photo of {a['looks']}"] + [f"a {x} outfit" for x in a["also"][:2]]


def prompts_for_word(w):
    return [f"a {w} outfit", f"{w} clothing", f"a fashion photo, {w}"]


def main():
    import numpy as np
    import torch
    import open_clip

    names = parse_names(NAMES.read_text(encoding="utf-8"))
    words = parse_words(WORDS.read_text(encoding="utf-8"))
    model, _, _ = open_clip.create_model_and_transforms(MODEL_REF)
    tokenizer = open_clip.get_tokenizer(MODEL_REF)
    model.eval()

    def embed(prompts):
        with torch.no_grad():
            f = model.encode_text(tokenizer(prompts))
            f = f / f.norm(dim=-1, keepdim=True)
        v = f.mean(0).cpu().numpy().astype(np.float32)
        return v / np.linalg.norm(v)

    a = np.vstack([embed(prompts_for_name(n)) for n in names])
    w = np.vstack([embed(prompts_for_word(x)) for x in words])

    def pack(mat, middle):
        m = mat - middle
        m = m / np.linalg.norm(m, axis=1, keepdims=True)
        # Scaled to each row's own largest value: int8 keeps more of it that way.
        q = np.round(m / np.abs(m).max(axis=1, keepdims=True) * 127.0).astype(np.int8)
        return base64.b64encode(q.tobytes()).decode("ascii")

    OUT.write_text(json.dumps({
        "model": MODEL_REF,
        "dim": int(a.shape[1]),
        "names": [{k: n[k] for k in ("name", "also", "first", "looks")} for n in names],
        "nameVectors": pack(a, a.mean(0)),
        "words": words,
        "wordVectors": pack(w, w.mean(0)),
    }, separators=(",", ":")), encoding="utf-8")
    print(f"wrote {OUT.name}: {len(names)} aesthetics, {len(words)} words, {OUT.stat().st_size/1e6:.2f}MB")


if __name__ == "__main__":
    sys.exit(main())
