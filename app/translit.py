"""Make any caller transcript readable by the rule engine.

Speech-to-text (Sarvam on the phone line, Wispr Flow / Chrome in testing) often writes Tamil in
Tamil script: "முருகன் கோவில் பக்கத்துல". The word lists and the map are mostly in Latin letters,
so we turn Tamil script into the Tanglish people type ("murugan kovil pakkathula"), turn number
words into digits ("twenty minutes", "பன்னெண்டு" -> 20, 12), and keep only what the caller said
after a mid-sentence correction ("Pallavaram... illa illa, adhu illa, petrol bunk" -> "petrol bunk").
"""
import re

_V = {"அ": "a", "ஆ": "a", "இ": "i", "ஈ": "i", "உ": "u", "ஊ": "u", "எ": "e", "ஏ": "e",
      "ஐ": "ai", "ஒ": "o", "ஓ": "o", "ஔ": "au"}
_SIGN = {"ா": "a", "ி": "i", "ீ": "i", "ு": "u", "ூ": "u", "ெ": "e", "ே": "e", "ை": "ai",
         "ொ": "o", "ோ": "o", "ௌ": "au"}
_C = {"க": "k", "ங": "ng", "ச": "s", "ஞ": "nj", "ட": "d", "ண": "n", "த": "th", "ந": "n",
      "ப": "p", "ம": "m", "ய": "y", "ர": "r", "ல": "l", "வ": "v", "ழ": "zh", "ள": "l",
      "ற": "r", "ன": "n", "ஜ": "j", "ஷ": "sh", "ஸ": "s", "ஹ": "h", "ஃ": "h"}
_PULLI = "்"
_TA = re.compile(r"[஀-௿]+")


# (dead consonant, next consonant) -> spelling of each: பக்கம் pakkam, இங்க inga, ஆச்சு achu
_PAIR = {("ங", "க"): ("n", "g"), ("ஞ", "ச"): ("n", "j"), ("ண", "ட"): ("n", "d"),
         ("ந", "த"): ("n", "th"), ("ம", "ப"): ("m", "b"), ("ன", "ற"): ("n", "dr"),
         ("ச", "ச"): ("", "ch"), ("த", "த"): ("", "th"), ("ற", "ற"): ("t", "r"),
         ("ட", "ட"): ("t", "t")}


def ta_to_latin(word: str) -> str:
    out, i, n = [], 0, len(word)
    forced = None                        # spelling chosen for this consonant by the one before it
    while i < n:
        ch = word[i]
        if ch in _V:
            out.append(_V[ch]); i += 1; forced = None; continue
        if ch not in _C:
            out.append(ch); i += 1; forced = None; continue
        nxt = word[i + 1] if i + 1 < n else ""
        dead = nxt == _PULLI
        after = word[i + 2] if dead and i + 2 < n else ""
        if forced is not None:
            sound = forced
        elif dead and (ch, after) in _PAIR:
            sound = _PAIR[(ch, after)][0]
        elif dead and after == ch:
            sound = _C[ch]                                  # க்க kk, ப்ப pp, ல்ல ll
        elif i > 0 and (word[i - 1] in _SIGN or word[i - 1] in _V or word[i - 1] in _C):
            sound = {"க": "g", "ட": "d"}.get(ch, _C[ch])    # between vowels: முருகன் murugan
        else:
            sound = _C[ch]
        forced = None
        if dead and (ch, after) in _PAIR:
            forced = _PAIR[(ch, after)][1]
        elif dead and after == ch:
            forced = {"க": "k", "ப": "p"}.get(ch, _C[ch])
        out.append(sound)
        if dead:
            i += 2
        elif nxt in _SIGN:
            out.append(_SIGN[nxt]); i += 2; forced = None
        else:
            out.append("a"); i += 1; forced = None
    return "".join(out)


# ----------------------------------------------------------------------- Hindi (Devanagari) -> Latin
# Sarvam writes Hindi speech in Devanagari: "क्रोमपेट में सरवणा स्टोर्स के सामने". Place names must become Latin
# ("kromapet", "saravana stors") to match our map; Hindi words our rules already know stay as they are.
_HI_V = {"अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo", "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o",
         "औ": "au", "ऑ": "o", "ॲ": "e"}
_HI_M = {"ा": "aa", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo", "ृ": "ri", "े": "e", "ै": "ai", "ो": "o", "ौ": "au",
         "ॉ": "o", "ॅ": "e"}
_HI_C = {"क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
         "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
         "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r", "ल": "l", "ळ": "l", "व": "v",
         "श": "sh", "ष": "sh", "स": "s", "ह": "h", "क़": "q", "ख़": "kh", "ग़": "g", "ज़": "z", "ड़": "d", "ढ़": "dh",
         "फ़": "f", "य़": "y"}
_HI = re.compile("[\u0900-\u097f]+")


def hi_to_latin(word: str) -> str:
    sylls = []                                   # [consonant, vowel, inherent?]
    i, w = 0, word
    while i < len(w):
        ch = w[i]
        if i + 1 < len(w) and w[i + 1] == "\u093c" and ch + "\u093c" in _HI_C:   # nukta
            ch = ch + "\u093c"
            i += 1
        if ch in _HI_C:
            sylls.append([_HI_C[ch], "a", True])
        elif ch in _HI_M and sylls:
            sylls[-1][1], sylls[-1][2] = _HI_M[ch], False
        elif ch == "्" and sylls:                 # virama: no vowel
            sylls[-1][1], sylls[-1][2] = "", False
        elif ch in _HI_V:
            sylls.append(["", _HI_V[ch], False])
        elif ch in "ंँ":                          # anusvara / chandrabindu
            if sylls:
                sylls[-1][1] += "n"
                sylls[-1][2] = False
        elif ch == "ः":
            if sylls:
                sylls[-1][1] += "h"
        i += 1
    # only the final inherent "a" is dropped: place names here are mostly Tamil / Kannada, which keep their
    # middle vowels ("सरवणा" = Saravana, "पल्लावरम" = Pallavaram)
    if len(sylls) > 1 and sylls[-1][2]:
        sylls[-1][1] = ""
    out = "".join(c + v for c, v, _ in sylls)
    # map spellings write long vowels short: "pallaavaram" -> "pallavaram", "velaacheree" -> "velacheri"
    out = out.replace("aa", "a").replace("ee", "i").replace("oo", "u")
    if out.startswith("ph"):                     # फोरम / फीनिक्स: English "f"
        out = "f" + out[2:]
    return _HI_LOAN.get(out, out)


# English words written in Devanagari, as the map spells them
_HI_LOAN = {"mol": "mall", "mal": "mall", "thietar": "theatre", "thiyetar": "theatre", "theatar": "theatre",
            "stors": "stores", "stor": "stores", "finiks": "phoenix", "finix": "phoenix", "foram": "forum",
            "aspatal": "hospital", "haspital": "hospital", "hospitl": "hospital", "steshan": "station",
            "stesan": "station", "relve": "railway", "skul": "school", "iskul": "school", "benk": "bank",
            "baink": "bank", "petrol": "petrol", "pamp": "pump", "panp": "pump", "sigal": "signal",
            "signal": "signal", "metro": "metro", "kolej": "college", "kalej": "college", "medikal": "medical",
            "sentar": "center", "tavar": "tower", "kompleks": "complex", "rod": "road", "strit": "street",
            "mandir": "mandir", "masjid": "masjid", "charch": "church", "bekari": "bakery", "hotal": "hotel",
            "restorent": "restaurant", "bas": "bus", "stop": "stop", "dipo": "depot", "brij": "bridge",
            "flaiovar": "flyover", "jankshan": "junction", "sarkal": "circle", "get": "gate", "nambar": "number",
            "kros": "cross", "men": "main", "blok": "block", "leaut": "layout", "nagar": "nagar",
            "kromapet": "chromepet", "krompet": "chromepet", "kromapit": "chromepet", "krompit": "chromepet",
            "savana": "saravana", "savna": "saravana", "sarvana": "saravana", "savarana": "saravana",
            "savaranar": "saravana", "savarnar": "saravana", "sarvanath": "saravana", "saravna": "saravana", "kromepet": "chromepet", "gindi": "guindy",
            "adayar": "adyar", "tambaram": "tambaram", "pammal": "pammal", "vaitfild": "whitefield",
            "vhaitfild": "whitefield", "indiranagar": "indiranagar", "jayanagar": "jayanagar"}


def _hi_keep() -> set:
    from . import lexicon as L
    keep = set()
    for group in (L.RELATION_WORDS, L.EMERGENCY_WORDS, getattr(L, "CATEGORY_WORDS", {})):
        for words in group.values():
            for ph in words:
                keep.update(t for t in ph.split() if _HI.fullmatch(t))
    for ph in list(getattr(L, "YES_WORDS", [])) + list(getattr(L, "NO_WORDS", [])) + list(L.STOPWORDS):
        keep.update(t for t in str(ph).split() if _HI.fullmatch(t))
    return keep - set(_HI_FUNC)


# small Hindi words -> the Latin spelling our rules already use ("में" breaks a name like "mein" does)
_HI_FUNC = {"में": "mein", "के": "ke", "की": "ki", "का": "ka", "से": "se", "पर": "par", "है": "hai", "हैं": "hain",
            "हाँ": "haan", "हां": "haan", "जी": "ji", "नहीं": "nahi", "ना": "na", "को": "ko", "हम": "hum",
            "मैं": "main", "यहाँ": "yahan", "यहां": "yahan", "वहाँ": "wahan", "और": "aur", "भी": "bhi", "एक": "ek",
            "है।": "hai", "गया": "gaya", "गई": "gayi", "हो": "ho", "रहा": "raha", "रही": "rahi"}


_HI_KEEP: set | None = None


def romanize(text: str) -> str:
    global _HI_KEEP
    text = _TA.sub(lambda m: ta_to_latin(m.group()), text)
    if _HI.search(text):
        if _HI_KEEP is None:
            _HI_KEEP = _hi_keep()
        text = _HI.sub(lambda m: _HI_FUNC.get(m.group()) or (m.group() if m.group() in _HI_KEEP
                                                             else hi_to_latin(m.group())), text)
    return text


# ----------------------------------------------------------------------- number words -> digits
_UNITS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
          "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
          "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
          # Tamil, as romanize() spells it and as people type it
          "onnu": 1, "ondru": 1, "rendu": 2, "irandu": 2, "moonu": 3, "munu": 3, "naalu": 4,
          "nalu": 4, "anju": 5, "ainthu": 5, "aaru": 6, "aru": 6, "ezhu": 7, "ettu": 8,
          "onbathu": 9, "pathu": 10, "pathinonnu": 11, "pannendu": 12, "panniranndu": 12,
          "pannirandu": 12, "pathimoonu": 13, "pathinaalu": 14, "pathinanju": 15, "pathinainthu": 15,
          "pathinaaru": 16, "pathinezhu": 17, "pathinettu": 18, "patthonbathu": 19,
          # Hindi
          "ek": 1, "do": 2, "teen": 3, "char": 4, "paanch": 5, "panch": 5, "das": 10, "bees": 20,
          "pachees": 25, "tees": 30, "chalis": 40, "pachas": 50}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
         "eighty": 80, "ninety": 90,
         "irupathu": 20, "irubathu": 20, "muppathu": 30, "naarpathu": 40, "narpathu": 40,
         "aimbathu": 50, "ambathu": 50, "arubathu": 60, "ezhupathu": 70, "embathu": 80,
         "thonnooru": 90}
_TENS_PREFIX = {"irupaththi": 20, "irubaththi": 20, "irupathi": 20, "muppaththi": 30,
                "muppathi": 30, "naarpaththi": 40, "aimbaththi": 50, "aimbathi": 50}
_NOT_NUMBERS = {"do"}                        # "do you" in English; only a number before min/km
_WORD = re.compile(r"[a-z]+")


_SUFFIX = ("nnu", "nu", "kku", "ku", "la", "le")    # பன்னெண்டுன்னு "pannendunnu" -> 12


def _val(w: str, strip: bool = True) -> int | None:
    if strip:
        for suf in _SUFFIX:
            if w.endswith(suf) and len(w) > len(suf) + 3:
                v = _val(w[: -len(suf)], False)
                if v is not None and w[: -len(suf)] not in _NOT_NUMBERS:
                    return v
    if w in _UNITS:
        return _UNITS[w]
    if w in _TENS:
        return _TENS[w]
    for p, v in _TENS_PREFIX.items():            # irupaththi-anju -> 25
        if w.startswith(p) and w[len(p):] in _UNITS and _UNITS[w[len(p):]] < 10:
            return v + _UNITS[w[len(p):]]
    return None


def numbers_to_digits(text: str) -> str:
    toks = re.split(r"(\s+|[,.!?-])", text)
    out, i = [], 0
    while i < len(toks):
        w = toks[i].lower()
        v = _val(w) if _WORD.fullmatch(w or "-") else None
        if v is not None and w in _NOT_NUMBERS:
            rest = "".join(toks[i + 1:i + 3]).lower()
            if not re.match(r"\s*(min|km|kilo|nimi|hour|mani)", rest):
                v = None
        if v is None:
            out.append(toks[i]); i += 1; continue
        # twenty five / twenty-five
        if w in _TENS and i + 2 < len(toks) and toks[i + 1] in (" ", "-"):
            u = _UNITS.get(toks[i + 2].lower())
            if u is not None and u < 10:
                v += u; i += 2
        out.append(str(v)); i += 1
    return "".join(out)


# ----------------------------------------------------------------------- mid-sentence correction
_CORRECTION = re.compile(
    r"(?:\billa+i?\b[\s,.!]*\billa+i?\b|\b(?:adhu|athu|athu|adu)\s+illa+i?\b|\bno\s*,?\s+no\b|"
    r"\bnot\s+(?:that|there)\b|\bsorry\b|\bwait\b|\bnahi\s*,?\s+nahi\b|\bwo\s+nahi\b)[\s,.!]*",
    re.I)


def after_correction(text: str) -> str:
    """Keep what the caller said after correcting themselves, if they said something after it."""
    last = None
    for m in _CORRECTION.finditer(text):
        last = m
    if not last or last.start() == 0:
        return text
    rest = text[last.end():].strip()
    # the caller may chain markers: "illa illa. adhu illa. petrol bunk" -> handled by taking the last
    return rest if len(rest.split()) >= 2 else text


_LEX = None


def _lexicon_map() -> list[tuple[str, str]]:
    """Tamil-script words already in lexicon.py -> their English word ("பஸ் ஸ்டாப்" -> "bus stop")."""
    global _LEX
    if _LEX is None:
        from . import lexicon as L
        pairs = []
        for groups in (L.CATEGORY_WORDS, L.RELATION_WORDS, L.EMERGENCY_WORDS):
            for words in groups.values():
                latin = next((w for w in words if re.search(r"[a-z]", w)), None)
                if latin:
                    pairs += [(w, latin) for w in words if _TA.search(w)]
        pairs += [(w, en) for en, ws in LOANWORDS.items() for w in ws]
        _LEX = sorted(pairs, key=lambda p: -len(p[0]))
    return _LEX


# English words people say inside Tamil speech, as Tamil-script speech-to-text writes them
LOANWORDS = {
    "railway station": ["ரெயில்வே ஸ்டேஷன்", "ரயில்வே ஸ்டேஷன்", "ரெயில் ஸ்டேஷன்", "ரயில் ஸ்டேஷன்"],
    "railway": ["ரெயில்வே", "ரயில்வே"], "station": ["ஸ்டேஷன்", "ஸ்டேசன்"],
    "opposite": ["ஆப்போசிட்டு", "ஆப்போசிட்", "ஆப்போசிட்ல", "ஆப்போஸிட்", "ஆப்போசிட்டில்", "ஆப்போஸிட்டு"],
    "near": ["நியர்"], "next to": ["நெக்ஸ்ட் டு"], "behind": ["பிஹைண்ட்"],
    "school": ["ஸ்கூல்"], "hospital": ["ஹாஸ்பிட்டல்", "ஹாஸ்பிடல்", "ஆஸ்பிட்டல்"], "college": ["காலேஜ்"],
    "bus": ["பஸ்"], "stop": ["ஸ்டாப்"], "stand": ["ஸ்டாண்ட்"], "signal": ["சிக்னல்"],
    "junction": ["ஜங்ஷன்", "ஜங்சன்"], "bridge": ["பிரிட்ஜ்"], "toll": ["டோல்"], "petrol": ["பெட்ரோல்"],
    "bunk": ["பங்க்"], "shop": ["ஷாப்"], "temple": ["டெம்பிள்"], "mall": ["மால்"], "hotel": ["ஹோட்டல்", "ஓட்டல்"],
    "accident": ["ஆக்சிடென்ட்", "ஆக்ஸிடென்ட்", "ஆக்சிடெண்ட்", "ஆக்ஸிடெண்ட்"], "bike": ["பைக்"],
    "mahal": ["மஹால்", "மகால்"], "road": ["ரோடு", "ரோட்"], "main road": ["மெயின் ரோடு", "மெயின் ரோட்"],
    "chromepet": ["குரோம்பேட்டை", "குரோம்பேட்", "குரோம் பேட்", "குரோம் பேட்டை", "க்ரோம்பேட்"],
    # place / shop names as Sarvam writes them in Tamil script (28 Nov call: "சென்னை சில்க் வளைச்செரி"
    # became "sennai silk valaicheri" and matched nothing)
    "chennai": ["சென்னை"], "silks": ["சில்க்ஸ்", "சில்க்"],
    # medical words said in English inside Tamil speech
    "stomach pain": ["ஸ்டொமக் பெயின்", "ஸ்டமக் பெயின்", "ஸ்டோமக் பெயின்"], "stomach": ["ஸ்டொமக்", "ஸ்டமக்", "ஸ்டோமக்"],
    "chest pain": ["செஸ்ட் பெயின்"], "pain": ["பெயின்", "பெய்ன்"], "fever": ["ஃபீவர்", "பீவர்"],
    "emergency": ["எமர்ஜென்சி", "எமர்ஜன்சி"], "heart attack": ["ஹார்ட் அட்டாக்"], "breathing": ["ப்ரீத்திங்", "பிரீத்திங்"],
    "vomiting": ["வாமிட்டிங்"], "bleeding": ["ப்ளீடிங்"], "fits": ["ஃபிட்ஸ்"], "delivery": ["டெலிவரி"], "pregnancy": ["பிரெக்னன்சி", "ப்ரெக்னன்சி", "பிரக்னன்சி", "ப்ரக்னன்சி", "பிரெக்னென்சி"],
    "pregnant": ["பிரெக்னன்ட்", "ப்ரெக்னன்ட்", "பிரக்னன்ட்", "ப்ரெக்னென்ட்"], "emergency support": ["எம்என்ஜி சப்போர்ட்"],
    "location": ["லொகேஷன்", "லோகேஷன்"], "ambulance": ["ஆம்புலன்ஸ்"],
    # home addresses: "நேரு நகர் மூணாவது தெருவுல, வீட்டு நம்பர் 12"
    "street": ["தெரு", "ஸ்ட்ரீட்"], "main road": ["மெயின் ரோடு", "மெயின் ரோட்", "மெயின் சாலை"], "cross": ["கிராஸ்"],
    "nagar": ["நகர்"], "nehru": ["நேரு"], "chitlapakkam": ["சிட்லபாக்கம்", "சிட்லப்பாக்கம்", "சிட்லபாக்"],
    "radha nagar": ["ராதா நகர்"], "krishna nagar": ["கிருஷ்ணா நகர்"], "zameen pallavaram": ["ஜமீன் பல்லாவரம்"], "gandhi": ["காந்தி"], "house": ["வீட்டு", "வீடு", "ஹவுஸ்"],
    "door": ["டோர்"], "flat": ["ஃப்ளாட்", "பிளாட்"], "number": ["நம்பர்", "நெம்பர்"],
    "1st": ["முதல்", "ஒண்ணாவது", "ஒன்றாவது", "பர்ஸ்ட்", "ஃபர்ஸ்ட்", "ஃபஸ்ட்", "பஸ்ட்"], "2nd": ["ரெண்டாவது", "இரண்டாவது", "செகண்ட்"],
    "3rd": ["மூணாவது", "மூன்றாவது", "தேர்ட்", "தர்ட்"], "4th": ["நாலாவது", "நான்காவது", "ஃபோர்த்", "போர்த்"], "5th": ["அஞ்சாவது", "ஐந்தாவது"],
    "6th": ["ஆறாவது"], "7th": ["ஏழாவது"], "8th": ["எட்டாவது"], "9th": ["ஒன்பதாவது"], "10th": ["பத்தாவது"],
    "velachery": ["வேளச்சேரி", "வேலச்சேரி", "வளைச்செரி", "வளச்சேரி", "வேலைச்சேரி", "வேளச்செரி", "வேலச்செரி",
                  "வேலைச்சி", "வேளச்சி"],
    "pallavaram": ["பல்லாவரம்", "பல்லவரம்"], "guindy": ["கிண்டி"], "tambaram": ["தாம்பரம்"],
    "adyar": ["அடையார்", "அடையாறு"], "t nagar": ["தி நகர்", "டி நகர்", "தியாகராய நகர்"],
    "pammal": ["பம்மல்"], "hasthinapuram": ["ஹஸ்தினாபுரம்", "அஸ்தினாபுரம்"],
    "vijayanagar": ["விஜயநகர்", "விஜய நகர்"], "airport": ["ஏர்போர்ட்"],
    "phoenix": ["ஃபீனிக்ஸ்", "பீனிக்ஸ்"], "pothys swarna": ["போத்திஸ்வர்ண", "பூத்திஸ்வர்ண", "போத்தீஸ்வர்ண", "பூதீஸ்வர்ண"],
    "pothys": ["போத்தீஸ்", "பூத்திஸ்", "புத்திஸ்", "பொத்திஸ்"], "saravana stores": ["சரவணா ஸ்டோர்ஸ்"],
}
# a Tamil word is only replaced when it is the whole word (or the word plus a case ending):
# "தீ" (fire) inside "பூதீஸ்வர்ண" is NOT fire
_TA_CH = "\u0B80-\u0BFF"


def _replace_word(t: str, ta: str, en: str) -> str:
    tail = "" if len(ta) <= 3 else f"[{_TA_CH}]{{0,4}}"           # short words: exact word only
    return re.sub(f"(?<![{_TA_CH}]){re.escape(ta)}{tail}(?![{_TA_CH}])", " " + en + " ", t)


OLD_NAMES = {"grand mall": "grand square mall"}

ABBREV = {"sbi": "state bank of india", "iob": "indian overseas bank", "kvb": "karur vysya bank",
          "cub": "city union bank", "tmb": "tamilnad mercantile bank", "boi": "bank of india",
          "bpcl": "bharat petroleum", "iocl": "indian oil", "ioc": "indian oil", "hpcl": "hindustan petroleum",
          "gh": "government hospital"}


def expand_abbrev(t: str) -> str:
    return re.sub(r"\b(" + "|".join(ABBREV) + r")\b(\s+bank\b)?",
                  lambda m: ABBREV[m.group(1).lower()] + ("" if "bank" in ABBREV[m.group(1).lower()] else (m.group(2) or "")),
                  t, flags=re.I)


def caller_text(text: str) -> str:
    """Everything the engine should read: Tanglish, digits, corrections applied."""
    t = text or ""
    if _TA.search(t):
        for ta, en in _lexicon_map():
            if ta in t:
                t = _replace_word(t, ta, en)
        t = re.sub(r"[ \t]+", " ", t).strip()
    t = romanize(t)
    t = numbers_to_digits(t)
    # speech-to-text joins words ("grandmall", "phoenixmall"): split the place kind back off
    t = re.sub(r"\b([a-z]{4,})(mall|theatre|temple|hospital)\b", r"\1 \2", t, flags=re.I)
    # places people still call by their old name ("Grand Mall" Velachery is now "Grand Square" on the map)
    for old_name, new_name in OLD_NAMES.items():
        t = re.sub(r"\b" + old_name + r"\b", new_name, t, flags=re.I)
    return after_correction(t)          # "SBI" etc. are matched by the map's own initials; spelling them out
                                        # made "india" match Indian Oil as a second landmark
