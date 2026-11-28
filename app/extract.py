"""Turn a messy, code-mixed transcript into structured landmark mentions.

Two modes:
  * rule-based (always available, no API key, instant) - used on stage as the safe default
  * LLM (optional, if OPENAI_API_KEY / GEMINI_API_KEY is set) - better on unusual phrasing;
    falls back to rule-based on any error or timeout.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field, asdict

from rapidfuzz import fuzz

from . import lexicon as L


@dataclass
class Mention:
    text: str                 # what the caller said, e.g. "murugan kovil"
    category: str | None      # temple / fuel / bus_stop ...
    name: str                 # distinguishing name, e.g. "murugan" ("" if only a category)
    relation: str | None      # opposite / near / next_to ...


@dataclass
class Extraction:
    mentions: list[Mention] = field(default_factory=list)
    area: str | None = None
    emergency: str | None = None
    source: str = "rules"

    def to_dict(self) -> dict:
        d = asdict(self)
        return d


_LATIN = re.compile(r"[a-z]")


def _norm(text: str) -> str:
    t = text.lower()
    t = re.sub(r"[.!?;:\"'()\[\]]", " ", t)
    t = t.replace(",", " , ")
    return re.sub(r"\s+", " ", t).strip()


def _find_all(text: str, phrases: list[str]) -> list[tuple[int, int, str]]:
    """Return (start, end, phrase) for each phrase occurrence, whole-word for latin script."""
    hits = []
    for p in sorted(phrases, key=len, reverse=True):
        if _LATIN.search(p):
            pat = r"(?<![a-z])" + re.escape(p) + r"(?![a-z])"
        else:
            pat = re.escape(p)
        for m in re.finditer(pat, text):
            hits.append((m.start(), m.end(), p))
    return hits


def _non_overlapping(hits):
    hits = sorted(hits, key=lambda h: (h[0], -(h[1] - h[0])))
    out, last_end = [], -1
    for h in hits:
        if h[0] >= last_end:
            out.append(h)
            last_end = h[1]
    return out


def _detect_emergency(t: str) -> str | None:
    for label, words in L.EMERGENCY_WORDS.items():
        if _find_all(t, words):
            return label
    return None


NOT_AREA_WORDS = {"mandapam", "mandabam", "mandapa", "kalyana", "mahal", "hospital", "apartment", "appartment",
                  "apartments", "garden", "gardens", "station", "temple", "school", "college", "market", "pakkathula",
                  "pakkathile", "pakkam", "nagar", "colony", "layout", "street", "theatre", "theater", "stores",
                  "medical", "medicals", "pharmacy", "complex", "church", "mosque", "masjid", "petrol", "bunk",
                  "signal", "junction", "bridge", "flyover", "office", "police", "railway", "metro", "bakery"}


def _detect_area(t: str) -> str | None:
    for area in sorted(L.AREAS, key=len, reverse=True):
        if re.search(r"(?<![a-z])" + re.escape(area) + r"(?![a-z])", t):   # whole words: "mysore city" is not "e city"
            return area
    # fuzzy: "pallavarm", "chrompettu" - but never an everyday word ("mandapam" is not Manapakkam)
    not_area = NOT_AREA_WORDS | L.STOPWORDS | set(getattr(L, "GENERIC_NAME_WORDS", ()))
    for tok in t.split():
        if tok in not_area:
            continue
        for area in L.AREAS:
            if area in L.EXACT_ONLY_AREAS:
                continue
            if len(tok) >= 5 and fuzz.ratio(tok, area) >= 85:
                return area
    # by sound: speech-to-text spellings "valaicheri" / "velacheri" = Velachery (same first letter only)
    from .locate import phonetic
    for tok in t.split():
        if len(tok) < 6 or tok in not_area:
            continue
        kt = phonetic(tok)
        for area in L.AREAS:
            if area in L.EXACT_ONLY_AREAS:
                continue
            if " " not in area and len(area) >= 6 and tok[0] == area[0] and fuzz.ratio(kt, phonetic(area)) >= 82:
                return area
    return None


def _drop_pronoun(names, pronouns):
    """Same list type (keeps .tier2_index), minus names starting with my / our / en..."""
    kept = [g for g in names if not (g[0] and g[0].split()[0] in pronouns)]
    try:
        out = type(names)(kept)
        out.tier2_index = {k: v for k, v in names.tier2_index.items() if k not in pronouns}
        return out
    except Exception:
        return kept


def extract_rules(transcript: str, gazetteer_names: list[str] | None = None) -> Extraction:
    t = _norm(transcript)
    ex = Extraction(emergency=_detect_emergency(t), area=_detect_area(t), source="rules")
    # "Adyar Bakery" (a shop in Pallavaram) is a NAME, not the area Adyar: if every time the area word is said
    # it is followed by a kind-of-place word, and our map has a place of that kind called that, it's the shop
    if ex.area and gazetteer_names and " " not in ex.area:
        named_as = {cat for gname, cat in gazetteer_names if gname == ex.area}
        if named_as:
            occ = [t[mm.end():].split()[:1] for mm in re.finditer(r"(?<![a-z])" + re.escape(ex.area) + r"(?![a-z])", t)]
            if occ and all(nx and any(nx[0].strip(".,") in L.CATEGORY_WORDS.get(c, []) for c in named_as) for nx in occ):
                ex.area = None

    vocab = {w for gname, _ in (gazetteer_names or []) for w in (gname or "").split() if len(w) >= 4}
    tagged = []  # (start, end, kind, value)
    for cat, words in L.CATEGORY_WORDS.items():
        for s, e, p in _find_all(t, words):
            tagged.append((s, e, "cat", cat))
    for name, cat in L.NAME_IMPLIES.items():
        for s, e, p in _find_all(t, [name]):
            tagged.append((s, e, "named", (name, cat)))
    for rel, words in L.RELATION_WORDS.items():
        for s, e, p in _find_all(t, words):
            tagged.append((s, e, "rel", rel))
    tagged = _non_overlapping([(s, e, k, v) for s, e, k, v in tagged])

    # Area words themselves are not landmarks
    area_spans = []
    if ex.area:                                   # EVERY time the area is said, not just the first
        for mm in re.finditer(r"(?<![a-z])" + re.escape(ex.area) + r"(?![a-z])", t):
            area_spans.append((mm.start(), mm.end()))
        if " " not in ex.area:                    # ...and its speech-to-text spellings ("velachedi")
            from .locate import phonetic as _pa
            ka = _pa(ex.area)
            for mm in re.finditer(r"[a-z]{5,}", t):
                w = mm.group()
                if w != ex.area and w[0] == ex.area[0] and (fuzz.ratio(w, ex.area) >= 80 or fuzz.ratio(_pa(w), ka) >= 82):
                    area_spans.append((mm.start(), mm.end()))

    # a street the caller said ("Gandhi Street", "Ayyasami School Street", "2nd Main Road") is an ADDRESS for
    # app/streets.py: its words are not landmarks ("gandhi" -> Gandhi Medicals, "main road" -> a bus stop of that name)
    street_spans = [(m.start(1) if m.group(1) else m.start(2), m.end()) for m in re.finditer(
        r"((?:[a-z0-9]+ ){1,3}?)(main road|cross street|cross road|street|road|lane|cross|avenue|salai)\b(?! ?(?:bus|metro|signal|junction|stop|station|bunk|depot))", t)]
    # every area name, not only the one we picked: "chromepet" is never the railway station by itself
    other_area_spans = [(m.start(), m.end()) for a in L.AREAS
                        for m in re.finditer(r"(?<![a-z])" + re.escape(a) + r"(?![a-z])", t)]
    area_tokens = {t[a:b] for a, b in area_spans if " " not in t[a:b] and t[a:b] != ex.area}   # "velachedi" for Velachery
    mentions: list[dict] = []
    used_named = set()
    for idx, (s, e, kind, val) in enumerate(tagged):
        if kind == "cat":
            # gather up to 3 name words immediately before the category word
            before = t[:s].split()
            name_words = []
            for w in reversed(before[-4:]):
                if w in (",", ".") or w.endswith(".") or w in L.STOPWORDS or any(w in ws for ws in L.RELATION_WORDS.values()):
                    break
                # "Velachery Chennai Silks": the area said before a real name is WHERE it is, not the name.
                # ("Chromepet nir thad railway station" keeps Chromepet: "nir thad" is no name on our map)
                if name_words and (w.strip(".,") in area_tokens or
                                   (w.strip(".,") in L.AREAS and any(x in vocab for x in name_words))):
                    break
                name_words.insert(0, w)
                if len(name_words) == 3:
                    break
            name = " ".join(name_words)
            # if the word before was a "named" hit (e.g. "indian oil bunk") reuse it
            if idx > 0 and tagged[idx - 1][2] == "named" and tagged[idx - 1][1] >= s - 1:
                used_named.add(idx - 1)
                # keep the words before it too: "bhavani amman temple" is ONE temple, not "bhavani" + "amman"
                pre = []
                for w in reversed(t[:tagged[idx - 1][0]].split()[-2:]):
                    if w in (",", ".") or w.endswith(".") or w in L.STOPWORDS or any(w in ws for ws in L.RELATION_WORDS.values()):
                        break
                    pre.insert(0, w)
                name = " ".join(pre + [tagged[idx - 1][3][0]])
                start = tagged[idx - 1][0] - (len(" ".join(pre)) + 1 if pre else 0)
            else:
                start = s - (len(name) + 1 if name else 0)
            if any(a <= start < b for a, b in area_spans) and not name:
                continue
            mentions.append({"start": max(start, 0), "end": e, "category": val, "name": name})
    cat_spans = [(m["start"], m["end"]) for m in mentions]
    for idx, (s, e, kind, val) in enumerate(tagged):
        if kind == "named" and idx not in used_named and not any(a <= s < b for a, b in cat_spans):
            pre = []                                   # "bhavani amman" (no "temple" after it) is one name too
            for w in reversed(t[:s].split()[-2:]):
                if w in (",", ".") or w.endswith(".") or w in L.STOPWORDS or any(w in ws for ws in L.RELATION_WORDS.values()):
                    break
                pre.insert(0, w)
            start = s - (len(" ".join(pre)) + 1 if pre else 0)
            mentions.append({"start": max(start, 0), "end": e, "category": val[1], "name": " ".join(pre + [val[0]])})

    # unknown proper names that match a real landmark in the gazetteer ("vetri", "janatha")
    mentions = [m for m in mentions if not any(a <= m["start"] and m["end"] <= b for a, b in street_spans)]
    if gazetteer_names:
        covered = [(m["start"], m["end"]) for m in mentions] + street_spans
        # a multi-word name said exactly ("UB City"): its short words would be skipped below
        not_street = [(a, b) for a, b in covered if (a, b) not in street_spans]
        road_words = {"main", "road", "street", "cross", "lane", "avenue", "salai", "1st", "2nd", "3rd", "4th", "5th"}
        # a shop called "My Father" / "Our Home": "my father fell" is about a person, never that shop
        PRONOUN = {"my", "our", "your", "his", "her", "their", "we", "i", "en", "enga", "namma", "mera", "meri",
                   "hamara", "mere", "nanna", "namma"}
        gazetteer_names = type(gazetteer_names)(g for g in gazetteer_names
                                                if not (g[0] and g[0].split()[0] in PRONOUN)) \
            if not hasattr(gazetteer_names, "tier2_index") else _drop_pronoun(gazetteer_names, PRONOUN)
        for gname, gcat in gazetteer_names:
            # "Dickenson Road", "Double Road": a place named after its road is still that place, but a name made
            # only of road words ("main road", "2nd street") is not
            if gname and " " in gname and len(gname) >= 6 and not set(gname.split()) <= road_words:
                for mm in re.finditer(r"(?<![a-z])" + re.escape(gname) + r"(?![a-z])", t):
                    if not any(a <= mm.start() < b for a, b in not_street) and \
                            not any(a <= mm.start() < b for a, b in area_spans):
                        mentions.append({"start": mm.start(), "end": mm.end(), "category": gcat, "name": gname})
                        covered.append((mm.start(), mm.end()))
                        not_street.append((mm.start(), mm.end()))     # same name listed twice = still ONE place
        # ...or said with speech-to-text spelling ("sennai silk" = "Chennai Silks"): same number of words, by sound
        from .locate import phonetic as _ph
        words = [(m.start(), m.end(), m.group()) for m in re.finditer(r"[a-z]+", t)]
        for gname, gcat in gazetteer_names:
            if not gname or " " not in gname or len(gname) < 8:
                continue
            n, kg = len(gname.split()), _ph(gname)
            # a street span blocks a sound-match unless the place itself is named after a road ("Double Road
            # Indiranagara" bus stop said as "double road idiranagara")
            named_after_road = bool(set(gname.split()) & road_words)
            for i in range(len(words) - n + 1):
                st, en = words[i][0], words[i + n - 1][1]
                if words[i][2] in L.STOPWORDS or len(words[i][2]) < 3:
                    continue
                block = [c for c in covered if c not in street_spans] if named_after_road else covered
                if any(a <= st < b for a, b in block) or any(a <= st < b for a, b in area_spans):
                    continue
                kw = _ph(t[st:en])
                if len(kw) >= 7 and fuzz.ratio(kw, kg) >= 93:
                    mentions.append({"start": st, "end": en, "category": gcat, "name": gname})
                    covered.append((st, en))
        # full-city names (tiered mode): "phoenix marketcity" = "Phoenix Market City", "infosys gate" = "Infosys
        # Gate 6". Same words (spaces ignored), or the first 2+ words of the name. Looked up by first word: fast.
        t2idx = getattr(gazetteer_names, "tier2_index", None) or {}
        if t2idx:
            for i, (st0, _e0, w0) in enumerate(words):
                if w0 not in t2idx or any(a <= st0 < b for a, b in covered) or any(a <= st0 < b for a, b in area_spans):
                    continue
                for gname, gcat in t2idx[w0]:
                    gw = gname.split()
                    hit = None
                    for n in range(min(len(gw) + 1, len(words) - i), 1, -1):    # longest window first
                        said = [x[2] for x in words[i:i + n]]
                        if "".join(said) == "".join(gw) or (n >= 2 and said == gw[:n]):
                            hit = (st0, words[i + n - 1][1]); break
                    if hit:
                        mentions.append({"start": hit[0], "end": hit[1], "category": gcat, "name": t[hit[0]:hit[1]]})
                        covered.append(hit)
                        break
        covered = covered + other_area_spans      # a lone area word is never a place ("chromepet" -> the station)
        toks = [(m.start(), m.end(), m.group()) for m in re.finditer(r"[a-z]{4,}", t)]
        for s, e, w in toks:
            if w in L.STOPWORDS or w in L.GENERIC_NAME_WORDS or w in L.ALONE_NEVER or any(a <= s < b for a, b in covered):
                continue
            if any(a <= s < b for a, b in area_spans):
                continue
            if any(w in ws for ws in L.RELATION_WORDS.values()):
                continue
            from .locate import phonetic
            kw = phonetic(w)
            for gname, gcat in gazetteer_names:
                first = gname.split()[0] if gname else ""
                whole = phonetic(gname)
                # short words need an exact first-word match: "place" must not become "Palace"
                if (len(first) >= 4 and (fuzz.ratio(w, first) >= 88 if len(w) >= 6 else w == first)) or (
                        len(kw) >= 7 and len(whole) >= 7 and fuzz.partial_ratio(kw, whole) >= 92
                        and len(kw) >= 0.5 * len(whole)):
                    mentions.append({"start": s, "end": e, "category": gcat, "name": w})
                    break

    mentions.sort(key=lambda m: m["start"])

    # attach the closest relation word within the same comma-separated clause
    rels = [(s, e, v) for s, e, k, v in tagged if k == "rel"]
    commas = [m.start() for m in re.finditer(",", t)]

    def clause(pos):
        lo = max([c for c in commas if c < pos], default=-1)
        hi = min([c for c in commas if c > pos], default=len(t))
        return lo, hi

    for m in mentions:
        lo, hi = clause(m["start"])
        best, best_d = None, 10 ** 9
        for s, e, v in rels:
            if lo < s < hi:
                d = min(abs(s - m["end"]), abs(e - m["start"]))
                if d < best_d:
                    best, best_d = v, d
        m["relation"] = best

    # "no temple there", "kovil ethuvum kidaiyathu", "bus stop illa", "koi mandir nahi": the caller says what is
    # NOT there (18:35 call: "no temple, no bus stop" became Ramar Temple, then a wrong pin)
    neg_after = re.compile(r"^[\s,.]*(?:(?:here|there|anga|inga|pakkathula|near|nearby|around|ah|um)\s+){0,2}"
                           r"(?:(?:ethuvum|ethum|onnum|ethuvume|kuda|bhi|koi)\s+)?"
                           r"(?:kidaiyathu|kidayathu|kidaiyadhu|kedaiyathu|illa|illai|ille|illey|nahi|nahin|nahi hai|"
                           r"nahin hai|not there|isn't there|is not there)\b")
    neg_before = re.compile(r"(?:^|[\s,.])(?:no|not a|not any|illa|illai|koi nahi|without|there is no|there's no)\s*$")
    NEG_NAME = {"no", "illa", "illai", "not", "any", "koi"}
    kept = []
    for m in mentions:
        name_neg = m["name"] and set(m["name"].split()) <= NEG_NAME
        if neg_after.match(t[m["end"]:m["end"] + 45]):
            continue
        if (not m["name"] or name_neg) and neg_before.search(t[max(0, m["start"] - 14):m["start"]] + (" " if name_neg else "")):
            continue
        if name_neg:                                      # "no temple" -> never a temple named "no"
            continue
        kept.append(m)
    mentions = kept

    ex.mentions = [Mention(text=t[m["start"]:m["end"]].strip(), category=m["category"],
                           name=m["name"], relation=m["relation"]) for m in mentions]
    return ex


# --------------------------------------------------------------------------- LLM mode
LLM_PROMPT = """You extract location clues from an Indian emergency caller's speech.
The speech may mix Tamil, Hindi and English, in any script, and may contain recognition errors.
Return ONLY JSON:
{"emergency": short label or null,
 "area": locality name or null,
 "mentions": [{"text": exact words, "category": one of [temple, church, mosque, fuel, school,
   college, hospital, clinic, bank, pharmacy, bus_stop, bus_station, railway_station, police,
   cinema, supermarket, bakery, post_office, other], "name": distinguishing name in roman
   letters without the category word ("" if none), "relation": one of [opposite, near, next_to,
   behind, front, after, corner, null] describing where the CALLER is relative to it}]}
Transcript: """


def extract_llm(transcript: str, timeout: float = 6.0) -> Extraction | None:
    import httpx

    key = os.getenv("OPENAI_API_KEY")
    gkey = os.getenv("GEMINI_API_KEY")
    try:
        if key:
            r = httpx.post(
                os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1") + "/chat/completions",
                headers={"Authorization": f"Bearer {key}"},
                json={"model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                      "response_format": {"type": "json_object"}, "temperature": 0,
                      "messages": [{"role": "user", "content": LLM_PROMPT + transcript}]},
                timeout=timeout)
            data = json.loads(r.json()["choices"][0]["message"]["content"])
        elif gkey:
            model = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
            r = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gkey}",
                json={"contents": [{"parts": [{"text": LLM_PROMPT + transcript}]}],
                      "generationConfig": {"responseMimeType": "application/json", "temperature": 0}},
                timeout=timeout)
            data = json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
        else:
            return None
        ms = [Mention(text=m.get("text", ""), category=(m.get("category") or None),
                      name=(m.get("name") or "").lower(), relation=m.get("relation"))
              for m in data.get("mentions", []) if m.get("category") and m.get("category") != "other"]
        area = (data.get("area") or "").lower() or None
        if area and area not in L.AREAS:
            area = _detect_area(area)
        return Extraction(mentions=ms, area=area, emergency=data.get("emergency"), source="llm")
    except Exception:
        return None


def extract(transcript: str, gazetteer_names=None, use_llm: bool = True) -> Extraction:
    rules = extract_rules(transcript, gazetteer_names)
    if use_llm and (os.getenv("OPENAI_API_KEY") or os.getenv("GEMINI_API_KEY")):
        llm = extract_llm(transcript)
        if llm and llm.mentions:
            llm.area = llm.area or rules.area
            llm.emergency = llm.emergency or rules.emergency
            return llm
    return rules


def detect_yes_no(text: str) -> str | None:
    t = _norm(text)
    if _find_all(t, L.NO_WORDS):
        return "no"
    if _find_all(t, L.YES_WORDS):
        return "yes"
    return None
