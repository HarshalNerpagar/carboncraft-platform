"""Real-photo lane: the customer's own pixels, matted, treated and composited onto the approved blank.

    render_photo(source_bytes, blank_path, finish_id, treatment) -> (png_bytes, report)

Nothing is redrawn. The back, the chip and every pixel outside the art envelope are copied from the master and
asserted equal on the encoded PNG before any bytes leave this module.

Treatments: "laser" (variable-width line screen, the blank's own ink colour) and "colour" (natural UV print).
"""
import hashlib
import io
import os
import socket
import time

from . import DEFAULT_MODELS, StudioError

import cv2
import numpy as np
from PIL import Image, ImageOps

from .geometry import BEVEL, FINISHES, Blank, art_envelope, check_master_intact, guided_filter, place, smooth

cv2.setNumThreads(3)
Image.MAX_IMAGE_PIXELS = 60_000_000

TREATMENTS = {"laser": "engraved", "colour": "uv_colour"}
MODEL_FILES = ("face_detection_yunet_2023mar.onnx", "u2net_human_seg.onnx")
MAX_PNG_BYTES = 4_800_000          # stays under the worker's 5 MB archive/transport bound
MIN_CHANGED_PX = 5000              # a render that drew (almost) nothing is a failure, not a preview
FACE_FRAC, MAX_UP = 0.40, 3.0      # face height as a share of the card, and the largest allowed upscale
FACE_ON_PERSON = 0.35              # mean person-matte inside a face box; a "face" on a card, logo or artwork has none
GROUP_RATIO = 0.60                 # a second face this tall (relative to the largest) makes it a group photo

_HASHED = {}


def block_network():
    """Models are verified local files. Nothing in this process may reach the network (no pooch download)."""
    def refuse(*_a, **_k):
        raise OSError("network disabled in studio")
    socket.socket.connect = refuse
    socket.socket.connect_ex = refuse
    socket.getaddrinfo = refuse


def models_dir():
    return os.environ.get("STUDIO_MODELS") or DEFAULT_MODELS


def verify_models(directory=None, manifest=None):
    """sha256 of each model file against MODELS.json. Fail closed with design_studio_failed."""
    import json
    directory = directory or models_dir()
    manifest = manifest or os.path.join(os.path.dirname(os.path.abspath(__file__)), "MODELS.json")
    try:
        with open(manifest, "rb") as handle:
            wanted = {m["file"]: m["sha256"] for m in json.load(handle)["models"]}
        for name in MODEL_FILES:
            path = os.path.join(directory, name)
            if os.path.islink(path) or not os.path.isfile(path):
                raise StudioError("design_studio_failed")
            info = os.stat(path)
            key = (path, info.st_size, info.st_mtime_ns)
            digest = _HASHED.get(key)
            if digest is None:
                h = hashlib.sha256()
                with open(path, "rb") as handle:
                    for chunk in iter(lambda: handle.read(1 << 20), b""):
                        h.update(chunk)
                digest = _HASHED[key] = h.hexdigest()
            if digest != wanted.get(name):
                raise StudioError("design_studio_failed")
    except StudioError:
        raise
    except Exception:
        raise StudioError("design_studio_failed") from None
    return directory


# ---------------------------------------------------------------- models
class Models:
    def __init__(self, directory):
        os.environ["U2NET_HOME"] = directory
        self._dir = directory
        self._det = cv2.FaceDetectorYN.create(
            os.path.join(directory, "face_detection_yunet_2023mar.onnx"), "", (320, 320), 0.6, 0.3, 5000)
        self._sess = None

    def faces(self, rgb):
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        for threshold in (0.6, 0.35):
            self._det.setScoreThreshold(threshold)
            out = []
            for scale in (1.0, 2.0, 0.5):
                im = cv2.resize(bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC) if scale != 1.0 else bgr
                if min(im.shape[:2]) < 24 or max(im.shape[:2]) > 4000:
                    continue
                self._det.setInputSize((im.shape[1], im.shape[0]))
                _, f = self._det.detect(im)
                if f is not None and len(f):
                    for r in f:
                        out.append(dict(x=r[0] / scale, y=r[1] / scale, w=r[2] / scale, h=r[3] / scale,
                                        score=float(r[-1])))
                    break
            if out:
                out.sort(key=lambda d: -d["w"] * d["h"] * d["score"])
                return out
        return []

    def matte(self, rgb):
        if self._sess is None:
            from rembg import new_session
            self._sess = new_session("u2net_human_seg", providers=["CPUExecutionProvider"])
        from rembg import remove
        m = remove(Image.fromarray(rgb), session=self._sess, only_mask=True)
        return np.asarray(m).astype(np.float32) / 255.0


# ---------------------------------------------------------------- source preparation
def load_source(source_bytes):
    try:
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(source_bytes))).convert("RGB")
    except Exception:
        raise StudioError("design_source_no_face") from None
    rgb = np.asarray(im)
    if min(rgb.shape[:2]) < 32:
        raise StudioError("design_source_low_res")
    mx = max(rgb.shape[:2])
    if mx > 2000:                            # keep the CPU cost bounded
        s = 2000.0 / mx
        rgb = cv2.resize(rgb, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    return rgb


def strip_overlays(rgb, notes):
    """Remove strongly coloured stickers/date stamps from an otherwise desaturated (sketch-like) image."""
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    S = hsv[..., 1].astype(np.float32) / 255
    V = hsv[..., 2].astype(np.float32) / 255
    if np.percentile(S, 90) > 0.30:           # real colour photo: leave it alone
        return rgb
    bad = (S > 0.55) & (V > 0.45)
    h, w = bad.shape
    border = np.zeros_like(bad)
    bw = int(0.22 * w)
    border[:, :bw] = True
    border[:, -bw:] = True
    border[:int(0.15 * h)] = True
    bad &= border
    if bad.sum() < 30:
        return rgb
    bad = cv2.dilate(bad.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(np.uint8)
    notes.append("overlay_removed")
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    out = cv2.inpaint(bgr, bad * 255, 4, cv2.INPAINT_TELEA)
    return cv2.cvtColor(out, cv2.COLOR_BGR2RGB)


def refine_matte(alpha, rgb, face, shrink=0.12):
    """Keep blobs that touch the main face, guided-filter the edge, light contrast stretch."""
    h, w = alpha.shape
    bin_ = (alpha > 0.5).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(bin_)
    fx0, fy0 = int(max(face["x"], 0)), int(max(face["y"], 0))
    fx1, fy1 = int(min(face["x"] + face["w"], w - 1)), int(min(face["y"] + face["h"], h - 1))
    keep = set(np.unique(lab[fy0:fy1 + 1, fx0:fx1 + 1]).tolist()) - {0}
    if keep:
        k = np.isin(lab, list(keep))
        for i in range(1, n):             # also keep large neighbours (e.g. a hand/arm separated by the matte)
            if i not in keep and st[i, 4] > 0.04 * bin_.sum():
                k |= lab == i
        soft = cv2.dilate(k.astype(np.uint8), np.ones((7, 7), np.uint8)).astype(np.float32)
        alpha = alpha * soft
    g = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0
    r = max(3, int(0.006 * max(h, w)))
    a = np.clip(guided_filter(g, alpha, r, 1e-3), 0, 1)
    a = smooth((a - 0.12 - shrink) / 0.76)
    return a.astype(np.float32)


def clean_edge(rgb, alpha, notes, width=None, pull=None):
    """Remove the bright outline that a sketch-like or glowing source leaves around hair and shoulders.

    The outer band of the subject (a few px, scaled to the photo) is recoloured from the colours deeper inside
    (normalised convolution from the solid core), and the matte is pulled in a little with a soft ramp. Hair keeps its
    own tone to the edge instead of the source's glow.
    """
    h, w = alpha.shape
    mx = max(h, w)
    width = int(width if width is not None else max(3, round(0.007 * mx)))
    pull = float(pull if pull is not None else 0.6 * width)
    core = (alpha > 0.9).astype(np.uint8)
    if core.sum() < 200:
        return rgb, alpha
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * width + 1, 2 * width + 1))
    inner = cv2.erode(core, k)
    if inner.sum() < 100:
        return rgb, alpha
    # Only a coloured glow around an otherwise grey picture (a stylised or sketch-like source) is a halo. A real
    # colour photo keeps its own sharp edge: recolouring it would only blur the hair and ears.
    sat = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)[..., 1].astype(np.float32) / 255.0
    band_ring = (core > 0) & (inner == 0)
    inner_s, band_s = float(sat[inner > 0].mean()), float(sat[band_ring].mean()) if band_ring.any() else 0.0
    if not (inner_s < 0.25 and band_s - inner_s > 0.05):
        return rgb, alpha
    f = rgb.astype(np.float32)
    inn = inner.astype(np.float32)
    sig = max(2.0, 1.2 * width)
    num = cv2.GaussianBlur(f * inn[..., None], (0, 0), sig)
    den = cv2.GaussianBlur(inn, (0, 0), sig)[..., None]
    far_num = cv2.GaussianBlur(f * inn[..., None], (0, 0), 3 * sig)
    far_den = cv2.GaussianBlur(inn, (0, 0), 3 * sig)[..., None]
    est = np.where(den > 2e-3, num / np.maximum(den, 1e-6), far_num / np.maximum(far_den, 1e-6))
    ok = np.maximum(den, far_den) > 1e-4
    dist = cv2.distanceTransform(1 - inner, cv2.DIST_L2, 5)
    m = smooth(dist / 2.0)[..., None] * ok
    out = np.clip(f * (1 - m) + est * m, 0, 255).astype(np.uint8)
    # matte: pull the outer edge in by about `pull` px and soften
    a = alpha
    if pull > 0.5:
        ks = int(round(pull)) * 2 + 1
        er = cv2.erode(a, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ks, ks)))
        a = cv2.GaussianBlur(er, (0, 0), max(0.8, pull / 2.5))
    notes.append("edge_cleaned")
    return out, np.clip(a, 0, 1).astype(np.float32)


# ---------------------------------------------------------------- framing
def frame_source(blank, rgb, alpha, face, face_frac=FACE_FRAC, max_up=MAX_UP, face_cx=0.68, top_margin=40):
    """Return canvas-aligned rgb, alpha, edge-fade, framing report. Everything in blank (full image) coordinates."""
    H, W = blank.H, blank.W
    h, w = rgb.shape[:2]
    x0c, y0c, x1c, y1c = blank.card_box
    cardh = y1c - y0c
    fh = face["h"]
    xa, xb = int(max(face["x"] - 0.2 * face["w"], 0)), int(min(face["x"] + 1.2 * face["w"], w))
    col = alpha[:, xa:xb].max(1) > 0.5
    ys = np.where(col[:int(face["y"] + 0.3 * fh)])[0]
    head_top = face["y"] - 0.55 * fh
    if len(ys):
        ht = float(ys.min())
        if face["y"] - 1.1 * fh <= ht <= face["y"] - 0.05 * fh:
            head_top = ht
    s_want = face_frac * cardh / fh
    s = min(s_want, max_up)
    low_res = s_want > max_up
    fcx = face["x"] + face["w"] / 2.0
    tx = x0c + face_cx * (x1c - x0c)
    ty = y0c + BEVEL + top_margin
    ox = int(round(tx - fcx * s))
    oy = int(round(ty - head_top * s))
    interp = cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC
    nw, nh = max(1, int(round(w * s))), max(1, int(round(h * s)))
    rgb_s = cv2.resize(rgb, (nw, nh), interpolation=interp)
    a_s = cv2.resize(alpha, (nw, nh), interpolation=interp)
    # soft fade where the source photo itself ends (side/bottom crop) so no hard cut edge shows
    fw_ = max(8, int(0.09 * min(nw, nh)))
    yy, xx = np.mgrid[0:nh, 0:nw].astype(np.float32)
    edge = smooth(np.minimum(np.minimum(xx, nw - 1 - xx) / fw_, (nh - 1 - yy) / max(fw_, 0.14 * nh)))   # top left alone: hair may touch it
    rgbC = np.zeros((H, W, 3), np.uint8)
    aC = np.zeros((H, W), np.float32)
    eC = np.zeros((H, W), np.float32)
    place(rgbC, rgb_s, ox, oy)
    place(aC, a_s, ox, oy)
    place(eC, edge, ox, oy)
    chin_y = oy + (face["y"] + fh) * s
    rep = dict(scale=float(s), wanted_scale=float(s_want), low_res=bool(low_res),
               face_px_src=[int(face["w"]), int(face["h"])], face_px_card=[int(face["w"] * s), int(fh * s)],
               chin_y=float(chin_y), face_cx_card=float(ox + fcx * s))
    return rgbC, aC, eC, rep


# ---------------------------------------------------------------- treatments
def line_screen(t, pitch=3.0, angle=0.0, aa=1.1):
    """Variable-width line screen: line width follows tone t in [0,1]."""
    H, W = t.shape
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    th = np.deg2rad(angle)
    ph = (yy * np.cos(th) + xx * np.sin(th)) / pitch
    d = np.abs(ph - np.floor(ph) - 0.5) * 2.0
    return np.clip((t - d) * pitch / (aa * 2.0) + 0.5, 0, 1).astype(np.float32)


def tone_map(rgb_u8, alpha, strength_clahe=0.7, gamma=0.9, local=1.0, contrast=1.0):
    g = cv2.cvtColor(rgb_u8, cv2.COLOR_RGB2GRAY)
    sel = alpha > 0.6
    if sel.sum() < 100:
        sel = alpha > 0.1
    ys, xs = np.where(alpha > 0.1)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    fillv = int(np.median(g[sel])) if sel.any() else 128
    gg = g.copy()
    gg[alpha < 0.3] = fillv
    roi = gg[y0:y1, x0:x1]
    tiles = (max(2, (x1 - x0) // 90), max(2, (y1 - y0) // 90))
    cl = cv2.createCLAHE(clipLimit=2.4 * local, tileGridSize=tiles).apply(roi)
    cl_full = gg.copy()
    cl_full[y0:y1, x0:x1] = cl
    L = (1 - strength_clahe) * g.astype(np.float32) + strength_clahe * cl_full.astype(np.float32)
    L /= 255.0
    lo, hi = np.percentile(L[sel], (1.5, 99.0))
    L = np.clip((L - lo) / max(hi - lo, 1e-3), 0, 1)
    L = L ** gamma
    k = 4.0 * contrast                      # S-curve so skin lifts out of hair/clothing
    s0, s1 = 1 / (1 + np.exp(0.5 * k)), 1 / (1 + np.exp(-0.5 * k))
    L = (1 / (1 + np.exp(-k * (L - 0.5))) - s0) / (s1 - s0)
    bl = cv2.GaussianBlur(L, (0, 0), 1.6)   # gentle unsharp for card-size legibility
    L = np.clip(L + 0.6 * (L - bl), 0, 1)
    return L.astype(np.float32)


def treat_laser(blank, rgbC, aC, env, screen=0.55, pitch=3.0, angle=0.0, floor=0.0, peak=0.93, gamma=None,
                contrast=1.2, tex_gain=0.16, grain=0.05):
    out = blank.rgb.astype(np.float32) / 255.0
    alpha = aC * env
    L = tone_map(rgbC, aC, gamma=gamma if gamma else (0.95 if blank.dark else 1.05), contrast=contrast)
    if blank.dark:
        t = floor + (1 - floor) * L          # highlights -> bright metal marks
    else:
        t = floor + (1 - floor) * (1 - L)    # shadows -> black marks
    c = line_screen(np.clip(t, 0, 1), pitch=pitch, angle=angle)
    m = (1 - screen) * t + screen * c
    cov = np.clip(m * alpha, 0, 1)[..., None]
    if blank.dark:
        ink = blank.ink[None, None, :]
        lift = 1.0 + tex_gain * blank.tex[..., None]               # the blank's own texture modulates the exposed metal
        rng = np.random.default_rng(7)
        gn = cv2.GaussianBlur(rng.standard_normal(blank.gray.shape).astype(np.float32), (0, 0), 0.8)
        lift = lift + grain * gn[..., None]
        marks = np.clip(ink * lift * peak, 0, 1)
        res = out * (1 - cov) + marks * cov
    else:
        black = blank.ink[None, None, :]
        res = out * (1 - 0.94 * cov) + black * (0.94 * cov)
    return np.clip(res * 255.0 + 0.5, 0, 255).astype(np.uint8)


def treat_colour(blank, rgbC, aC, env, sat=1.06, lift=0.02):
    out = blank.rgb.astype(np.float32) / 255.0
    col = rgbC.astype(np.float32) / 255.0
    lab = cv2.cvtColor(col, cv2.COLOR_RGB2LAB)
    Lc = lab[..., 0] / 100.0
    sel = aC > 0.6
    if sel.any():
        lo, hi = np.percentile(Lc[sel], (0.5, 99.5))
        Ln = np.clip((Lc - lo) / max(hi - lo, 1e-3), 0, 1)
        Ln = np.clip(0.85 * Lc + 0.15 * Ln, 0, 1)
        bl = cv2.GaussianBlur(Ln, (0, 0), 1.4)
        Ln = np.clip(Ln + 0.35 * (Ln - bl), 0, 1)
        lab[..., 0] = Ln * 100.0
    col = np.clip(cv2.cvtColor(lab, cv2.COLOR_LAB2RGB), 0, 1)
    gray = col.mean(2, keepdims=True)
    col = np.clip(gray + sat * (col - gray), 0, 1)
    col = col * (1 - lift) + lift
    col = col * (1.0 + 0.035 * blank.tex[..., None])         # printed ink picks up the substrate texture
    alpha = (aC * env)[..., None]
    res = out * (1 - alpha) + np.clip(col, 0, 1) * alpha
    return np.clip(res * 255.0 + 0.5, 0, 255).astype(np.uint8)


# ---------------------------------------------------------------- public API
_MODELS = {}


def get_models(directory):
    if directory not in _MODELS:
        _MODELS[directory] = Models(directory)
    return _MODELS[directory]


def render_photo(source_bytes, blank_path, finish_id, treatment, **opts):
    """Return (png_bytes, report). Raises StudioError with one of the three fixed codes, never anything else."""
    try:
        return _render(source_bytes, blank_path, finish_id, treatment, **opts)
    except StudioError:
        raise
    except Exception:
        raise StudioError("design_studio_failed") from None


def _distinct(faces):
    """Drop detections that sit mostly on top of a stronger one: two real people's faces do not overlap like that."""
    kept = []
    for f in faces:                                   # already ordered strongest first
        area = f["w"] * f["h"]
        same = False
        for k in kept:
            ix = min(f["x"] + f["w"], k["x"] + k["w"]) - max(f["x"], k["x"])
            iy = min(f["y"] + f["h"], k["y"] + k["h"]) - max(f["y"], k["y"])
            if ix > 0 and iy > 0 and ix * iy > 0.25 * min(area, k["w"] * k["h"]):
                same = True
                break
        if not same:
            kept.append(f)
    return kept


def analyse(models, source, cardh):
    """Look at one reference. Returns a dict with status ok | group | low_res | no_face (+ arrays when ok)."""
    notes = []
    try:
        rgb = load_source(source)
    except StudioError as error:
        return dict(status="low_res" if error.code == "design_source_low_res" else "no_face")
    src_size = [int(rgb.shape[1]), int(rgb.shape[0])]
    rgb = strip_overlays(rgb, notes)
    faces = models.faces(rgb)
    if not faces:
        return dict(status="no_face")
    alpha0 = models.matte(rgb)
    if float((alpha0 > 0.5).mean()) < 0.01:
        return dict(status="no_face")
    H, W = alpha0.shape
    valid = []
    for f in faces:
        x0, y0 = int(max(f["x"], 0)), int(max(f["y"], 0))
        x1, y1 = int(min(f["x"] + f["w"], W)), int(min(f["y"] + f["h"], H))
        if x1 > x0 and y1 > y0 and float(alpha0[y0:y1, x0:x1].mean()) >= FACE_ON_PERSON:
            valid.append(f)
    if not valid:
        return dict(status="no_face")
    valid = _distinct(valid)
    face = valid[0]
    tallest = max(f["h"] for f in valid)
    if len(valid) > 1 and sorted((f["h"] for f in valid), reverse=True)[1] >= GROUP_RATIO * tallest:
        return dict(status="group", faces=len(valid))
    if len(valid) > 1:
        notes.append("other_faces_small")
    if FACE_FRAC * cardh / face["h"] > MAX_UP:
        return dict(status="low_res", faces=len(valid))
    return dict(status="ok", rgb=rgb, alpha0=alpha0, face=face, faces=len(valid), notes=notes, src_size=src_size)


# a group photo is the most useful thing to tell the customer, then a too-small face, then no face
_WORST = {"group": "design_source_group_photo", "low_res": "design_source_low_res", "no_face": "design_source_no_face"}


def _render(source_bytes, blank_path, finish_id, treatment, **opts):
    t0 = time.time()
    sources = [source_bytes] if isinstance(source_bytes, (bytes, bytearray)) else list(source_bytes)
    if (treatment not in TREATMENTS or finish_id not in FINISHES or not 1 <= len(sources) <= 3
            or any(not isinstance(b, (bytes, bytearray)) for b in sources)):
        raise StudioError("design_studio_failed")
    directory = verify_models()
    blank = Blank(blank_path, finish_id)
    models = get_models(directory)
    cardh = blank.card_box[3] - blank.card_box[1]
    chosen, index, seen = None, 0, []
    for index, raw in enumerate(sources):          # in the order given: the first clean single-person photo wins
        found = analyse(models, bytes(raw), cardh)
        if found["status"] == "ok":
            chosen = found
            break
        seen.append(found["status"])
    if chosen is None:
        for status in ("group", "low_res", "no_face"):
            if status in seen:
                raise StudioError(_WORST[status])
        raise StudioError("design_source_no_face")
    notes = chosen["notes"]
    rgb, alpha0, face = chosen["rgb"], chosen["alpha0"], chosen["face"]
    src_size = chosen["src_size"]
    alpha = refine_matte(alpha0, rgb, face, **({"shrink": opts["shrink"]} if "shrink" in opts else {}))
    if opts.get("clean_edge", True):
        rgb, alpha = clean_edge(rgb, alpha, notes)
    fk = {k: opts[k] for k in ("face_frac", "max_up", "face_cx", "top_margin") if k in opts}
    rgbC, aC, eC, rep = frame_source(blank, rgb, alpha, face, **fk)
    if rep["low_res"]:
        raise StudioError("design_source_low_res")
    aC = aC * eC
    env = art_envelope(blank, rep["chin_y"], rep["face_px_card"][1], rep["face_cx_card"],
                       **{k: opts[k] for k in ("fade_start", "fade_len", "side_start", "side_end") if k in opts})
    if TREATMENTS[treatment] == "engraved":
        res = treat_laser(blank, rgbC, aC, env,
                          **{k: opts[k] for k in ("screen", "pitch", "angle", "floor", "peak", "gamma", "contrast", "tex_gain", "grain") if k in opts})
    else:
        res = treat_colour(blank, rgbC, aC, env, **{k: opts[k] for k in ("sat", "lift") if k in opts})
    # copy the master everywhere the art may not touch, then verify the ENCODED png, not the array
    res[blank.keep] = blank.rgb[blank.keep]
    buffer = io.BytesIO()
    Image.fromarray(res).save(buffer, format="PNG")
    png = buffer.getvalue()
    check = check_master_intact(blank, np.asarray(Image.open(io.BytesIO(png)).convert("RGB")))
    if not (check["shape"] and check["back_identical"] and check["chip_identical"] and check["chip_core_identical"]
            and check["bevel_and_outside_identical"]) or check["changed_px"] < MIN_CHANGED_PX or len(png) > MAX_PNG_BYTES:
        raise StudioError("design_studio_failed")
    report = dict(
        treatment=treatment, finish_id=finish_id, reference_index=index, faces=chosen["faces"], face_px=int(face["h"]), face_score=round(float(face["score"]), 3),
        upscale=round(rep["scale"], 3), wanted_upscale=round(rep["wanted_scale"], 3), low_res=False,
        source_w=src_size[0], source_h=src_size[1], changed_px=check["changed_px"], master_intact=True,
        notes=",".join(notes), seconds=round(time.time() - t0, 2), png_sha256=hashlib.sha256(png).hexdigest())
    return png, report
