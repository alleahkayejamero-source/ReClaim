"""ReClaim intelligent matching engine.

Compares a lost-item report with found-item reports using six signals:
text (TF-IDF + cosine), image (OpenCV), colour, category, location and date.
Runs entirely offline with scikit-learn and NumPy.

A high score only means two reports MAY describe the same item. Ownership is
always decided by a person through the claim and verification process.
"""
import math
import re
from dataclasses import dataclass
from datetime import datetime
from difflib import SequenceMatcher

from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

import image_processing

# --------------------------------------------------------------------------
# Text normalisation
# --------------------------------------------------------------------------
_SYNONYM_GROUPS = {
    "phone": ["cellphone", "smartphone", "mobile", "cp", "handset", "cellular"],
    "wallet": ["purse", "pitaka", "billfold", "cardholder", "coinpurse"],
    "bag": ["backpack", "bagpack", "knapsack", "rucksack", "sling", "tote", "handbag", "satchel"],
    "key": ["susi", "keychain", "keyring", "lanyard"],
    "id": ["identification", "ids"],
    "umbrella": ["payong"],
    "earphone": ["earbud", "headphone", "headset", "airpod", "airpods"],
    "bottle": ["tumbler", "flask", "hydroflask"],
    "jacket": ["hoodie", "sweater", "cardigan", "jersey"],
    "eyeglass": ["glass", "spectacle", "eyeglasses", "eyewear"],
    "charger": ["adapter", "adaptor", "powerbank"],
    "gray": ["grey"],
    "notebook": ["journal", "planner"],
}
_GENERIC_WORDS = {"lost", "found", "item", "near", "left", "last", "seen", "around", "campus",
                  "please", "contact", "small", "big", "has", "have", "with"}


def _stem(token):
    return token[:-1] if len(token) > 3 and token.endswith("s") and not token.endswith("ss") else token


_SYN = {}
for _canon, _words in _SYNONYM_GROUPS.items():
    for _w in _words:
        _SYN[_stem(_w)] = _canon
        _SYN[_w] = _canon


def tokenize(text):
    """Lower-case, stem, map synonyms and drop stop words."""
    tokens = []
    for raw in re.findall(r"[a-z0-9]+", (text or "").lower()):
        if len(raw) < 2 or raw in ENGLISH_STOP_WORDS or raw in _GENERIC_WORDS:
            continue
        tok = _SYN.get(raw) or _SYN.get(_stem(raw)) or _stem(raw)
        tokens.append(tok)
    return tokens


def _norm_text(text):
    return " ".join(tokenize(text))


# --------------------------------------------------------------------------
# Colours
# --------------------------------------------------------------------------
COLOR_RGB = {
    "black": (25, 25, 25), "dark gray": (75, 75, 75), "gray": (128, 128, 128),
    "silver": (195, 195, 200), "white": (245, 245, 245), "red": (200, 40, 40),
    "maroon": (110, 25, 40), "pink": (240, 150, 180), "orange": (240, 130, 30),
    "yellow": (245, 215, 50), "gold": (210, 170, 60), "green": (50, 150, 80),
    "olive": (110, 120, 50), "teal": (30, 130, 130), "blue": (50, 100, 200),
    "navy blue": (25, 40, 100), "light blue": (140, 190, 235), "purple": (125, 70, 170),
    "brown": (110, 70, 45), "light brown": (190, 150, 110), "beige": (225, 205, 175),
    "cream": (250, 240, 215),
}
_COLOR_ALIASES = {"grey": "gray", "dark grey": "dark gray", "navy": "navy blue", "tan": "light brown",
                  "khaki": "beige", "violet": "purple", "turquoise": "teal", "lavender": "purple",
                  "charcoal": "dark gray", "maroon red": "maroon", "sky blue": "light blue"}
_RELATED_COLORS = {
    frozenset({"black", "dark gray"}): 0.85, frozenset({"navy blue", "blue"}): 0.85,
    frozenset({"light brown", "beige"}): 0.80, frozenset({"brown", "light brown"}): 0.85,
    frozenset({"gray", "silver"}): 0.80, frozenset({"gray", "dark gray"}): 0.85,
    frozenset({"white", "cream"}): 0.80, frozenset({"cream", "beige"}): 0.85,
    frozenset({"gold", "yellow"}): 0.70, frozenset({"light blue", "blue"}): 0.80,
    frozenset({"red", "maroon"}): 0.75, frozenset({"white", "silver"}): 0.65,
    frozenset({"black", "navy blue"}): 0.60, frozenset({"pink", "red"}): 0.45,
}


def parse_colors(text):
    """Return canonical colour names found in free text (e.g. 'Black and red' -> [black, red])."""
    t = (text or "").lower()
    found = []
    names = sorted(list(COLOR_RGB) + list(_COLOR_ALIASES), key=len, reverse=True)
    for name in names:
        if re.search(rf"\b{re.escape(name)}\b", t):
            canon = _COLOR_ALIASES.get(name, name)
            t = re.sub(rf"\b{re.escape(name)}\b", " ", t)
            if canon not in found:
                found.append(canon)
    return found


def _single_color_sim(a, b):
    if a == b:
        return 1.0
    rel = _RELATED_COLORS.get(frozenset({a, b}))
    if rel:
        return rel
    ra, rb = COLOR_RGB[a], COLOR_RGB[b]
    dist = math.dist(ra, rb)
    return max(0.0, 0.6 * (1 - dist / 260))


# --------------------------------------------------------------------------
# Categories
# --------------------------------------------------------------------------
_RELATED_CATEGORIES = {
    frozenset({"Mobile Phones", "Electronic Devices"}): 0.55,
    frozenset({"Wallets and Purses", "Identification Cards"}): 0.45,
    frozenset({"Bags and Backpacks", "School Supplies"}): 0.30,
    frozenset({"Books and Notebooks", "School Supplies"}): 0.45,
    frozenset({"Bags and Backpacks", "Wallets and Purses"}): 0.30,
    frozenset({"Keys", "Identification Cards"}): 0.20,
    frozenset({"Electronic Devices", "School Supplies"}): 0.25,
    frozenset({"Jewelry", "Other Personal Belongings"}): 0.40,
}


def category_similarity(a, b):
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if "Other Personal Belongings" in (a, b):
        return _RELATED_CATEGORIES.get(frozenset({a, b}), 0.30)
    return _RELATED_CATEGORIES.get(frozenset({a, b}), 0.0)


def _parse_dt(value):
    if isinstance(value, datetime):
        return value
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt)
        except (TypeError, ValueError):
            continue
    return None


def _brand_norm(text):
    return re.sub(r"[^a-z0-9 ]", "", (text or "").lower()).strip()


@dataclass
class MatchResult:
    item_id: int
    score: float
    tier: str
    breakdown: dict
    reasons: list
    conflicts: list


class MatchingEngine:
    COMPONENTS = ("text", "image", "color", "category", "location", "date")

    def __init__(self, settings, locations):
        self.s = settings
        self.locations = locations

    # ----- classification ---------------------------------------------------
    def tier_for(self, score):
        if score >= self.s["th_very_high"]:
            return "Very High Similarity"
        if score >= self.s["th_high"]:
            return "High Similarity"
        if score >= self.s["th_possible"]:
            return "Possible Match"
        return "Low Similarity"

    # ----- single-signal scorers -------------------------------------------
    def color_similarity(self, a, b):
        ca, cb = parse_colors(a), parse_colors(b)
        if not ca or not cb:
            return None, ca, cb
        def directed(x, y):
            return sum(max(_single_color_sim(i, j) for j in y) for i in x) / len(x)
        return (directed(ca, cb) + directed(cb, ca)) / 2, ca, cb

    def brand_similarity(self, a, b):
        a, b = _brand_norm(a), _brand_norm(b)
        if not a or not b:
            return None
        if a == b:
            return 1.0
        if a in b or b in a:
            return 0.9
        ratio = SequenceMatcher(None, a, b).ratio()
        return ratio if ratio >= 0.85 else 0.0

    def location_similarity(self, a, b):
        if not a or not b:
            return None, None
        if a.strip().lower() == b.strip().lower():
            return 1.0, 0.0
        pa, pb = self.locations.get(a), self.locations.get(b)
        if pa and pb:
            dist = math.dist(pa, pb)
            return math.exp(-dist / 45.0) * 0.95, dist
        ratio = SequenceMatcher(None, a.lower(), b.lower()).ratio()
        return (1.0, 0.0) if ratio >= 0.85 else (0.35, None)

    def date_similarity(self, lost_at, found_at):
        dl, df = _parse_dt(lost_at), _parse_dt(found_at)
        if not dl or not df:
            return None, None
        days = (df - dl).total_seconds() / 86400
        if days >= -0.25:
            return math.exp(-max(days, 0) / 10.0), days
        return max(0.0, 0.5 * (1 - abs(days) / 3)), days

    # ----- text -------------------------------------------------------------
    @staticmethod
    def lost_document(it):
        parts = [it.get("item_name"), it.get("item_name"), it.get("brand"), it.get("brand"),
                 it.get("category"), it.get("color"), it.get("distinguishing"),
                 it.get("distinguishing"), it.get("description"), it.get("additional_details")]
        return _norm_text(" ".join(p for p in parts if p))

    @staticmethod
    def found_document(it):
        """Full found-item text. Includes admin-only fields, used for scoring only."""
        parts = [it.get("item_name"), it.get("item_name"), it.get("brand"), it.get("brand"),
                 it.get("category"), it.get("color"), it.get("description"),
                 it.get("additional_observations"), it.get("private_details"),
                 it.get("private_details")]
        return _norm_text(" ".join(p for p in parts if p))

    @staticmethod
    def found_public_tokens(it):
        parts = [it.get("item_name"), it.get("brand"), it.get("color"), it.get("description")]
        return set(tokenize(" ".join(p for p in parts if p)))

    def _text_scores(self, query_doc, cand_docs, corpus_docs):
        docs = [query_doc] + cand_docs
        fit_docs = docs + list(corpus_docs or [])
        word = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, token_pattern=r"[a-z0-9]+")
        char = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)
        try:
            word.fit(fit_docs)
            char.fit(fit_docs)
        except ValueError:                 # empty vocabulary
            return [0.0] * len(cand_docs), {}
        wm, cm = word.transform(docs), char.transform(docs)
        w_cos = cosine_similarity(wm[0], wm[1:])[0]
        c_cos = cosine_similarity(cm[0], cm[1:])[0]
        raw = 0.6 * w_cos + 0.4 * c_cos
        full = max(self.s["text_full_score"], 0.01)
        idf = dict(zip(word.get_feature_names_out(), word.idf_))
        return [min(1.0, float(r) / full) for r in raw], idf

    # ----- ranking ----------------------------------------------------------
    def rank(self, query_kind, query_item, candidates, corpus_docs=None):
        """Score *query_item* against opposite-type *candidates*; best first."""
        if not candidates:
            return []
        if query_kind == "lost":
            qdoc = self.lost_document(query_item)
            cdocs = [self.found_document(c) for c in candidates]
        else:
            qdoc = self.found_document(query_item)
            cdocs = [self.lost_document(c) for c in candidates]
        text_scores, idf = self._text_scores(qdoc, cdocs, corpus_docs)
        results = []
        for cand, t_sim in zip(candidates, text_scores):
            lost, found = (query_item, cand) if query_kind == "lost" else (cand, query_item)
            res = self._compose(lost, found, t_sim, idf)
            res.item_id = cand["id"]
            results.append(res)
        results.sort(key=lambda r: r.score, reverse=True)
        return results

    def compare(self, lost, found, corpus_docs=None):
        """Convenience wrapper: score one lost/found pair."""
        return self.rank("lost", lost, [found], corpus_docs)[0]

    def duplicate_scores(self, kind, item, existing, corpus_docs=None):
        """Compare a NEW report with existing reports of the SAME type; returns [(row, 0-100)]."""
        if not existing:
            return []
        doc = self.lost_document if kind == "lost" else self.found_document
        dcol = "lost_at" if kind == "lost" else "found_at"
        text, _ = self._text_scores(doc(item), [doc(e) for e in existing], corpus_docs)
        out = []
        for e, t in zip(existing, text):
            if e.get("category") != item.get("category"):
                continue
            color, _, _ = self.color_similarity(item.get("color"), e.get("color"))
            loc, _ = self.location_similarity(item.get("location"), e.get("location"))
            d1, d2 = _parse_dt(item.get(dcol)), _parse_dt(e.get(dcol))
            date = math.exp(-abs((d1 - d2).total_seconds()) / 86400 / 3) if d1 and d2 else None
            img = image_processing.compare_features(item.get("image_features"), e.get("image_features"))
            comps = {"t": (0.40, t), "c": (0.10, color), "l": (0.15, loc), "d": (0.15, date), "i": (0.20, img)}
            avail = [(w, v) for w, v in comps.values() if v is not None]
            score = 100 * sum(w * v for w, v in avail) / sum(w for w, _ in avail)
            out.append((e, round(score, 1)))
        return sorted(out, key=lambda x: -x[1])

    def _compose(self, lost, found, text_sim, idf):
        reasons, conflicts = [], []
        cat_sim = category_similarity(lost.get("category"), found.get("category"))
        color_sim, c_lost, c_found = self.color_similarity(lost.get("color"), found.get("color"))
        brand_sim = self.brand_similarity(lost.get("brand"), found.get("brand"))
        loc_sim, loc_dist = self.location_similarity(lost.get("location"), found.get("location"))
        date_sim, days = self.date_similarity(lost.get("lost_at"), found.get("found_at"))
        img_sim = image_processing.compare_features(lost.get("image_features"), found.get("image_features"))

        text_component = text_sim if brand_sim is None else 0.8 * text_sim + 0.2 * brand_sim
        comps = {"text": text_component, "image": img_sim, "color": color_sim,
                 "category": cat_sim, "location": loc_sim, "date": date_sim}

        weights = {k: self.s[f"w_{k}"] for k in self.COMPONENTS}
        avail = {k: v for k, v in comps.items() if v is not None}
        total_w = sum(weights[k] for k in avail) or 1
        score = 100 * sum(weights[k] * v for k, v in avail.items()) / total_w
        if cat_sim == 0:                      # unrelated categories can never rank as a match
            score = min(score, self.s["th_possible"] - 1)
        score = round(score, 1)

        # --- explanations ---
        if cat_sim == 1:
            reasons.append(f"Same category: {lost['category']}")
        elif cat_sim > 0:
            reasons.append(f"Related categories: {lost['category']} and {found['category']}")
        else:
            conflicts.append(f"Different categories: {lost['category']} vs {found['category']}")
        if color_sim is not None:
            names = lambda cs: " / ".join(c.title() for c in cs)
            if color_sim >= 0.99:
                reasons.append(f"Same color: {names(c_lost)}")
            elif color_sim >= 0.65:
                reasons.append(f"Similar color: {names(c_lost)} and {names(c_found)}")
            elif color_sim < 0.3:
                conflicts.append(f"Different colors: {names(c_lost)} vs {names(c_found)}")
        if brand_sim is not None:
            if brand_sim >= 0.85:
                reasons.append(f"Same brand: {found.get('brand')}")
            else:
                conflicts.append(f"Different brands: {lost.get('brand')} vs {found.get('brand')}")
        if loc_sim is not None:
            if loc_sim >= 0.99:
                reasons.append(f"Same campus area: {found['location']}")
            elif loc_sim >= 0.5:
                reasons.append(f"Nearby campus locations: {lost['location']} and {found['location']}")
            elif loc_dist is not None and loc_dist > 75:
                conflicts.append(f"Locations are far apart: {lost['location']} vs {found['location']}")
        if days is not None:
            if days < -1:
                conflicts.append("The found report is dated before the loss was reported")
            elif days > 21:
                conflicts.append(f"Found {int(days)} days after the reported loss")
            elif days >= -0.25:
                reasons.append("Found on the same day as the loss" if days < 1
                               else f"Found {int(round(days))} day(s) after the reported loss")
        shared = (set(tokenize(" ".join(filter(None, [lost.get("item_name"), lost.get("brand"),
                  lost.get("distinguishing"), lost.get("description"), lost.get("additional_details")]))))
                  & self.found_public_tokens(found))
        shared -= {_stem(w) for w in (lost.get("category") or "").lower().split()}
        shared = sorted(shared, key=lambda t: -idf.get(t, 0))[:5]
        if shared:
            reasons.append("Descriptions contain related terms: " + ", ".join(shared))
        if img_sim is not None:
            if img_sim >= 0.6:
                reasons.append("Photos look visually alike (supporting evidence only)")
            elif img_sim < 0.25:
                conflicts.append("Photos look different (lighting and angle can affect this)")

        breakdown = {k: (None if v is None else round(v * 100, 1)) for k, v in comps.items()}
        return MatchResult(0, score, self.tier_for(score), breakdown, reasons, conflicts)
