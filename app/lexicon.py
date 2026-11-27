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
    "textile": ["textiles", "textile", "silks", "silk house", "dress shop", "clothes shop", "javuli kadai", "துணிக்கடை"],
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
             "ஆமா", "ஆமாம்", "சரி", "हाँ", "हां", "सही"]
NO_WORDS = ["no", "nope", "illa", "illai", "ille", "illey", "nahi", "nahin", "nai", "wrong",
            "thappu", "இல்ல", "இல்லை", "தப்பு", "नहीं", "गलत"]

EMERGENCY_WORDS = {
    "road accident": ["accident", "vibathu", "crash", "hit", "bike fell", "விபத்து", "एक्सीडेंट"],
    "chest pain / heart": ["chest pain", "nenju vali", "heart", "நெஞ்சு வலி", "सीने में दर्द"],
    "breathing problem": ["breathing", "moochu", "breath", "மூச்சு", "सांस"],
    "pregnancy / labour": ["pregnant", "delivery", "labour", "labor", "prasavam", "pain started",
                           "கர்ப்பிணி", "பிரசவம்", "प्रसव", "गर्भवती"],
    "unconscious / fainted": ["unconscious", "fainted", "mayakkam", "mayangi", "collapsed",
                              "மயக்கம்", "बेहोश"],
    "fire": ["fire", "thee", "தீ", "आग"],
    "bleeding / injury": ["bleeding", "blood", "ratham", "injury", "ரத்தம்", "खून"],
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
    "ennoda enga ange inge pakkam".split()
)

# known locality names for the demo zone (spoken area hint -> centre)
# ---- cities. Each call searches ONE city's landmarks: mixing cities made common names ("Indian Oil", "SBI",
# "Palace") collide across 300 km. The default city is SAYWHERE_CITY; a caller naming a Bengaluru area switches.
CITY_CENTRES = {"chennai": (12.9559, 80.1420), "bengaluru": (12.9634, 77.6158)}
CITY_WORDS = {
    "bengaluru": ["bengaluru", "bangalore", "bengalooru", "koramangala", "indiranagar", "indira nagar", "jayanagar",
                  "mg road", "brigade road", "residency road", "richmond road", "shivajinagar", "ulsoor", "halasuru",
                  "domlur", "ejipura", "btm layout", "hsr layout", "madiwala", "wilson garden", "lalbagh",
                  "cubbon park", "majestic", "basavanagudi", "frazer town", "cooke town", "commercial street"],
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
}
