"""Which background-free photos are good enough to show in the app.

A cutout is only worth showing when it looks like the product. Two kinds do not:

  1. Garments lifted off a model (mode "garment-from-model"). The clothes parser
     finds roughly the right pixels, but whatever the model's hands, hair or bag
     covered is missing, so trousers arrive with holes and a strip of someone's
     arm. On 2026-12-30 that was 3,699 of the 7,976 cutouts in the catalog.
  2. Photos that were close-ups to begin with (the shape runs off the edge of the
     frame) or that the matting model mostly faded out.

Anything rejected here still has its ordinary product photo, which the app shows
whole. showable() is plain Python because the catalog build has no image
libraries installed; the measuring functions need numpy and Pillow.
"""
MODEL_EXTRACTED = "garment-from-model"

# Checked by eye on 128 cutouts: every close-up and faded one is over a limit and
# every clean product shot is under both.
MAX_FAINT = 0.15             # share of visible pixels that are see-through
MAX_FAINT_ACCESSORY = 0.30   # glass, chains and pearls are partly see-through
MAX_EDGE = 0.12              # share of one side the shape is cut off along


def looks_clean(rgba, accessory=False):
    """Is this cutout a whole, solid object?"""
    import numpy as np
    a = np.asarray(rgba.convert("RGBA").getchannel("A"))
    visible = a > 20
    total = int(visible.sum())
    if total == 0:
        return False
    faint = float((visible & (a < 160)).sum()) / total
    edge = max(float((side > 128).mean()) for side in (a[0], a[-1], a[:, 0], a[:, -1]))
    return faint <= (MAX_FAINT_ACCESSORY if accessory else MAX_FAINT) and edge <= MAX_EDGE


def file_is_clean(path, accessory=False):
    from PIL import Image
    with Image.open(path) as im:
        return looks_clean(im, accessory)


def showable(info):
    """Should the app get this manifest entry as a cutout?

    Entries not measured yet carry no "clean" flag and are judged on mode alone."""
    return (
        info.get("status") == "ready"
        and info.get("mode") != MODEL_EXTRACTED
        and info.get("clean") is not False
    )
