"""Image feature extraction and comparison (OpenCV + NumPy, fully offline).

Three kinds of evidence are combined:
  * HSV colour histogram  - overall colour distribution
  * Perceptual hash       - coarse shape / layout (DCT based)
  * ORB descriptors       - local keypoints such as stickers, logos and scratches

Image similarity is supporting evidence only; it never proves ownership.
"""
import base64
import json

import cv2
import numpy as np

FEATURE_VERSION = 1


def _read(path):
    data = np.fromfile(path, dtype=np.uint8)      # works with non-ASCII Windows paths
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


def _resize(img, size=256):
    h, w = img.shape[:2]
    scale = size / max(h, w)
    if scale < 1:
        img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    return img


def color_histogram(img):
    h, w = img.shape[:2]
    mx, my = int(w * 0.08), int(h * 0.08)
    core = img[my:h - my, mx:w - mx] if h > 20 and w > 20 else img
    hsv = cv2.cvtColor(core, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1, 2], None, [16, 4, 4], [0, 180, 0, 256, 0, 256])
    hist = hist.flatten().astype("float32")
    total = hist.sum()
    return hist / total if total else hist


def perceptual_hash(img):
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    small = cv2.resize(gray, (32, 32), interpolation=cv2.INTER_AREA).astype("float32")
    dct = cv2.dct(small)[:8, :8].flatten()
    bits = dct > np.median(dct[1:])
    value = 0
    for b in bits:
        value = (value << 1) | int(b)
    return f"{value:016x}"


def orb_descriptors(img):
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    orb = cv2.ORB_create(nfeatures=300)
    _kp, des = orb.detectAndCompute(gray, None)
    return des


def extract_features(path):
    """Return a JSON string of features for the image at *path* (or None on failure)."""
    try:
        img = _read(path)
        if img is None:
            return None
        img = _resize(img)
        des = orb_descriptors(img)
        feats = {
            "v": FEATURE_VERSION,
            "hist": [round(float(v), 6) for v in color_histogram(img)],
            "phash": perceptual_hash(img),
            "orb": base64.b64encode(des.tobytes()).decode() if des is not None else None,
            "orb_n": int(len(des)) if des is not None else 0,
        }
        return json.dumps(feats)
    except Exception:          # a corrupt image must never break report submission
        return None


def _load(features):
    if not features:
        return None
    if isinstance(features, str):
        try:
            features = json.loads(features)
        except ValueError:
            return None
    return features


def _clip(x):
    return float(max(0.0, min(1.0, x)))


def compare_features(a, b):
    """Return similarity 0..1 between two feature sets, or None if either is missing."""
    fa, fb = _load(a), _load(b)
    if not fa or not fb:
        return None
    h1 = np.array(fa["hist"], dtype="float32")
    h2 = np.array(fb["hist"], dtype="float32")
    sim_hist = _clip(1 - cv2.compareHist(h1, h2, cv2.HISTCMP_BHATTACHARYYA) / 0.8)

    ham = bin(int(fa["phash"], 16) ^ int(fb["phash"], 16)).count("1")
    sim_hash = _clip(((1 - ham / 64) - 0.5) / 0.5)

    sim_orb = None
    if fa.get("orb") and fb.get("orb") and fa.get("orb_n", 0) > 5 and fb.get("orb_n", 0) > 5:
        d1 = np.frombuffer(base64.b64decode(fa["orb"]), dtype=np.uint8).reshape(-1, 32)
        d2 = np.frombuffer(base64.b64decode(fb["orb"]), dtype=np.uint8).reshape(-1, 32)
        pairs = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(d1, d2, k=2)
        good = [p[0] for p in pairs if len(p) == 2 and p[0].distance < 0.75 * p[1].distance]
        sim_orb = _clip((len(good) / max(1, min(len(d1), len(d2)))) / 0.30)

    parts = [(0.45, sim_hist), (0.20, sim_hash)]
    if sim_orb is not None:
        parts.append((0.35, sim_orb))
    total = sum(w for w, _ in parts)
    return round(sum(w * s for w, s in parts) / total, 4)
