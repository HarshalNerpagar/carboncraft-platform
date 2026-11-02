"""Blank geometry and the integrity checks. Everything here is measured from the approved blank itself."""
import cv2
import numpy as np

cv2.setNumThreads(3)

FINISHES = {
    # dark: marks are bright metal (ink colour) on a dark blank; otherwise black marks on bright metal
    "CC-BLANK-01": dict(dark=True),
    "CC-BLANK-02": dict(dark=True),
    "CC-BLANK-03": dict(dark=False),
    "CC-BLANK-04": dict(dark=False),
}

BEVEL = 20          # px kept pristine inside the card edge (the bevel highlight)
CHIP_GUARD = 12     # px around the chip that are always copied from the master
CHIP_CLEAR = 46     # px around the chip that stay free of art (soft ramp)


def smooth(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


def guided_filter(guide, src, r, eps):
    """Gray-guide guided filter (He et al.) using box filters only."""
    k = (2 * r + 1, 2 * r + 1)

    def mean(a):
        return cv2.boxFilter(a, -1, k, normalize=True)

    mI, mp = mean(guide), mean(src)
    cov = mean(guide * src) - mI * mp
    var = mean(guide * guide) - mI * mI
    a = cov / (var + eps)
    b = mp - a * mI
    return mean(a) * guide + mean(b)


def place(canvas, img, ox, oy):
    """Write img into canvas with top-left at (ox, oy); clipped; overwrites."""
    H, W = canvas.shape[:2]
    h, w = img.shape[:2]
    x0, y0 = max(ox, 0), max(oy, 0)
    x1, y1 = min(ox + w, W), min(oy + h, H)
    if x1 <= x0 or y1 <= y0:
        return
    canvas[y0:y1, x0:x1] = img[y0 - oy:y1 - oy, x0 - ox:x1 - ox]


class Blank:
    def __init__(self, path, finish):
        if finish not in FINISHES:
            raise ValueError("unknown finish")
        self.id = finish
        self.dark = FINISHES[finish]["dark"]
        self.path = str(path)
        bgr = cv2.imread(self.path, cv2.IMREAD_COLOR)
        if bgr is None:
            raise ValueError("blank unreadable")
        self.rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        H, W = self.rgb.shape[:2]
        self.H, self.W = H, W

        # --- front / back split from the white gap between the two cards
        diff = (255 - self.rgb.astype(np.int16)).max(2)
        nonwhite = diff > 30
        rows = nonwhite.sum(1)
        empty = np.where(rows[H // 3: 2 * H // 3] < 3)[0] + H // 3
        runs = np.split(empty, np.where(np.diff(empty) > 1)[0] + 1)
        run = max(runs, key=len)
        self.split = int((run[0] + run[-1]) // 2)       # first row of the back half

        # --- front card mask (filled, largest blob)
        top = nonwhite[:self.split].astype(np.uint8)
        n, lab, st, _ = cv2.connectedComponentsWithStats(top)
        i = 1 + int(np.argmax(st[1:, 4]))
        m = (lab == i).astype(np.uint8)
        pad = cv2.copyMakeBorder(m.copy(), 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
        fm = np.zeros((pad.shape[0] + 2, pad.shape[1] + 2), np.uint8)
        cv2.floodFill(pad, fm, (0, 0), 2)
        m = (pad[1:-1, 1:-1] != 2).astype(np.uint8)
        self.front_mask = np.zeros((H, W), bool)
        self.front_mask[:self.split] = m > 0
        x, y, w, h, _ = st[i]
        self.card_box = (int(x), int(y), int(x + w), int(y + h))     # x0,y0,x1,y1
        # distance from card edge -> bevel-safe inner area (rounded corners come for free)
        dist = cv2.distanceTransform(self.front_mask.astype(np.uint8), cv2.DIST_L2, 5)
        self.dist = dist
        self.inner = smooth((dist - BEVEL) / 6.0)       # 0 at bevel, 1 well inside

        # --- chip
        x0, x1, y0, y1 = 100, 420, 200, 480
        roi = cv2.cvtColor(self.rgb[y0:y1, x0:x1], cv2.COLOR_RGB2HSV)
        if self.dark or finish == "CC-BLANK-04":
            cm = (roi[..., 1] > 90) & (roi[..., 2] > 110) & (roi[..., 0] > 8) & (roi[..., 0] < 30)
        else:  # gold blank: chip found through its dark outline
            cm = self.rgb[y0:y1, x0:x1].max(2) < 70
        cm = cv2.morphologyEx(cm.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        n, lab, st, _ = cv2.connectedComponentsWithStats(cm)
        j = 1 + int(np.argmax(st[1:, 4]))
        cx, cy, cw, ch, _ = st[j]
        self.chip_box = (int(cx + x0), int(cy + y0), int(cx + x0 + cw), int(cy + y0 + ch))
        cb = self.chip_box
        self.chip_guard = (cb[0] - CHIP_GUARD, cb[1] - CHIP_GUARD, cb[2] + CHIP_GUARD, cb[3] + CHIP_GUARD)
        # soft "keep clear" field around the chip (1 = free for art)
        cm_full = np.zeros((H, W), np.uint8)
        cm_full[cb[1]:cb[3], cb[0]:cb[2]] = 1
        cd = cv2.distanceTransform(1 - cm_full, cv2.DIST_L2, 5)
        self.chip_free = smooth((cd - CHIP_GUARD) / float(CHIP_CLEAR - CHIP_GUARD))

        # --- texture of the master (high-pass), unit variance, so art "sits in" the metal
        g = cv2.cvtColor(self.rgb, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0
        hp = g - cv2.GaussianBlur(g, (0, 0), 5)
        sel = (dist > BEVEL + 20) & (self.chip_free > 0.99)
        sd = float(hp[sel].std()) + 1e-6
        self.tex = np.clip(hp / sd, -3, 3).astype(np.float32)
        self.gray = g

        # --- ink colour (dark finishes): brightest back-number pixels, white panel excluded
        by0, by1 = self.split + 360, self.split + 410
        reg = self.rgb[by0:by1, 90:650].reshape(-1, 3).astype(np.float32)
        reg = reg[reg.min(1) < 235]
        lum = reg.mean(1)
        thr = np.percentile(lum, 99.0)
        self.ink = reg[lum >= thr].mean(0) / 255.0 if self.dark else np.array([0.02, 0.02, 0.02], np.float32)

        # art zone (card coords)
        self.art_x0 = cb[2] + 20
        self.art_x1 = self.card_box[2] - BEVEL
        self.art_y0 = self.card_box[1] + BEVEL
        self.art_y1 = self.card_box[3] - BEVEL

        # pixels the art may never touch: the back half, the bevel and everything outside the card, the chip and its guard
        keep = self.inner <= 0
        keep[self.split:] = True
        g_ = self.chip_guard
        keep[g_[1]:g_[3], g_[0]:g_[2]] = True
        self.keep = keep


def art_envelope(blank, chin_y, face_h_card, face_cx_card, a_left_ramp=110, fade_start=0.35, fade_len=0.22,
                 side_start=0.85, side_end=1.45):
    H, W = blank.H, blank.W
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    x0c, y0c, x1c, y1c = blank.card_box
    left = smooth((xx - blank.art_x0) / a_left_ramp)                    # stay clear of the chip
    right = smooth((x1c - BEVEL - 6 - xx) / 40.0)                       # ease out before the right bevel
    y_b = y1c - BEVEL - 4
    y_a = min(chin_y + fade_start * face_h_card, y_b - fade_len * (y1c - y0c))
    bottom = 1.0 - smooth((yy - y_a) / (y_b - y_a))                     # clean fade-out below the chin
    side = 1.0 - smooth((np.abs(xx - face_cx_card) - side_start * face_h_card) / ((side_end - side_start) * face_h_card))
    env = left * right * bottom * side * blank.inner * blank.chip_free
    env[blank.split:] = 0.0
    return env.astype(np.float32)


def check_master_intact(blank, result_rgb_u8):
    """Back half, chip (+guard) and everything outside the inner art zone must equal the master."""
    m = blank.rgb
    if result_rgb_u8.shape != m.shape:
        return dict(shape=False, back_identical=False, chip_identical=False, chip_core_identical=False,
                    bevel_and_outside_identical=False, changed_px=0)
    ok_back = bool(np.array_equal(result_rgb_u8[blank.split:], m[blank.split:]))
    g = blank.chip_guard
    ok_chip = bool(np.array_equal(result_rgb_u8[g[1]:g[3], g[0]:g[2]], m[g[1]:g[3], g[0]:g[2]]))
    cb = blank.chip_box
    ok_core = bool(np.array_equal(result_rgb_u8[cb[1]:cb[3], cb[0]:cb[2]], m[cb[1]:cb[3], cb[0]:cb[2]]))
    changed = np.any(result_rgb_u8 != m, axis=2)
    ok_bevel = bool(not changed[blank.inner <= 0].any())
    return dict(shape=True, back_identical=ok_back, chip_identical=ok_chip, chip_core_identical=ok_core,
                bevel_and_outside_identical=ok_bevel, changed_px=int(changed.sum()))
