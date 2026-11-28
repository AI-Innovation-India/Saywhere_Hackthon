"""Words Indian callers actually use: Tamil, Tanglish, Hindi/Hinglish, English.

Every list is lower-case. Tamil script and Devanagari are kept as-is.
Add words here as you hear new ones in testing - no code change needed.
"""

# category -> spoken words that mean it
CATEGORY_WORDS = {
    "temple": ["temple", "kovil", "koil", "kovul", "gudi", "mandir", "mandhir", "alayam",
               "கோவில்", "கோயில்", "ஆலயம்", "मंदिर"],
    "church": ["church", "chruch", "matha kovil", "csi", "சர்ச்", "மாதா கோவில்", "चर्च"],
    "mosque": ["mosque", "masjid", "pallivasal", "dargah", "பள்ளிவாசல்", "मस्जिद"],
    "fuel": ["petrol bunk", "petrol pump", "petrol", "bunk", "pump", "gas station",
             "பெட்ரோல் பங்க்", "பங்க்", "पेट्रोल पंप"],
    "school": ["school", "pallikoodam", "vidyalaya", "matric", "பள்ளிக்கூடம்", "பள்ளி", "स्कूल"],
    "college": ["college", "kalloori", "university", "கல்லூரி", "कॉलेज"],
    "hospital": ["hospital", "aspatri", "aspatal", "maruthuvamanai", "nursing home", "gh",
                 "மருத்துவமனை", "ஆஸ்பத்திரி", "अस्पताल"],
    "clinic": ["clinic", "dispensary", "கிளினிக்", "क्लिनिक"],
    "bank": ["bank", "atm", "பேங்க்", "बैंक"],
    "pharmacy": ["medical shop", "medicals", "medical", "pharmacy", "chemist", "மெடிக்கல்", "दवाखाना"],
    "bus_stop": ["bus stop", "busstop", "stop", "நிறுத்தம்", "பஸ் ஸ்டாப்", "बस स्टॉप"],
    "bus_station": ["bus stand", "bus terminus", "terminus", "depot", "பஸ் ஸ்டாண்ட்", "बस अड्डा"],
    "railway_station": ["railway station", "train station", "station", "rayil nilayam",
                        "ரயில் நிலையம்", "स्टेशन"],
    "police": ["police station", "police", "காவல் நிலையம்", "थाना"],
    "cinema": ["theatre", "theater", "cinema", "thiraiarangam", "தியேட்டர்", "सिनेमा"],
    "supermarket": ["supermarket", "super market", "stores", "mart"],
    "bakery": ["bakery", "bakes", "sweets", "பேக்கரி"],
    "post_office": ["post office", "தபால் நிலையம்", "डाकघर"],
    "jewellery": ["jewellery shop", "jewellery", "jewellers", "jewelry", "nagai kadai", "nagaikadai", "நகைக்கடை", "நகை கடை"],
    "textile": ["textiles", "textile", "silks", "silk", "silk house", "dress shop", "clothes shop", "javuli kadai", "துணிக்கடை"],
    "restaurant": ["restaurant", "hotel", "mess", "biryani", "unavagam", "உணவகம்", "ஹோட்டல்", "होटल"],
    "hall": ["kalyana mandapam", "thirumana mandapam", "marriage hall", "wedding hall", "mandapam", "mahal",
             "மண்டபம்", "மஹால்"],
    "shop": ["shop", "kadai", "கடை", "दुकान"],
    "park": ["park", "poonga", "பூங்கா", "पार्क"],
}

# words that are a *name* and also imply a category (deities, brands)
NAME_IMPLIES = {
    "murugan": "temple", "pillaiyar": "temple", "pillayar": "temple", "vinayagar": "temple",
    "ganesh": "temple", "ganapathi": "temple", "amman": "temple", "perumal": "temple",
    "anjaneya": "temple", "anjaneyar": "temple", "hanuman": "temple", "hanumar": "temple",
    "sivan": "temple", "shiva": "temple", "balaji": "temple", "mariamman": "temple",
    "முருகன்": "temple", "பிள்ளையார்": "temple", "விநாயகர்": "temple", "அம்மன்": "temple",
    "indian oil": "fuel", "ioc": "fuel", "hp": "fuel", "hindustan petroleum": "fuel",
    "bharat petroleum": "fuel", "bpcl": "fuel", "shell": "fuel",
    "apollo pharmacy": "pharmacy", "medplus": "pharmacy",
    "sbi": "bank", "hdfc": "bank", "icici": "bank", "canara": "bank", "indian bank": "bank",
    "pvr": "cinema", "saravana stores": "supermarket", "reliance": "supermarket",
}

# spatial relation words -> relation type
RELATION_WORDS = {
    "opposite": ["opposite", "oppo", "opp", "ethirla", "ethire", "edhire", "ethiril", "ethir",
                 "எதிர்ல", "எதிரில்", "எதிரே", "samne", "saamne", "सामने"],
    "next_to": ["next to", "beside", "adjacent", "aduthu", "aduthula", "bagal", "bagal mein",
                "அடுத்து", "बगल"],
    "near": ["near", "nearby", "pakkathula", "pakkathil", "pakkam", "kitta", "kitte", "kittae",
             "arugil", "arugile", "paas", "ke paas", "பக்கத்துல", "பக்கத்தில்", "அருகில்", "கிட்ட", "पास"],
    "behind": ["behind", "back side", "pinnadi", "pinnaadi", "pinnala", "peeche",
               "பின்னாடி", "பின்னால்", "पीछे"],
    "front": ["in front of", "front", "munnadi", "munnaadi", "aage", "முன்னாடி", "आगे"],
    "after": ["after", "thaandi", "thandi", "taandi", "ke baad", "தாண்டி", "बाद"],
    "corner": ["corner", "munai", "mona", "முனை", "कोने"],
}

# how far (metres) each relation usually means; used as the spread of a Gaussian
RELATION_SIGMA = {"opposite": 45, "next_to": 40, "front": 50, "corner": 60,
                  "near": 120, "behind": 100, "after": 150, None: 150}

YES_WORDS = ["yes", "ya", "yeah", "yep", "aama", "aamaa", "ama", "amam", "aam", "haan", "han",
             "ha", "haa", "sari", "seri", "correct", "right", "ok", "okay", "crt",
             "ஆமா", "ஆமாம்", "சரி", "हाँ", "हां", "सही",
             "es", "yess", "எஸ்", "யெஸ்", "एस", "येस"]     # "yes" written in Tamil / Hindi letters
NO_WORDS = ["no", "nope", "illa", "illai", "ille", "illey", "nahi", "nahin", "nai", "wrong",
            "thappu", "இல்ல", "இல்லை", "தப்பு", "नहीं", "गलत"]

EMERGENCY_WORDS = {
    "road accident": ["accident", "vibathu", "crash", "hit", "bike fell", "விபத்து", "एक्सीडेंट"],
    "chest pain / heart": ["chest pain", "nenju vali", "heart", "நெஞ்சு வலி", "सीने में दर्द", "सीने mein दर्द", "सेने mein दर्द", "sene mein dard", "sine mein dard", "chest pen", "चेस्ट पेन", "चिस पेन", "चेस पेन", "चीस्ट पेन", "चिस्ट पेन", "chis pen", "ches pen", "chis pain", "dil mein dard", "दिल mein दर्द", "heart attack", "हार्ट अटैक", "seene mein dard", "seene me dard", "chhati mein dard", "छाती mein दर्द", "छाती"],
    "breathing problem": ["breathing", "moochu", "breath", "மூச்சு", "सांस"],
    "pregnancy / labour": ["karpini", "karppini", "garppini", "கற்பிணி", "கர்பிணி", "pregnant", "pregnancy", "pregnent", "piregnansi", "pregnansi", "piregnant", "pregnend",
                           "delivery", "labour", "labor", "prasavam", "pain started", "water broke", "garbini",
                           "கர்ப்பிணி", "பிரசவம்", "प्रसव", "गर्भवती"],
    "unconscious / fainted": ["unconscious", "fainted", "mayakkam", "mayangi", "collapsed",
                              "மயக்கம்", "बेहोश"],
    "fire": ["fire", "thee", "தீ", "आग"],
    "bleeding / injury": ["bleeding", "blood", "ratham", "injury", "ரத்தம்", "खून"],
    # 28 Nov call: "எனக்கு ஸ்டொமக் பெயின் ... ஹாஸ்பிட்டலுக்கு போகணும்" was not recognised as an emergency
    "severe pain / illness": ["stomach pain", "stomach", "vayiru vali", "vayitru vali", "வயிறு வலி", "வயித்து வலி",
                              "pain", "vali", "fever", "kaichal", "காய்ச்சல்", "vomiting", "vomit", "fits", "seizure",
                              "valippu", "headache", "पेट में दर्द", "पेट mein दर्द", "pet mein dard", "पेट दर्द", "दर्द", "बुखार", "उल्टी"],
    "fall": ["fell", "fell down", "vizhundhu", "vizhunthutar", "விழுந்து", "गिर",
             "gir gaya", "gir gayi", "gir gaye", "gir pada", "gir padi", "vizhunthutaanga", "vizhunthutanga"],
}

# generic words to strip when comparing names ("Murugan Temple" -> "murugan")
GENERIC_NAME_WORDS = set(
    "temple kovil koil alayam church mosque masjid hospital clinic nursing home school college "
    "bank stop bus stand station medical medicals pharmacy theatre theater cinema supermarket "
    "bakery post office sri shri shree sree thiru arulmigu the and of near opposite petrol bunk pump petroleum ltd limited "
    "hospitals terminus stores clinic nursing "
    "shop stores hotel restaurant mess mahal mandapam hall park jewellery jewellers textiles silks".split()
)

# filler words never treated as a landmark name
STOPWORDS = set(
    "sree sri shri shree thiru arulmigu "            # honorifics are part of a name, never a landmark on their own
    # everyday words that fuzzy-match shop names ("place" -> "Cake Palace") in a big map
    "place places palace spot location area side corner way thing something somewhere anything nothing "
    "home house trees tree field fields only just know "       # NOT road/street/main/cross: "MG Road" is a name
    "think going coming came went come help please fast quick hurry hello sir madam anna akka "
    "accident someone somebody people person man woman lady boy girl child father mother brother sister "
    "bike car lorry truck "  # vehicles in the story (NOT bus/auto: "bus stop", "auto stand")
    "i am we are is the a an my our in at on to of and near opposite here there now please "
    "help come quickly fast sir madam anna akka amma appa thatha paati one that this it "
    "irukom irukken iruken irukkom irukkanga iruku inga anga oru romba seekiram vaanga "
    "hai hain mein yahan wahan jaldi bhaiya ji ka ki ke ko se aur hum main "
    # Tanglish as Tamil-script speech-to-text comes out after app/translit.py
    "sikkiram vanga nan naan irukku irukken iruken periya chinna big small peru theriyala "
    "ennoda enga ange inge pakkam "
    # spoken fillers ("landmark vanthu pathinganna Velachery Chennai Silks", 28 Nov call)
    "pathinganna paathinganna pathingana paathingana pathinga vanthu vandhu landmark land lend mark "
    "ana aana aanaa illaiya illaya intha indha antha andha angathan inga "
    "du tu "
    # a helper prompting the caller ("location sollu di", 28 Nov) and words around a name
    "sollu solu sollunga di da location logeshan lokeshan loceshan theliva clearly".split()   # "நியர் டு" = "near to" (Sarvam): "du" is not part of a shop name
)
# words that are part of many names but never a landmark ON THEIR OWN ("Electronic City" -> "UB City").
# Kept out of STOPWORDS so "UB City mall" still reads as one name.
# Same for city names: "Bangalore" -> "Bangalore Educational Society", "Chennai" -> "Chennai Airport" (28 Nov test).
ALONE_NEVER = set("city town layout phase sector stage nagar colony bangalore bengaluru bengalooru chennai madras".split()
)

# known locality names for the demo zone (spoken area hint -> centre)
# ---- cities. Each call searches ONE city's landmarks: mixing cities made common names ("Indian Oil", "SBI",
# "Palace") collide across 300 km. The default city is SAYWHERE_CITY; a caller naming a Bengaluru area switches.
# Big areas: a place this far from the area centre still counts as "in" it (default 3 km search, 4 km max).
# "Whitefield Phoenix Marketcity": the mall is 6.5 km from Whitefield's centre point
AREA_RADIUS_M = {"whitefield": 7000, "electronic city": 5000, "hosur road": 6000, "sarjapur road": 6000,
                 "kr puram": 5000, "yelahanka": 5000, "marathahalli": 4500, "bellandur": 4500}

# how an area is SAID back (spelling variants share one name)
AREA_DISPLAY = {"velacheri": "Velachery", "chrompet": "Chromepet", "vijaya nagar": "Vijayanagar",
                "electronics city": "Electronic City", "e city": "Electronic City", "bangalore": "Bengaluru",
                "mayilappur": "Mylapore", "mailapur": "Mylapore", "sozhinganallur": "Sholinganallur",
                "solinganallur": "Sholinganallur", "thambaram": "Tambaram", "tnagar": "T Nagar", "annanagar": "Anna Nagar",
                "halasuru": "Ulsoor", "rr nagar": "Rajarajeshwari Nagar", "thiruvallikeni": "Triplicane", "ezhumbur": "Egmore"}


def area_name(a: str) -> str:
    return AREA_DISPLAY.get(a, a.title())


CITY_CENTRES = {"chennai": (12.9559, 80.1420), "bengaluru": (12.9634, 77.6158)}
# Language SayWhere GREETS in, per city (before the caller speaks; it then follows the caller's language).
# Bengaluru greets in English: Kannada replies are not built yet.
CITY_LANG = {"chennai": "ta", "bengaluru": "en"}
CITY_WORDS = {
    "bengaluru": ["bengaluru", "bangalore", "bengalooru", "koramangala", "indiranagar", "indira nagar", "jayanagar",
                  "mg road", "brigade road", "residency road", "richmond road", "shivajinagar", "ulsoor", "halasuru",
                  "domlur", "ejipura", "btm layout", "hsr layout", "madiwala", "wilson garden", "lalbagh",
                  "cubbon park", "majestic", "basavanagudi", "frazer town", "cooke town", "commercial street",
                  "electronic city", "electronics city", "whitefield", "hebbal", "yelahanka", "marathahalli",
                  "jp nagar", "bellandur", "silk board", "banashankari", "rajajinagar", "malleshwaram",
                  "yeshwanthpur", "kr puram", "kengeri", "hosur road", "sarjapur road", "bommanahalli", "hennur"],
    "chennai": ["chennai", "madras", "chromepet", "chrompet", "pallavaram", "pammal", "velachery", "guindy",
                "tambaram", "hasthinapuram", "chitlapakkam", "adyar", "t nagar", "gst road"],
}


def city_of(lat: float, lon: float) -> str:
    return "bengaluru" if lon < 78.5 else "chennai"


AREAS = {
    "pallavaram": (12.9675, 80.1491), "chromepet": (12.9516, 80.1411),
    "chrompet": (12.9516, 80.1411), "pammal": (12.9745, 80.1340),
    "hasthinapuram": (12.9405, 80.1500), "nehru nagar": (12.9426, 80.1403),
    "krishna nagar": (12.9729, 80.1383), "trisulam": (12.9800, 80.1630),
    "radha nagar": (12.9520, 80.1438), "zameen pallavaram": (12.9600, 80.1430),
    "airport": (12.9855, 80.1640), "chennai airport": (12.9855, 80.1640), "chitlapakkam": (12.9370, 80.1380),
    "velachery": (12.9791, 80.2185), "velacheri": (12.9791, 80.2185),
    "vijayanagar": (12.9756, 80.2210), "vijaya nagar": (12.9756, 80.2210),
    "guindy": (13.0067, 80.2206), "adyar": (13.0012, 80.2565), "t nagar": (13.0418, 80.2341),
    "bengaluru": (12.9716, 77.5946), "bangalore": (12.9716, 77.5946),
    "koramangala": (12.9352, 77.6245), "indiranagar": (12.9784, 77.6408),
    "mg road": (12.9756, 77.6066), "jayanagar": (12.9308, 77.5838),
    # Bengaluru areas OUTSIDE our landmark data (central only): recognised so we never guess a central place,
    # and so the caller is asked for a road/landmark there instead
    "electronic city": (12.8452, 77.6602), "electronics city": (12.8452, 77.6602), "e city": (12.8452, 77.6602),
    "whitefield": (12.9698, 77.7500), "hebbal": (13.0358, 77.5970), "yelahanka": (13.1007, 77.5963),
    "marathahalli": (12.9569, 77.7011), "hsr layout": (12.9116, 77.6474), "btm layout": (12.9166, 77.6101),
    "jp nagar": (12.9063, 77.5857), "bellandur": (12.9304, 77.6784), "silk board": (12.9177, 77.6238),
    "banashankari": (12.9255, 77.5468), "rajajinagar": (12.9910, 77.5525), "malleshwaram": (13.0031, 77.5643),
    "yeshwanthpur": (13.0285, 77.5409), "kr puram": (13.0076, 77.6950), "kengeri": (12.9081, 77.4827),
    "majestic": (12.9767, 77.5713), "hosur road": (12.8900, 77.6400), "sarjapur road": (12.9100, 77.6850),
    "bommanahalli": (12.9030, 77.6240), "hennur": (13.0390, 77.6380), "basavanagudi": (12.9422, 77.5760),
}
# 28 Nov: big areas callers name first (Anna Nagar, Mylapore, Tambaram...). Position = median of the places on our
# map named after the area (post office, bus stop, station...), only where those places sit close together.
_AREAS_BEFORE = set(AREAS)
AREAS.update({
    "anna nagar": (13.0851, 80.2076),
    "mylapore": (13.0355, 80.2691),
    "tambaram": (12.9271, 80.1188),
    "porur": (13.0354, 80.1584),
    "kodambakkam": (13.0519, 80.23),
    "vadapalani": (13.0499, 80.2121),
    "ashok nagar": (13.0316, 80.2114),
    "k k nagar": (13.0378, 80.2039),
    "nungambakkam": (13.0601, 80.2428),
    "egmore": (13.0739, 80.2619),
    "royapettah": (13.0542, 80.2642),
    "triplicane": (13.061, 80.2736),
    "besant nagar": (12.9995, 80.2658),
    "thiruvanmiyur": (12.9858, 80.2594),
    "perungudi": (12.9693, 80.2471),
    "sholinganallur": (12.901, 80.2277),
    "medavakkam": (12.9198, 80.1879),
    "madipakkam": (12.9629, 80.19),
    "nanganallur": (12.985, 80.1885),
    "alandur": (13.0031, 80.202),
    "saidapet": (13.0233, 80.2237),
    "virugambakkam": (13.0491, 80.1945),
    "ambattur": (13.1167, 80.1513),
    "avadi": (13.1178, 80.1018),
    "kilpauk": (13.0785, 80.2432),
    "perambur": (13.1084, 80.2444),
    "villivakkam": (13.1054, 80.2088),
    "madhavaram": (13.1461, 80.2358),
    "tondiarpet": (13.1245, 80.2876),
    "washermanpet": (13.1087, 80.281),
    "selaiyur": (12.9232, 80.1398),
    "vandalur": (12.8801, 80.0814),
    "koyambedu": (13.0696, 80.1989),
    "mogappair": (13.0824, 80.1705),
    "thirumangalam": (13.0857, 80.1988),
    "teynampet": (13.0408, 80.2485),
    "alwarpet": (13.0384, 80.2579),
    "mandaveli": (13.0281, 80.2661),
    "poonamallee": (13.0502, 80.0972),
    "ramapuram": (13.0318, 80.179),
    "manapakkam": (13.0158, 80.1746),
    "puzhuthivakkam": (12.9735, 80.2036),
    "adambakkam": (12.9894, 80.202),
    "kotturpuram": (13.0236, 80.2449),
    "ayanavaram": (13.0986, 80.2385),
    "chetpet": (13.0715, 80.2429),
    "rt nagar": (13.0235, 77.5938),
    "frazer town": (13.0009, 77.6128),
    "shivajinagar": (12.9856, 77.6031),
    "ulsoor": (12.9781, 77.6289),
    "banaswadi": (13.0133, 77.6478),
    "kalyan nagar": (13.0265, 77.6378),
    "ramamurthy nagar": (13.01, 77.6675),
    "rajarajeshwari nagar": (12.9215, 77.5201),
    "madiwala": (12.9217, 77.6176),
    "wilson garden": (12.9484, 77.5961),
    "shanthinagar": (12.954, 77.6004),
    "richmond town": (12.9638, 77.6029),
    "cox town": (12.9965, 77.6216),
    "sadashivanagar": (13.0108, 77.5761),
    "mathikere": (13.0352, 77.5568),
    "peenya": (13.0287, 77.5222),
    "jalahalli": (13.044, 77.532),
    "vidyaranyapura": (13.076, 77.5567),
    "hulimavu": (12.8777, 77.6005),
    "begur": (12.8737, 77.6263),
    "konanakunte": (12.8874, 77.5664),
    "uttarahalli": (12.9057, 77.5433),
    "nagarbhavi": (12.9608, 77.512),
    "mahadevapura": (12.9924, 77.6901),
    "kundalahalli": (12.9616, 77.7156),
    "hoodi": (12.9926, 77.7167),
    "kadugodi": (12.9957, 77.7579),
    "varthur": (12.9379, 77.7468),
    "ejipura": (12.9392, 77.6318),
    "vivek nagar": (12.9519, 77.6227),
    "austin town": (12.9572, 77.6154),
    "kk nagar": (13.0378, 80.2039),
    "annanagar": (13.0851, 80.2076),
    "rr nagar": (12.9215, 77.5201),
    "thiruvallikeni": (13.061, 80.2736),
    "mylapur": (13.0355, 80.2691),
    "nungambakam": (13.0601, 80.2428),
    "sholinganalur": (12.901, 80.2277),
    "madipakam": (12.9629, 80.19),
    "kodambakam": (13.0519, 80.23),
    "vadapalni": (13.0499, 80.2121),
    "ezhumbur": (13.0739, 80.2619),
    "mayilappur": (13.0355, 80.2691), "mailapur": (13.0355, 80.2691), "sozhinganallur": (12.901, 80.2277),
    "solinganallur": (12.901, 80.2277), "thambaram": (12.9271, 80.1188),
})

# matched only when said exactly (or a listed spelling): fuzzy matching 80+ more names caused false hits
# ("chettiad" -> Chetpet, a 16 km wrong pin in the benchmark)
EXACT_ONLY_AREAS = set(AREAS) - _AREAS_BEFORE

# every area we know also tells us the city (28 Nov: "Mylapore", "Anna Nagar" must switch the map to Chennai)
for _a, (_la, _lo) in list(AREAS.items()):
    _c = "chennai" if _lo > 79.0 else "bengaluru"
    # "Vijayanagar", "Nehru Nagar", "Gandhi Nagar" exist in BOTH cities: such names never switch the city
    if _a not in CITY_WORDS[_c] and len(_a) >= 5 and _a not in ("airport", "chennai airport") \
            and not __import__("re").search(r"(nagar|nagara|colony|layout|puram|town|garden|block)$", _a):
        CITY_WORDS[_c].append(_a)

