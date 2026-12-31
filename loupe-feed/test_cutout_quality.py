#!/usr/bin/env python3
"""What the app may show as a cutout. Run: python test_cutout_quality.py

The catalog build runs this without image libraries, so there it checks only the
rule it uses. The cutout job has them and checks the measuring too."""
import sys

from cutout_quality import looks_clean, showable

try:
    import numpy  # noqa: F401
    from PIL import Image, ImageDraw
except ImportError:
    Image = None

failures = []


def check(label, cond):
    if not cond:
        failures.append(label)


def shape(box, alpha=255, size=(200, 300)):
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(im).rectangle(box, fill=(120, 80, 60, alpha))
    return im


if Image:
    check("a whole garment is clean", looks_clean(shape((10, 10, 189, 289))))
    check("a close-up that runs off the frame is not", not looks_clean(shape((0, 40, 199, 299))))
    check("a faded matte is not", not looks_clean(shape((10, 10, 189, 289), alpha=90)))
    check("an empty cutout is not", not looks_clean(Image.new("RGBA", (50, 50), (0, 0, 0, 0))))
    chains = shape((10, 10, 189, 289))
    for y in range(20, 280, 8):
        ImageDraw.Draw(chains).line((10, y, 189, y), fill=(120, 80, 60, 100), width=2)
    check("an accessory with thin see-through lines is clean", looks_clean(chains, accessory=True))
    check("a garment with that much see-through is not", not looks_clean(chains))
    smudged = shape((10, 10, 189, 289))
    ImageDraw.Draw(smudged).rectangle((60, 40, 140, 100), fill=(200, 200, 200, 100))
    check("an accessory with a see-through smudge is not", not looks_clean(smudged, accessory=True))

check("a product shot is shown", showable({"status": "ready", "mode": "clean-hero"}))
check("an older entry with no mode is shown", showable({"status": "ready"}))
check("a garment lifted off a model is never shown",
      not showable({"status": "ready", "mode": "garment-from-model", "clean": True}))
check("a measured bad cut is not shown",
      not showable({"status": "ready", "mode": "clean-gallery", "clean": False}))
check("a fallback is not shown", not showable({"status": "fallback", "mode": "fallback"}))

if failures:
    print("FAILED:\n  " + "\n  ".join(failures))
    sys.exit(1)
print("cutout quality: all checks passed")
