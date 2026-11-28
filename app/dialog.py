"""Call flow: listen -> locate -> read back -> yes/no -> confirm (or ask one more question).

Replies come back in the caller's language (Tamil / Hindi / English).
"""
from __future__ import annotations

import os
import random
import re
import time
import uuid

from rapidfuzz import fuzz
from dataclasses import dataclass, field

from .extract import Extraction, detect_yes_no, extract
from .translit import caller_text
from .lexicon import CITY_WORDS
from .locate import Gazetteer, discriminating_question, haversine, locate

REL = {
    "en": {"opposite": "opposite", "near": "near", "next_to": "next to", "behind": "behind",
           "front": "in front of", "after": "just after", "corner": "at the corner of", "on": "on", None: "near"},
    "ta": {"opposite": "எதிரில்", "near": "பக்கத்தில்", "next_to": "அடுத்து", "behind": "பின்னால்",
           "front": "முன்னால்", "after": "தாண்டி", "corner": "முனையில்", "on": "ல", None: "பக்கத்தில்"},
    "hi": {"opposite": "के सामने", "near": "के पास", "next_to": "के बगल में", "behind": "के पीछे",
           "front": "के आगे", "after": "के बाद", "corner": "के कोने पर", "on": "पर", None: "के पास"},
}
CAT_WORD = {
    "en": {"temple": "temple", "church": "church", "mosque": "mosque", "fuel": "petrol bunk",
           "school": "school", "college": "college", "hospital": "hospital", "clinic": "clinic",
           "bank": "bank", "pharmacy": "medical shop", "bus_stop": "bus stop",
           "bus_station": "bus stand", "railway_station": "railway station", "police": "police station",
           "cinema": "theatre", "supermarket": "supermarket", "bakery": "bakery", "post_office": "post office"},
    "ta": {"temple": "கோவில்", "church": "சர்ச்", "mosque": "பள்ளிவாசல்", "fuel": "பெட்ரோல் பங்க்",
           "school": "ஸ்கூல்", "college": "காலேஜ்", "hospital": "ஆஸ்பத்திரி", "clinic": "கிளினிக்",
           "bank": "பேங்க்", "pharmacy": "மெடிக்கல் ஷாப்", "bus_stop": "பஸ் ஸ்டாப்",
           "bus_station": "பஸ் ஸ்டாண்ட்", "railway_station": "ரயில் நிலையம்", "police": "போலீஸ் ஸ்டேஷன்",
           "cinema": "தியேட்டர்", "supermarket": "சூப்பர் மார்க்கெட்", "bakery": "பேக்கரி",
           "post_office": "போஸ்ட் ஆபீஸ்"},
    "hi": {"temple": "मंदिर", "church": "चर्च", "mosque": "मस्जिद", "fuel": "पेट्रोल पंप",
           "school": "स्कूल", "college": "कॉलेज", "hospital": "अस्पताल", "clinic": "क्लिनिक",
           "bank": "बैंक", "pharmacy": "मेडिकल स्टोर", "bus_stop": "बस स्टॉप", "bus_station": "बस अड्डा",
           "railway_station": "रेलवे स्टेशन", "police": "पुलिस स्टेशन", "cinema": "सिनेमा हॉल",
           "supermarket": "सुपरमार्केट", "bakery": "बेकरी", "post_office": "डाकघर"},
}
SAY = {
    # No address needed: the caller describes what they SEE. That is the whole idea, so the first line asks for it.
    # Opens like a real emergency line; the next lines ask what happened and what the caller can SEE (no address)
    "greet": {"en": "SayWhere emergency line, AI assistant speaking. How can I help you?",
              "ta": "SayWhere அவசர உதவி, AI உதவியாளர் பேசுறேன். சொல்லுங்க, என்ன உதவி வேணும்?",
              "hi": "SayWhere आपातकालीन सेवा, AI सहायक बोल रही हूँ। बताइए, मैं आपकी क्या मदद करूँ?"},
    # caller said nothing usable yet ("hello", "I need help"): ask both things a dispatcher needs
    "what_where": {"en": "Tell me what happened, and what you can see around you: a shop, temple or bus stop.",
                   "ta": "என்ன ஆச்சு? உங்களைச் சுத்தி என்ன தெரியுது: கடை, கோவில், பஸ் ஸ்டாப்?",
                   "hi": "बताइए क्या हुआ, और आपके आसपास क्या दिख रहा है: दुकान, मंदिर या बस स्टॉप?"},
    "which_one": {"en": "Which {cat}? Tell me its name, or the name of a shop right next to it.",
                  "ta": "எந்த {cat}? அதோட பேரு, இல்லன்னா பக்கத்துல இருக்குற கடை பேரு சொல்லுங்க.",
                  "hi": "कौन सा {cat}? उसका नाम बताइए, या उसके पास की किसी दुकान का नाम।"},
    "same_name": {"en": "There is more than one {name} there. What is right next to it? A shop, temple or bus stop?",
                  "ta": "அங்க ஒண்ணுக்கு மேல {name} இருக்கு. அதுக்கு பக்கத்துல என்ன இருக்கு? கடை, கோவில், பஸ் ஸ்டாப்?",
                  "hi": "वहाँ एक से ज़्यादा {name} हैं। उसके ठीक पास क्या है? दुकान, मंदिर या बस स्टॉप?"},
    "which_area": {"en": "Which {name}: the one in {a1}, or the one in {a2}?",
                   "ta": "எந்த {name}? {a1}ல இருக்குறதா, {a2}ல இருக்குறதா?",
                   "hi": "कौन सा {name}? {a1} वाला या {a2} वाला?"},
    "which_closer": {"en": "{a} and {b} are a little apart. Are you closer to {a}, or to {b}?",
                     "ta": "{a}, {b} ரெண்டும் கொஞ்சம் தள்ளி இருக்கு. நீங்க {a} பக்கமா, {b} பக்கமா?",
                     "hi": "{a} और {b} थोड़ी दूरी पर हैं। आप {a} के पास हैं, या {b} के पास?"},
    "rural_no": {"en": "Okay, not that one. What else can you see: another petrol bunk, a kilometre stone, a bridge or a toll?",
                 "ta": "சரி, அது இல்ல. வேற என்ன தெரியுது? இன்னொரு பெட்ரோல் பங்க், கிலோமீட்டர் கல், பாலம், டோல்?",
                 "hi": "ठीक है, वो नहीं। और क्या दिख रहा है? दूसरा पेट्रोल पंप, किलोमीटर पत्थर, पुल या टोल?"},
    "area_need_landmark": {"en": "Okay, {area}. Which shop, temple or bus stop is right next to you?",
                           "ta": "சரி, {area}. உங்க பக்கத்துல எந்த கடை, கோவில், பஸ் ஸ்டாப் இருக்கு?",
                           "hi": "ठीक है, {area}। आपके ठीक पास कौन सी दुकान, मंदिर या बस स्टॉप है?"},
    "area_handoff": {"en": "The ambulance is heading to {area}. I am connecting you to an operator now to get the exact spot. Please stay on the line.",
                     "ta": "ஆம்புலன்ஸ் {area} பக்கம் வந்துட்டு இருக்கு. சரியான இடம் கேட்க இப்போ ஒரு ஆபரேட்டர்கிட்ட இணைக்கிறேன். லைன்ல இருங்க.",
                     "hi": "एम्बुलेंस {area} की ओर आ रही है। सही जगह के लिए मैं आपको अभी ऑपरेटर से जोड़ रही हूँ। लाइन पर रहिए।"},
    "need_landmark": {"en": "Tell me any shop, temple or bus stop you can see.",
                      "ta": "பக்கத்துல ஏதாவது கடை, கோவில், பஸ் ஸ்டாப் தெரியுதா? சொல்லுங்க.",
                      "hi": "आसपास कोई दुकान, मंदिर या बस स्टॉप दिख रहा है? बताइए।"},
    "readback": {"en": "You are {loc}. Correct?", "ta": "நீங்க {loc} இருக்கீங்க. சரியா?",
                 "hi": "आप {loc} हैं। सही है?"},
    "confirmed": {"en": "Thank you. Your location is confirmed and is being sent to the ambulance. Please stay on the line.",
                  "ta": "நன்றி. உங்க இடம் உறுதியாச்சு, ஆம்புலன்ஸுக்கு அனுப்பறோம். லைன்ல இருங்க.",
                  "hi": "धन्यवाद। आपकी जगह पक्की हो गई है और एम्बुलेंस को भेजी जा रही है। लाइन पर रहिए।"},
    "what_else": {"en": "Okay. What else do you see near you? A shop, a bus stop, a school?",
                  "ta": "சரி. உங்க பக்கத்துல வேற என்ன தெரியுது? கடை, பஸ் ஸ்டாப், ஸ்கூல்?",
                  "hi": "ठीक है। आसपास और क्या दिख रहा है? दुकान, बस स्टॉप, स्कूल?"},
    "disc": {"en": "Is there a {cat} near you?", "ta": "உங்க பக்கத்துல {cat} இருக்கா?",
             "hi": "क्या आपके पास कोई {cat} है?"},
    "say_yes_no_q": {"en": "Just yes or no, please. You are {loc}. Correct?",
                     "ta": "ஆமா இல்லைன்னு மட்டும் சொல்லுங்க. நீங்க {loc} இருக்கீங்க. சரியா?",
                     "hi": "बस हाँ या ना बोलिए। आप {loc} हैं। सही है?"},
    "say_yes_no": {"en": "Please say yes or no.", "ta": "ஆமா அல்லது இல்லைன்னு சொல்லுங்க.",
                   "hi": "कृपया हाँ या ना बोलिए।"},
    "repeat": {"en": "Sorry, I didn't catch that clearly. Please say it again.",
               "ta": "மன்னிக்கவும், சரியா கேக்கல. இன்னொரு தடவை சொல்லுங்க.",
               "hi": "माफ़ कीजिए, साफ़ सुनाई नहीं दिया। कृपया दोबारा बोलिए।"},
    "handoff": {"en": "I'm connecting you to an operator now. They can see everything you told me. Please stay on the line.",
                "ta": "இப்போ உங்களை ஆபரேட்டர்கிட்ட இணைக்கிறேன். நீங்க சொன்னது எல்லாம் அவங்களுக்கு தெரியும். லைன்ல இருங்க.",
                "hi": "मैं आपको अभी ऑपरेटर से जोड़ रही हूँ। आपने जो बताया वह सब उन्हें दिख रहा है। लाइन पर रहिए।"},
    "readback_w": {"en": "The person who needs help is {loc}. Correct?",
                   "ta": "உதவி தேவைப்படுறவர் {loc} இருக்காரு. சரியா?",
                   "hi": "जिन्हें मदद चाहिए वो {loc} हैं। सही है?"},
    # after the pin is confirmed the ambulance is already moving; two quick questions for the crew
    "confirmed_ask_what": {"en": "Thank you, the ambulance is on its way to you. What happened to the patient?",
                           "ta": "நன்றி, ஆம்புலன்ஸ் உங்க கிட்ட வந்துட்டு இருக்கு. அவங்களுக்கு என்ன ஆச்சு?",
                           "hi": "धन्यवाद, एम्बुलेंस आपकी ओर आ रही है। मरीज़ को क्या हुआ है?"},
    "confirmed_ask_breath": {"en": "Thank you, the ambulance is on its way to you. Is the person awake and breathing?",
                             "ta": "நன்றி, ஆம்புலன்ஸ் உங்க கிட்ட வந்துட்டு இருக்கு. அவங்க கண்ணு முழிச்சு, மூச்சு விடுறாங்களா?",
                             "hi": "धन्यवाद, एम्बुलेंस आपकी ओर आ रही है। क्या वह व्यक्ति होश में है और साँस ले रहा है?"},
    "ask_breath": {"en": "Okay. Is the person awake and breathing?",
                   "ta": "சரி. அவங்க கண்ணு முழிச்சு, மூச்சு விடுறாங்களா?",
                   "hi": "ठीक है। क्या वह व्यक्ति होश में है और साँस ले रहा है?"},
    "triage_done": {"en": "Thank you. The ambulance crew has these details. Stay with the patient and keep the phone with you.",
                    "ta": "நன்றி. ஆம்புலன்ஸ் குழுவுக்கு இந்த விவரம் போயிடுச்சு. அவங்க பக்கத்துலயே இருங்க, போனை கையில வெச்சுக்கோங்க.",
                    "hi": "धन्यवाद। एम्बुलेंस टीम को ये जानकारी मिल गई है। मरीज़ के पास रहिए और फ़ोन अपने पास रखिए।"},
    "handoff_cpr": {"en": "Stay on the line. I am connecting you to an operator now, who will tell you what to do until the ambulance arrives.",
                    "ta": "லைன்ல இருங்க. ஆம்புலன்ஸ் வர்ற வரைக்கும் என்ன செய்யணும்னு சொல்ல ஒரு ஆபரேட்டர்கிட்ட இணைக்கிறேன்.",
                    "hi": "लाइन पर रहिए। मैं आपको ऑपरेटर से जोड़ रही हूँ, जो एम्बुलेंस आने तक बताएँगे कि क्या करना है।"},
    "confirmed_w": {"en": "Thank you. The ambulance is going to that spot. If it is safe, please go back or ask someone there to stay with the person.",
                    "ta": "நன்றி. ஆம்புலன்ஸ் அந்த இடத்துக்கு போகுது. பாதுகாப்பா இருந்தா, திரும்பி போங்க அல்லது அங்க யாரையாவது அவர் கூட இருக்க சொல்லுங்க.",
                    "hi": "धन्यवाद। एम्बुलेंस उस जगह जा रही है। सुरक्षित हो तो वापस जाइए या वहाँ किसी को उनके साथ रुकने को कहिए।"},
    "confirmed_dup": {"en": "Thank you. An ambulance is already on its way to that place (reported {mins} min ago). Stay near the patient if it is safe, or dial again if you need another ambulance.",
                      "ta": "நன்றி. அந்த இடத்துக்கு ஏற்கனவே ஆம்புலன்ஸ் போயிட்டிருக்கு ({mins} நிமிஷம் முன்னாடி இன்னொருத்தர் சொன்னாங்க). பாதுகாப்பா இருந்தா அவங்க பக்கத்துலயே இருங்க; தேவைப்பட்டா மறுபடியும் கால் பண்ணுங்க.",
                      "hi": "धन्यवाद। उस जगह के लिए एम्बुलेंस पहले से निकल चुकी है ({mins} मिनट पहले किसी और ने बताया था)। सुरक्षित हो तो मरीज़ के पास रहिए; ज़रूरत पड़े तो फिर कॉल करें।"},
    "disc_w": {"en": "Was there a {cat} near that spot?", "ta": "அந்த இடத்துக்கு பக்கத்துல {cat} இருந்துச்சா?",
               "hi": "क्या उस जगह के पास कोई {cat} था?"},
    "rural": {"en": "Which village or town is nearest? And what number is on the last kilometre stone you saw?",
              "ta": "பக்கத்துல எந்த ஊர்? கடைசியா பார்த்த கிலோமீட்டர் கல்லுல என்ன நம்பர் இருந்துச்சு?",
              "hi": "सबसे पास कौन सा गाँव या शहर है? आखिरी किलोमीटर पत्थर पर कौन सा नंबर था?"},
    "readback_r": {"en": "You are {loc}. Correct?", "ta": "நீங்க {loc} இருக்கீங்க. சரியா?",
                   "hi": "आप {loc} हैं। सही है?"},
    "readback_r_weak": {"en": "My best guess: you are {loc}, within about {km} kilometres. The ambulance is starting that way. Is that right?",
                        "ta": "என் கணிப்பு: நீங்க {loc}, சுமார் {km} கிலோமீட்டருக்குள்ள இருக்கீங்க. ஆம்புலன்ஸ் அந்த பக்கம் கிளம்புது. சரியா?",
                        "hi": "मेरा अनुमान: आप {loc} हैं, लगभग {km} किलोमीटर के अंदर। एम्बुलेंस उस तरफ़ निकल रही है। सही है?"},
    "readback_area": {"en": "You are somewhere in the {loc} area. Correct?",
                      "ta": "நீங்க {loc} பகுதியில இருக்கீங்க. சரியா?", "hi": "आप {loc} इलाके में हैं। सही है?"},
    "rural_road": {"en": "Which road are you on, and which town are you going towards?",
                   "ta": "நீங்க எந்த ரோட்டுல இருக்கீங்க? எந்த ஊருக்கு போயிட்டிருக்கீங்க?",
                   "hi": "आप किस सड़क पर हैं, और किस शहर की तरफ़ जा रहे हैं?"},
    "rural_trip": {"en": "Which town did you pass last, how many minutes ago, and are you on a bike, car or bus?",
                   "ta": "கடைசியா எந்த ஊரை தாண்டினீங்க? எத்தனை நிமிஷம் ஆச்சு? பைக்கா, காரா, பஸ்ஸா?",
                   "hi": "आखिरी कौन सा शहर पार किया, कितने मिनट पहले, और बाइक, कार या बस में हैं?"},
    "rural_stone_again": {"en": "I could not catch the town name on the stone. Please read it again, slowly, letter by letter if you can.",
                          "ta": "கல்லுல இருக்குற ஊர் பேரு சரியா கேக்கல. மெதுவா இன்னொரு தடவை படிங்க.",
                          "hi": "पत्थर पर लिखा शहर का नाम साफ़ नहीं सुना। धीरे से एक बार फिर पढ़िए।"},
    "rural_dest_again": {"en": "Which town are you going towards? I did not catch the name. Please say it again, slowly.",
                         "ta": "எந்த ஊருக்கு போறீங்க? பேரு சரியா கேக்கல. மெதுவா இன்னொரு தடவை சொல்லுங்க.",
                         "hi": "आप किस शहर की तरफ़ जा रहे हैं? नाम साफ़ नहीं सुना। धीरे से फिर बताइए।"},
    "rural_feature": {"en": "Look around. Is there a kilometre stone, petrol bunk, bridge, toll or railway gate? If there is a stone, read me the town name and number.",
                      "ta": "சுத்தி பாருங்க. கிலோமீட்டர் கல், பெட்ரோல் பங்க், பாலம், டோல், ரயில்வே கேட் ஏதாவது இருக்கா? கல் இருந்தா ஊர் பேரும் நம்பரும் சொல்லுங்க.",
                      "hi": "आसपास देखिए। किलोमीटर पत्थर, पेट्रोल पंप, पुल, टोल या रेलवे फाटक है? पत्थर हो तो शहर का नाम और नंबर बताइए।"},
    "rural_link": {"en": "If you have a smartphone, I am sending you an SMS link now. Tap it to share your exact location. Stay on the line.",
                   "ta": "ஸ்மார்ட்போன் இருந்தா, இப்போ SMS லிங்க் அனுப்பறேன். அதை தொட்டா உங்க இடம் தெரியும். லைன்ல இருங்க.",
                   "hi": "स्मार्टफ़ोन हो तो मैं अभी SMS लिंक भेज रही हूँ। उसे दबाइए, आपकी जगह पता चल जाएगी। लाइन पर रहिए।"},
    "rural_conflict": {"en": "Your {a} and your {b} don't match. They are {km} kilometres apart. Please read the kilometre stone again, and tell me the last town you passed.",
                       "ta": "நீங்க சொன்ன {a}, {b} ரெண்டும் ஒத்துப்போகல, {km} கிலோமீட்டர் வித்தியாசம். கிலோமீட்டர் கல்லை மறுபடி படிங்க, கடைசியா தாண்டின ஊர் எது?",
                       "hi": "आपका {a} और {b} मेल नहीं खा रहे, {km} किलोमीटर का फ़र्क है। किलोमीटर पत्थर फिर से पढ़िए, और आखिरी शहर कौन सा था?"},
    "i_am_ai": {"en": "Yes, I am an AI assistant. It helps me send the ambulance faster. Say operator any time to talk to a person. Now tell me, where are you?",
                "ta": "ஆமா, நான் AI உதவியாளர். இதனால ஆம்புலன்ஸை சீக்கிரம் அனுப்ப முடியும். எப்போ வேணும்னாலும் ஆபரேட்டர்னு சொன்னா ஆள் கிட்ட பேசலாம். இப்போ சொல்லுங்க, நீங்க எங்க இருக்கீங்க?",
                "hi": "जी हाँ, मैं AI सहायक हूँ। इससे एम्बुलेंस जल्दी भेज पाती हूँ। कभी भी ऑपरेटर बोलिए, किसी इंसान से बात हो जाएगी। अब बताइए, आप कहाँ हैं?"},
    # street addresses (home emergencies)
    "street_long": {"en": "{street} is a long road. Which shop, bus stop or temple is nearest to you on it?",
                    "ta": "{street} நீளமான ரோடு. அதுல உங்களுக்கு பக்கத்துல எந்த கடை, பஸ் ஸ்டாப் அல்லது கோவில் இருக்கு?",
                    "hi": "{street} लंबी सड़क है। उस पर आपके सबसे पास कौन सी दुकान, बस स्टॉप या मंदिर है?"},
    "street_which": {"en": "There is more than one {street} there. Which nagar or colony, or which shop is near your house?",
                     "ta": "அங்க ஒண்ணுக்கு மேல {street} இருக்கு. எந்த நகர் அல்லது காலனி? இல்லன்னா வீட்டு பக்கத்துல என்ன கடை இருக்கு?",
                     "hi": "वहाँ एक से ज़्यादा {street} हैं। कौन सा नगर या कॉलोनी, या घर के पास कौन सी दुकान है?"},
    "street_area": {"en": "Which area is {street} in?",
                    "ta": "{street} எந்த ஏரியால இருக்கு?",
                    "hi": "{street} किस इलाके में है?"},
    "street_unknown": {"en": "I can't find {street} on my map. Tell me a shop, temple or bus stop near your house.",
                       "ta": "{street} என் வரைபடத்துல இல்ல. உங்க வீட்டு பக்கத்துல இருக்குற ஒரு கடை, கோவில் அல்லது பஸ் ஸ்டாப் சொல்லுங்க.",
                       "hi": "{street} मेरे नक्शे में नहीं है। घर के पास कोई दुकान, मंदिर या बस स्टॉप बताइए।"},
    # the caller is the patient ("எனக்கு வயிறு வலி"): ask about THEM, and what helps the crew get in
    "confirmed_ask_self": {"en": "Thank you, the ambulance is on its way to you. Can you breathe normally?",
                           "ta": "நன்றி, ஆம்புலன்ஸ் உங்க கிட்ட வந்துட்டு இருக்கு. உங்களால சாதாரணமா மூச்சு விட முடியுதா?",
                           "hi": "धन्यवाद, एम्बुलेंस आपकी ओर आ रही है। क्या आप ठीक से साँस ले पा रहे हैं?"},
    "triage_done_self": {"en": "Thank you. The ambulance crew has these details. If you can, unlock the door, sit or lie down, and keep the phone with you.",
                         "ta": "நன்றி. ஆம்புலன்ஸ் குழுவுக்கு விவரம் போயிடுச்சு. முடிஞ்சா கதவைத் திறந்து வெச்சுட்டு, உட்கார்ந்தோ படுத்தோ இருங்க, போனை கையில வெச்சுக்கோங்க.",
                         "hi": "धन्यवाद। एम्बुलेंस टीम को जानकारी मिल गई है। हो सके तो दरवाज़ा खोल दीजिए, बैठ या लेट जाइए, और फ़ोन पास रखिए।"},
    "off_map": {"en": "I can't find {name} in the area I cover. Tell me a shop, temple or bus stop right next to you.",
                "ta": "{name} என் வரைபடத்துல இல்ல. உங்க பக்கத்துல இருக்குற ஒரு கடை, கோவில் அல்லது பஸ் ஸ்டாப் பேர் சொல்லுங்க.",
                "hi": "{name} मेरे नक्शे में नहीं मिला। आपके बिल्कुल पास कोई दुकान, मंदिर या बस स्टॉप बताइए।"},
    "noisy": {"en": "I couldn't hear clearly. Please say just one shop or temple name.",
              "ta": "சரியா கேக்கல. ஒரு கடை அல்லது கோவில் பேர் மட்டும் சொல்லுங்க.",
              "hi": "साफ़ सुनाई नहीं दिया। बस एक दुकान या मंदिर का नाम बोलिए।"},
}
TA_HINTS = {"pakkathula", "irukom", "irukken", "kovil", "koil", "aama", "illa", "ethirla", "kitta",
            "aachu", "aayiduchu", "vaanga", "romba", "pinnadi", "munnadi", "thaandi", "kashtam",
            "vanakkam", "pannunga", "seekiram", "sikkiram", "enna", "ennaachu", "mayakkam", "vizhundhutaanga"}
HI_HINTS = {"hai", "hain", "paas", "samne", "saamne", "gaya", "haan", "nahi", "peeche", "bagal",
            "mein", "jaldi", "yahan", "ho"}


# Indian scripts Sarvam can transcribe but SayWhere can't reply in yet -> reply in English (and the log says so)
OTHER_SCRIPTS = {"kn": r"[\u0C80-\u0CFF]", "te": r"[\u0C00-\u0C7F]", "ml": r"[\u0D00-\u0D7F]",
                 "bn": r"[\u0980-\u09FF]", "mr_gu": r"[\u0A80-\u0AFF]"}


def unsupported_lang(text: str) -> str | None:
    for code, rx in OTHER_SCRIPTS.items():
        if re.search(rx, text or ""):
            return code
    return None


def detect_lang(text: str) -> str:
    if re.search(r"[஀-௿]", text):
        return "ta"
    if re.search(r"[ऀ-ॿ]", text):
        return "hi"
    words = set(re.findall(r"[a-z]+", text.lower()))
    if words & TA_HINTS:
        return "ta"
    if words & HI_HINTS:
        return "hi"
    return "en"


def short_name(lm: dict, lang: str) -> str:
    name = lm["name"]
    if not name or name == lm["category"]:
        return lm.get("said") or CAT_WORD[lang].get(lm["category"], lm["category"])
    if lm.get("category") == "street":                 # "2nd Street, Nehru Nagar": the whole address, never cut
        return name.strip(" ,")
    words = name.split()
    while len(words) > 2 and words[0].lower().strip(".") in ("sri", "shri", "shree", "sree", "the", "arulmigu"):
        words = words[1:]
    words = words[:4] if len(words) > 4 else words
    while len(words) > 1 and words[-1].lower() in ("and", "of", "&", "the", "for", "-"):
        words = words[:-1]
    short = " ".join(words)
    from .lexicon import GENERIC_NAME_WORDS
    cat_word = CAT_WORD["en"].get(lm["category"], "").split()
    low = [w.lower().strip(".,()") for w in short.split()]
    says_kind = bool(set(low) & GENERIC_NAME_WORDS) or any(w.startswith(c[:5]) for w in low for c in cat_word if c)
    if not says_kind and lm["category"] not in ("bus_stop",):
        short = f'{short} {CAT_WORD[lang].get(lm["category"], "")}'.strip()
    return short


def location_phrase(cand: dict, lang: str) -> str:
    parts = []
    for lm in (cand["landmarks"][:1] + cand["landmarks"][-1:] if len(cand["landmarks"]) > 2 else cand["landmarks"]):
        n, r = short_name(lm, lang), REL[lang].get(lm["relation"], REL[lang][None])
        if lang == "en":
            parts.append(f"{r} {n}")
        else:
            parts.append(f"{n} {r}")
    joiner = {"en": ", ", "ta": ", ", "hi": ", "}[lang]
    return joiner.join(parts)


@dataclass
class Session:
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    state: str = "listening"        # listening | confirm | disc | confirmed
    lang: str = "en"
    started: float = field(default_factory=time.time)
    location_text: list[str] = field(default_factory=list)
    log: list[dict] = field(default_factory=list)
    excluded: list[tuple[float, float]] = field(default_factory=list)
    result: dict | None = None
    chosen: dict | None = None
    disc: dict | None = None
    emergency: str | None = None
    extraction: dict | None = None
    retries: int = 0
    asked_more: bool = False
    fails: int = 0                 # turns in a row that got us no closer to a pin
    handoff_reason: str | None = None
    told_off_map: list[str] = field(default_factory=list)
    city: str = field(default_factory=lambda: os.getenv("SAYWHERE_CITY", "chennai"))   # whose landmarks we search
    conflict: list = field(default_factory=list)      # ["chromepet station", "pothys"] waiting for "which is closer?"
    dropped: list = field(default_factory=list)       # landmark names the caller said they are NOT next to
    witness: bool = False          # caller saw it on the way and is no longer at the spot
    casualties: str | None = None  # "more than one person" etc.
    clues: dict = field(default_factory=dict)  # highway / km stone / village, for the operator
    incident: dict | None = None
    rural_asked: list[str] = field(default_factory=list)   # rural questions already asked (never repeat)
    area_only: bool = False
    triage: str = ""          # after the pin: "what" -> "breath" -> "done" (questions for the ambulance crew)
    patient: dict = field(default_factory=dict)   # what happened / awake and breathing, in the caller's words
    door: str = ""            # house / door number said ("house number 12"): for the crew, a pin can't hold it
    self_patient: bool = False  # the caller is the one who is ill ("எனக்கு வயிறு வலி")
    reassured: bool = False   # off-map places we've already told the caller about


SESSIONS: dict[str, Session] = {}


def session_to_dict(s: Session) -> dict:
    from dataclasses import asdict
    return asdict(s)


def session_from_dict(d: dict) -> Session:
    s = Session()
    for k, v in d.items():
        if hasattr(s, k):
            setattr(s, k, v)
    s.excluded = [tuple(e) for e in (s.excluded or [])]
    return s


def _filter_excluded(result: dict, excluded) -> dict:
    if not excluded:
        return result
    keep = [c for c in result["candidates"]
            if all(haversine((c["lat"], c["lon"]), e) > 80 for e in excluded)]
    if keep:
        total = sum(c["confidence"] for c in keep) or 1
        for c in keep:
            c["confidence"] = round(c["confidence"] / total, 3)
        result["candidates"] = keep
        result["confidence"] = keep[0]["confidence"]
        result["status"] = "confident" if result["confidence"] >= 0.6 else "ambiguous"
    return result


def sms_text(s: Session) -> str:
    c = s.chosen
    lms = "; ".join(f'{lm["relation"] or "near"} {lm["name"]}' for lm in c["landmarks"][:2])
    secs = int(time.time() - s.started)
    flags = []
    if s.witness:
        flags.append("PASSER-BY report, caller not at scene")
    if s.casualties:
        flags.append(s.casualties.upper())
    if c.get("rural"):
        flags.append(f"HIGHWAY/RURAL PIN +-{c.get('radius_m', 0)} m")
        if c.get("heading"):
            flags.append(f"CARRIAGEWAY: towards {c['heading']} (check U-turn)")
    if s.area_only:
        flags.append("AREA ONLY - operator to get exact spot")
    if s.incident and s.incident.get("duplicate"):
        flags.append(f"SAME AS INCIDENT #{s.incident['id']} ({s.incident['callers']} callers)")
    if s.door:
        flags.append("DOOR/HOUSE NO: " + s.door)
    if c.get("geocoded_address"):
        flags.append("ADDRESS (geocoded): " + c["geocoded_address"])
    if s.patient.get("condition"):
        flags.append("PATIENT: " + s.patient["condition"])
    if s.patient.get("said"):
        flags.append(f'caller said: "{s.patient["said"][:80]}"')
    return (f"SAYWHERE | {s.emergency or 'Emergency'} | {lms} | "
            f"https://maps.google.com/?q={c['lat']:.5f},{c['lon']:.5f} | "
            f"caller-confirmed in {secs}s" + "".join(" | " + f for f in flags))


ASR_MIN = 0.45        # below this speech-recognition confidence we ask the caller to repeat
MAX_FAILS = 3         # this many turns in a row without progress -> human operator
# Human-feel, honestly: never claim to be a person; say so plainly if asked, then carry on.
AI_QUESTION = ["are you a robot", "are you robot", "are you human", "are you a human", "are you ai", "are you an ai",
               "is this a robot", "is this ai", "is this a machine", "are you a machine", "robot ah", "robot aa",
               "neenga robot", "neenga machine", "nee robot", "aap robot", "kya aap robot", "robot ho", "machine hai",
               "insaan ho", "நீங்க ரோபோ", "நீங்க மனுஷனா", "क्या आप रोबोट", "क्या आप इंसान"]


def asks_if_ai(text: str) -> bool:
    t = text.lower()
    return any(w in t for w in AI_QUESTION)


# Same meaning, different words: a real call-taker never repeats a sentence word for word.
# Index i is the same sentence in every language (the English copy must match what was spoken).
SAY_ALT = {
    "need_landmark": {"en": ["What can you see around you? A shop, temple, or bus stop?",
                             "Okay. Look around and tell me one shop or temple name, so the ambulance comes to the right place."],
                      "ta": ["சுத்தி என்ன தெரியுது? கடை, கோவில், பஸ் ஸ்டாப்?",
                             "சரி. ஆம்புலன்ஸ் சரியான இடத்துக்கு வர, சுத்தி பார்த்து ஒரு கடை அல்லது கோவில் பேர் சொல்லுங்க."],
                      "hi": ["आसपास क्या दिख रहा है? कोई दुकान, मंदिर या बस स्टॉप?",
                             "ठीक है। एम्बुलेंस सही जगह पहुँचे, इसलिए आसपास देखकर किसी दुकान या मंदिर का नाम बताइए।"]},
    "what_else": {"en": ["Got it. Anything else nearby? A school, a bank, a petrol bunk?",
                         "Okay. Tell me any shop, temple, or bus stop right next to you."],
                  "ta": ["புரிஞ்சுது. பக்கத்துல வேற ஏதாவது? ஸ்கூல், பேங்க், பெட்ரோல் பங்க்?",
                         "சரி. உங்க பக்கத்துலயே எந்த கடை, கோவில் அல்லது பஸ் ஸ்டாப் இருக்கு?"],
                  "hi": ["समझ गई। पास में और कुछ? स्कूल, बैंक, पेट्रोल पंप?",
                         "ठीक है। आपके ठीक बगल में कोई दुकान, मंदिर या बस स्टॉप क्या है?"]},
    "repeat": {"en": ["Sorry, the line broke a little. Say that once more?", "I missed that. One more time, please."],
               "ta": ["மன்னிக்கணும், லைன் கொஞ்சம் கட் ஆச்சு. இன்னொரு தடவை சொல்லுங்க?", "அது கேக்கல. ப்ளீஸ், இன்னொரு முறை."],
               "hi": ["माफ़ कीजिए, लाइन थोड़ी कटी। एक बार फिर बोलिए?", "वो सुनाई नहीं दिया। एक बार और, प्लीज़।"]},
}
REASSURE = {"pregnancy / labour": {"en": "Stay calm, help is on the way.", "ta": "பதட்டப்படாதீங்க, உதவி வந்துட்டிருக்கு.",
                                   "hi": "घबराइए मत, मदद आ रही है।"},
            "_": {"en": "Don't worry, I'm sending help.", "ta": "பயப்படாதீங்க, உதவி அனுப்பறேன்.",
                  "hi": "घबराइए मत, मैं मदद भेज रही हूँ।"}}
NO_REASSURE = {"handoff", "confirmed", "confirmed_w", "confirmed_dup", "i_am_ai", "readback", "readback_w",
               "confirmed_ask_what", "confirmed_ask_breath", "ask_breath", "triage_done", "handoff_cpr",
               "readback_r", "readback_area", "confirmed_ask_self", "triage_done_self"}

HUMAN_WORDS = ["operator", "human", "real person", "manushan", "manusha", "aal kitta", "officer",
               "insaan", "aadmi se", "ஆபரேட்டர்", "மனுஷன்", "ऑपरेटर", "इंसान"]


def wants_operator_now(text: str) -> bool:
    """'Are you human? Give me a real person' = they want the operator, not an explanation."""
    t = text.lower()
    return any(w in t for w in ("operator", "real person", "give me a person", "aal kitta", "manusha kitta",
                                "insaan se baat", "ஆபரேட்டர்", "ऑपरेटर"))


def wants_human(text: str) -> bool:
    t = text.lower()
    return any(w in t for w in HUMAN_WORDS)


def handoff(s: Session, reason: str, reply) -> dict:
    """Hand the call to a human operator with everything heard so far. Never guess past this point."""
    s.state, s.handoff_reason = "handoff", reason
    return _out(s, reply("handoff"))


# a passer-by reporting something they saw on the way: the incident is NOT where the caller is now
WITNESS_WORDS = ["i saw", "saw a", "saw one", "saw someone", "saw somebody", "i passed", "while driving", "while riding",
                 "on my way", "back there", "behind me", "i'm not there", "i am not there", "not with him", "not with her",
                 "paathen", "pathen", "paarthen", "partha", "paathom", "thaandi vandhutten", "naan anga illa",
                 "maine dekha", "dekha", "peeche", "main wahan nahi", "aage nikal",
                 "பார்த்தேன்", "பாத்தேன்", "நான் அங்க இல்ல", "देखा", "पीछे"]
# the caller is the patient: "எனக்கு வயிறு வலி", "I have chest pain", "मुझे सीने में दर्द"
SELF_WORDS = ["enakku", "எனக்கு", "i have", "i am having", "i'm having", "i feel", "i am feeling", "mujhe", "मुझे",
              "mere ko", "मेरे को", "my chest", "my stomach", "my head"]
ILL_WORDS = ["pain", "vali", "வலி", "fever", "காய்ச்சல்", "vomit", "வாந்தி", "breath", "மூச்சு", "dizzy", "mayakkam",
             "மயக்கம்", "bleeding", "ரத்தம்", "दर्द", "बुखार", "साँस", "सांस", "चक्कर", "ஸ்டொமக்", "பெயின்"]
MULTI_WORDS = ["two people", "three people", "many people", "lot of people", "bus accident", "bus overturned",
               "van accident", "several people", "2 people",
               "3 people", "rendu per", "moonu per", "neraya per", "do log", "teen log", "kai log", "bahut log",
               "ரெண்டு பேர்", "நிறைய பேர்", "दो लोग", "कई लोग"]
_HWY = re.compile(r"\b(nh|sh)\s?-?\s?(\d{1,3}[a-z]?)\b", re.I)
_KM = re.compile(r"(\d{1,3})\s?(?:km|kilometre|kilometer|kms)\s?(?:stone|kal|kallu|milestone|pathar)?", re.I)
_PLACE = re.compile(r"\b(\w+)\s+(village|gramam|grama|oor|gaon|toll plaza|toll|junction|kootu ?road)\b", re.I)


def _has(text: str, words) -> bool:
    t = " " + text.lower() + " "
    return any((" " + w + " ") in t or (not w.isascii() and w in t) for w in words)


def rural_clues(text: str) -> dict:
    """Highway / kilometre-stone / village words: useless for our town map, gold for an operator."""
    out = {}
    if m := _HWY.search(text):
        out["highway"] = (m.group(1) + " " + m.group(2)).upper()
    if m := _KM.search(text):
        out["km"] = int(m.group(1))
    places = [" ".join(g).strip() for g in _PLACE.findall(text)]
    if places:
        out["places"] = places
    return out


from .lexicon import area_name as L_area_name  # noqa: E402
from . import streets  # noqa: E402


def _door_phrase(s: "Session", lang: str) -> str:
    if not s.door:
        return ""
    return {"en": f", door {s.door}", "ta": f", வீடு {s.door}", "hi": f", मकान {s.door}"}[lang]


def _try_geocode(s: "Session", st: dict, result: dict, ex, reply,
                 top: dict | None, confident: bool) -> dict | None:
    """Optional Ola Maps fallback for street addresses when our own map isn't confident enough."""
    from . import geocode
    said = st.get("said") or st.get("street") or ""
    if not said:
        return None
    # send the nagar the caller named with the street ("1st street, muthamizh nagar"), not the street alone
    where = st.get("locality") or ""
    if not where:
        import re as _re
        m = _re.search(r"([a-z]+ ?(?:nagar|colony|layout|block|puram|pakkam)(?: [0-9]+(?:st|nd|rd|th)? ?(?:block|stage|sector)?)?)",
                       caller_text(" , ".join(s.location_text)).lower())
        where = m.group(1) if m and m.group(1) not in said else ""
    q = f"{said}, {where}" if where else said
    geo = geocode.geocode_address(q, s.city, ex.area, door=s.door, sid=s.id)
    lm_pos = (top["lat"], top["lon"]) if (confident and top) else None
    if not geocode.safe_to_use(geo, s.city, ex.area, q, landmark_pos=lm_pos):
        return None
    if any(haversine((geo["lat"], geo["lon"]), e) <= 150 for e in (s.excluded or [])):
        return None
    area = st.get("locality") or (L_area_name(ex.area) if ex.area else "")
    label = " ".join(w if any(c.isdigit() for c in w) else w.capitalize() for w in said.split())
    if area and area.lower() not in label.lower():
        label = f"{label}, {area}"
    lm = {"name": label, "category": "street", "lat": geo["lat"], "lon": geo["lon"],
          "relation": "on", "said": said, "dist_m": 0, "named": True}
    chosen = {"lat": geo["lat"], "lon": geo["lon"], "confidence": 0.85, "radius_m": 150,
              "landmarks": [lm], "street": True, "geocoded_address": geo["formatted"]}
    s.chosen, s.state, s.retries = chosen, "confirm", 0
    s.result = dict(result, candidates=[chosen] + [c for c in (result.get("candidates") or []) if c is not top],
                    confidence=0.85, status="confident")
    return _out(s, reply("readback_w" if s.witness else "readback",
                         loc=location_phrase(chosen, s.lang) + _door_phrase(s, s.lang),
                         en_kw={"loc": location_phrase(chosen, "en") + _door_phrase(s, "en")}))


def _use_street(s: "Session", st: dict, result: dict, ex, reply) -> dict | None:
    """Turn a street the caller said into a read-back, a question, or nothing (then landmarks decide)."""
    status = st.get("status")
    if status not in ("unique", "ambiguous", "none"):
        return None
    key = "street:" + st.get("said", "")
    top = result["candidates"][0] if result.get("candidates") else None
    confident = result.get("status") == "confident" and top is not None
    if status == "unique":
        if any(haversine((st["lat"], st["lon"]), e) <= max(80, st["radius_m"]) for e in (s.excluded or [])):
            return None                                   # the caller already said no to this street
        area = st.get("locality") or (L_area_name(ex.area) if ex.area else "")
        from rapidfuzz import fuzz as _fz                 # "Vijayanagar 2nd Main Road" + "Vijaynagar": said already
        label = st["street"] + (f", {area}" if area and area.lower() not in st["street"].lower()
                                and _fz.partial_ratio(area.lower().split()[-1], st["street"].lower()) < 85 else "")
        lm = {"name": label, "category": "street", "lat": st["lat"], "lon": st["lon"], "relation": "on",
              "said": st.get("said", ""), "dist_m": 0, "named": True}
        if confident and haversine((top["lat"], top["lon"]), (st["lat"], st["lon"])) <= st["radius_m"] + 300:
            chosen = dict(top, landmarks=top["landmarks"][:1] + [lm])       # "near X, on Y street"
        elif st["radius_m"] > 450 and not s.door:         # a long road and no door number: could be 1 km off
            geo_out = _try_geocode(s, st, result, ex, reply, top, confident)
            if geo_out:
                return geo_out
            if key in s.told_off_map:
                return None
            s.told_off_map.append(key)
            return _out(s, reply("street_long", street=label))
        else:
            chosen = {"lat": st["lat"], "lon": st["lon"], "confidence": 0.9, "radius_m": st["radius_m"],
                      "landmarks": [lm], "street": True}
        s.chosen, s.state, s.retries = chosen, "confirm", 0
        s.result = dict(result, candidates=[chosen] + [c for c in (result.get("candidates") or []) if c is not top],
                        confidence=0.9, status="confident")
        return _out(s, reply("readback_w" if s.witness else "readback",
                             loc=location_phrase(chosen, s.lang) + _door_phrase(s, s.lang),
                             en_kw={"loc": location_phrase(chosen, "en") + _door_phrase(s, "en")}))
    if confident:
        return None                                       # landmarks already found the place
    geo_out = _try_geocode(s, st, result, ex, reply, top, confident)
    if geo_out:
        return geo_out
    if key in s.told_off_map:
        return None
    s.told_off_map.append(key)
    if status == "ambiguous":
        return _out(s, reply("street_which" if ex.area else "street_area", street=st["street"]))
    said = " ".join(w if any(c.isdigit() for c in w) else w.capitalize() for w in st.get("said", "").split())
    return _out(s, reply("street_unknown", street=said))


def _other_city_landmark(s: "Session", gz, low: str) -> None:
    from . import lexicon as LX
    generic = set(LX.GENERIC_NAME_WORDS) | set(LX.STOPWORDS) | {w for ws in LX.CATEGORY_WORDS.values() for p in ws
                                                               for w in p.split()}
    cur = {n for n, _ in gz.for_city(s.city).names_for_extract() if n}
    for other in CITY_WORDS:
        if other == s.city:
            continue
        for n, _ in gz.for_city(other).names_for_extract():
            if not n or " " not in n or len(n) < 10 or n in cur or n not in low:
                continue
            if not [w for w in n.split() if w not in generic and w not in LX.AREAS and not w.isdigit()]:
                continue                                  # "bus stand", "petrol bunk": not distinctive
            if re.search(r"(?<![a-z])" + re.escape(n) + r"(?![a-z])", low):
                s.city = other
                return


def handle_turn(s: Session, text: str, gz: Gazetteer, asr_conf: float | None = None) -> dict:
    text = (text or "").strip()
    if text:
        new = detect_lang(text)
        if new != "en" or not s.log:
            s.lang = new
    s.log.append({"t": round(time.time() - s.started, 1), "who": "caller", "text": text})
    # Tamil script -> Tanglish, "twenty" -> 20, "illa illa, adhu illa, X" -> X (app/translit.py)
    text = caller_text(text)
    # one city at a time: a caller naming a Bengaluru area switches this call to Bengaluru's landmarks
    low = f" {text.lower()} "
    switched = False
    for city, words in CITY_WORDS.items():
        if any(f" {w} " in low or f" {w}," in low or f" {w}." in low for w in words):
            s.city, switched = city, True
            break
    # ...or a distinctive landmark that only the other city has: "Sony World Signal" is Bengaluru even when
    # speech-to-text turns "Koramangala" into "Swaramangala" (28 Nov 21:42 call)
    if not switched and hasattr(gz, "for_city"):
        try:
            _other_city_landmark(s, gz, low)
        except Exception:
            pass
    if hasattr(gz, "for_city"):
        gz = gz.for_city(s.city)

    def reply(key, en_kw=None, **kw):
        texts = {lg: [SAY[key][lg]] + SAY_ALT.get(key, {}).get(lg, []) for lg in ("en", s.lang)}
        i = random.randrange(len(texts["en"])) if key in SAY_ALT else 0
        msg, en = texts[s.lang][i].format(**kw), texts["en"][i].format(**(en_kw or kw))
        if s.emergency and not s.reassured and key not in NO_REASSURE:   # calm the caller once, early
            r = REASSURE.get(s.emergency, REASSURE["_"])
            msg, en, s.reassured = r[s.lang] + " " + msg, r["en"] + " " + en, True
        # English copy of every line: spoken instead when this computer has no voice for the caller's language
        object.__setattr__(s, "_say_en", en)
        s.log.append({"t": round(time.time() - s.started, 1), "who": "saywhere", "text": msg})
        return msg

    if text and _has(text, WITNESS_WORDS):
        s.witness = True
    if text and _has(re.sub(r"[^\w\s']", " ", text), SELF_WORDS) and _has(re.sub(r"[^\w\s']", " ", text), ILL_WORDS):
        s.self_patient = True
    if text and _has(text, MULTI_WORDS):
        s.casualties = "more than one person"
    if text:
        for k, v in rural_clues(text).items():
            s.clues[k] = v

    if s.state == "confirmed" and s.triage in ("what", "breath") and text:
        return _triage(s, text, reply)
    if s.state in ("handoff", "confirmed"):        # an operator / the ambulance owns it now; just keep the transcript
        return _out(s, "")
    if text and asks_if_ai(text) and not wants_operator_now(text):
        return _out(s, reply("i_am_ai"))
    if text and wants_human(text):
        return handoff(s, "caller asked for a person", reply)

    def no_progress(key, **kw):
        s.fails += 1
        if s.fails >= MAX_FAILS:
            return handoff(s, f"{MAX_FAILS} turns without a usable location", reply)
        if key == "need_landmark" and s.fails >= 2:   # never repeat the exact same sentence back to back
            key = "what_else"
        return _out(s, reply(key, **kw))

    if not text:
        return no_progress("noisy")
    # speech recogniser itself was unsure: ask again instead of guessing (yes/no answers are short, so skip those)
    if asr_conf is not None and 0 < asr_conf < ASR_MIN and s.state == "listening":
        s.log[-1]["low_confidence"] = round(asr_conf, 2)
        return no_progress("repeat")

    if s.state == "confirm":
        yn = detect_yes_no(text)
        said_area = (s.chosen or {}).get("landmarks", [{}])[0].get("said") if s.area_only else None
        if yn == "no" and said_area and said_area in text.lower():   # "No, it's Electronic City" = the area is right
            yn = "yes"
        if yn == "yes" and s.area_only:
            area = s.chosen["landmarks"][0]["name"]
            s.state, s.handoff_reason = "handoff", f"area only ({area}): operator to get the exact spot"
            from .incidents import match_or_create
            m = match_or_create(s.chosen["lat"], s.chosen["lon"], s.emergency, s.id, s.witness, s.casualties)
            s.incident = {"id": m["incident"]["id"], "duplicate": m["duplicate"], "minutes_ago": m["minutes_ago"],
                          "callers": len(m["incident"]["callers"])}
            return _out(s, reply("area_handoff", area=area), sms=sms_text(s))
        if yn == "yes":
            s.state = "confirmed"
            s.chosen["confidence"] = 1.0
            s.result = dict(s.result, confidence=1.0)
            from .incidents import match_or_create
            m = match_or_create(s.chosen["lat"], s.chosen["lon"], s.emergency, s.id, s.witness, s.casualties,
                                door=s.door)
            s.incident = {"id": m["incident"]["id"], "duplicate": m["duplicate"], "minutes_ago": m["minutes_ago"],
                          "callers": len(m["incident"]["callers"])}
            if m["duplicate"]:
                return _out(s, reply("confirmed_dup", mins=m["minutes_ago"]), sms=sms_text(s))
            if s.witness:                          # a passer-by can't check on the patient
                return _out(s, reply("confirmed_w"), sms=sms_text(s))
            # the ambulance is already moving; now ask what the crew needs to know
            s.triage = "breath" if (s.emergency or s.self_patient) else "what"
            if s.self_patient:                     # the caller is the one who is ill: ask about THEM
                return _out(s, reply("confirmed_ask_self"), sms=sms_text(s))
            return _out(s, reply("confirmed_ask_breath" if s.emergency else "confirmed_ask_what"), sms=sms_text(s))
        if yn == "no":
            was_rural = bool(s.chosen.get("rural"))
            s.excluded.append((s.chosen["lat"], s.chosen["lon"]))
            s.state = "listening"
            # a highway pin was wrong: ask for highway things, not "a shop or temple"
            return _out(s, reply("rural_no" if was_rural else "what_else"))
        # no yes/no but a new named place ("Chennai Silks, I said Chennai Silks"): more location detail, not
        # "please say yes or no" (28 Nov call)
        if any(m.name for m in extract(text, gz.names_for_extract()).mentions):
            s.state = "listening"
        else:
            s.retries += 1
            if s.retries <= 1:              # repeat the question itself: a bare "say yes or no" is confusing
                if s.chosen and s.chosen.get("landmarks"):
                    return _out(s, reply("say_yes_no_q", loc=location_phrase(s.chosen, s.lang) + _door_phrase(s, s.lang),
                                         en_kw={"loc": location_phrase(s.chosen, "en") + _door_phrase(s, "en")}))
                return _out(s, reply("say_yes_no"))
            s.state = "listening"          # treat it as more location detail
    elif s.state == "disc":
        yn = detect_yes_no(text)
        cands = s.result["candidates"]
        if yn in ("yes", "no"):
            idx = s.disc["expect_yes_for"] if yn == "yes" else 1 - s.disc["expect_yes_for"]
            idx = min(idx, len(cands) - 1)
            s.chosen = dict(cands[idx])
            if yn == "yes":   # the clarifying landmark becomes part of the read-back
                ex_poi = next((p for p in gz.pois if p["name"] == s.disc["example"]), None)
                if ex_poi:
                    s.chosen["landmarks"] = s.chosen["landmarks"] + [{
                        "name": ex_poi["name"], "category": ex_poi["category"], "lat": ex_poi["lat"],
                        "lon": ex_poi["lon"], "relation": "near", "said": "", "dist_m": 0}]
            # the caller's answer is strong evidence: move that place to the top
            others = [c for j, c in enumerate(cands) if j != idx]
            s.chosen["confidence"] = 0.85
            rest = sum(c["confidence"] for c in others) or 1
            for c in others:
                c["confidence"] = round(0.15 * c["confidence"] / rest, 3)
            s.result = dict(s.result, candidates=[s.chosen] + others, confidence=0.85, status="confident")
            s.state = "confirm"
            s.retries = 0
            return _out(s, reply("readback_w" if s.witness else "readback", loc=location_phrase(s.chosen, s.lang),
                                 en_kw={"loc": location_phrase(s.chosen, "en")}))
        s.state = "listening"

    # answer to "are you closer to A or B?": keep the one they chose, forget the other
    if s.conflict and s.state == "listening":
        a, b = s.conflict
        low = text.lower()
        sa, sb = fuzz.partial_ratio(a, low), fuzz.partial_ratio(b, low)
        if max(sa, sb) >= 75 and abs(sa - sb) >= 10:
            s.dropped.append(b if sa > sb else a)
        s.conflict = []
    # listening: add the words to everything said about location so far
    last_which = next((k for k in reversed(s.told_off_map) if k.startswith("which:")), None)
    if last_which and s.location_text and s.told_off_map[-1] == last_which:
        cat = last_which.split(":", 1)[1]
        said_cat = [m for m in extract(text, gz.names_for_extract()).mentions if m.category == cat]
        if not said_cat:                       # "Kumaran Kundram" after "which temple?" = Kumaran Kundram temple
            text = f"{text} {CAT_WORD['en'].get(cat, cat)}"
    s.location_text.append(text)
    try:
        ex: Extraction = extract(" , ".join(s.location_text), gz.names_for_extract())
        # "a bus stop" said first, its name later: one bus stop, not two
        ex.mentions = [m for m in ex.mentions
                       if m.name or not any(o.name and o.category == m.category for o in ex.mentions)]
        ex.mentions = [m for m in ex.mentions if not (m.name and m.name in s.dropped)]
        seen, uniq = set(), []
        for m in ex.mentions:
            k = (m.name, m.category) if m.name else None
            if k and k in seen:
                continue
            seen.add(k)
            uniq.append(m)
        ex.mentions = uniq
        result = _filter_excluded(locate(ex, gz), s.excluded)
    except Exception:                              # engine failure: never leave the caller hanging
        return handoff(s, "location engine error", reply)
    s.emergency = s.emergency or ex.emergency
    s.extraction = ex.to_dict()
    s.result = result
    if result["candidates"]:
        s.fails = 0
    if result.get("status") == "area_no_data":
        # an area we have no landmarks for (Electronic City): never guess a place elsewhere in the city.
        # Confirm the AREA, send the ambulance there, and let an operator get the exact spot.
        from .lexicon import AREAS
        lat, lon = AREAS[result["area"]]
        name = L_area_name(result["area"])
        top = {"lat": lat, "lon": lon, "confidence": 0.3, "radius_m": 2500,
               "landmarks": [{"name": name, "category": "area", "lat": lat, "lon": lon, "relation": None,
                              "said": result["area"], "dist_m": 0, "named": True}]}
        s.result = dict(result, candidates=[top], confidence=0.3)
        s.chosen, s.state, s.retries, s.area_only = top, "confirm", 0, True
        if "nodata:" + result["area"] in s.told_off_map:       # asked once already: don't loop, get an operator
            return handle_turn(s, "yes", gz, None)
        s.told_off_map.append("nodata:" + result["area"])
        return _out(s, reply("readback_area", loc=name, en_kw={"loc": name}))
    # a street address ("Nehru Nagar 3rd Street, house number 12"): home emergencies are called in by family who
    # CAN say the street (28 Nov: such an address was read back as "Chromepet railway station")
    joined = " , ".join(s.location_text)
    s.door = streets.door_number(caller_text(joined)) or s.door
    if not s.rural_asked and not _rural_signals(s) and not _strong_highway(s):   # highways: app/rural.py
        try:
            from .lexicon import AREAS, AREA_RADIUS_M
            # "1st Street, Muthamizh Nagar": Muthamizh Nagar is a place on our map (not an area word) - the
            # numbered street is looked for THERE (18:35 call: a 2nd Street 2.6 km away was read back)
            loc_anchor = None
            top0 = result["candidates"][0] if result.get("candidates") else None
            if top0 and result.get("status") == "confident":
                if any(streets.LOCALITY_RE.search((lm.get("name") or "").lower()) for lm in top0.get("landmarks", [])):
                    loc_anchor = (top0["lat"], top0["lon"])
            st = streets.find(caller_text(joined), s.city, AREAS.get(ex.area) if ex.area else None,
                              AREA_RADIUS_M.get(ex.area or "", 3000), anchor=loc_anchor)
            if loc_anchor and st.get("status") == "unique":   # read back "1st Street, Muthamizh Nagar", not the big area
                st["locality"] = next(lm["name"] for lm in top0["landmarks"]
                                      if streets.LOCALITY_RE.search((lm.get("name") or "").lower()))
        except Exception:
            st = {"status": "not_said"}
        street_out = _use_street(s, st, result, ex, reply)
        if street_out:
            return street_out
    town_area = _town_area(ex, gz)
    # the caller named real town landmarks ("near Vetri theatre, Shell bunk next to it"): the street map wins,
    # even if they also said "GST road" or "I was driving"
    named_town = bool([m for m in ex.mentions if m.name]) and bool(result["candidates"]) \
        and result["candidates"][0]["confidence"] >= 0.35 and not s.rural_asked
    if town_area and not result["candidates"] and not s.rural_asked and not _strong_highway(s):
        if "area:" + town_area not in s.told_off_map:   # "Pallavaram flyover", "GST road Chromepet signal"
            s.told_off_map.append("area:" + town_area)
            return no_progress("area_need_landmark", area=L_area_name(town_area))
    if (s.rural_asked or _rural_signals(s)) and not (town_area and not _strong_highway(s)) and not named_town:
        # a highway call: the town landmark map must not hijack it
        rural_out = _try_rural(s, reply)
        if rural_out:
            return rural_out
    if result["status"] == "confident":
        s.chosen = result["candidates"][0]
        s.state, s.retries = "confirm", 0
        return _out(s, reply("readback_w" if s.witness else "readback", loc=location_phrase(s.chosen, s.lang),
                             en_kw={"loc": location_phrase(s.chosen, "en")}))
    if result["status"] == "ambiguous" and ex.area:
        result = _prefer_area(result, ex.area)          # "SBI bank Chromepet": the Chromepet branch, not Pallavaram's
        s.result = result
    if result["status"] == "confident":
        s.chosen = result["candidates"][0]
        s.state, s.retries = "confirm", 0
        return _out(s, reply("readback_w" if s.witness else "readback", loc=location_phrase(s.chosen, s.lang),
                             en_kw={"loc": location_phrase(s.chosen, "en")}))
    if result["status"] == "ambiguous":
        cs = result["candidates"]
        # two places with (nearly) the same name in different areas: ask which area, as a person would
        if len(cs) >= 2 and "which_area" not in s.told_off_map:
            n0, n1 = cs[0]["landmarks"][0]["name"], cs[1]["landmarks"][0]["name"]
            a0, a1 = _nearest_area(cs[0]), _nearest_area(cs[1])
            from .locate import core_name
            if fuzz.ratio(core_name(n0.lower()), core_name(n1.lower())) >= 85 and a0 != a1 \
                    and haversine((cs[0]["lat"], cs[0]["lon"]), (cs[1]["lat"], cs[1]["lon"])) > 700:
                s.told_off_map.append("which_area")
                return _out(s, reply("which_area", name=n0, a1=a0.title(), a2=a1.title()))
        names = lambda c: tuple(sorted(lm["name"] for lm in c["landmarks"]))
        # the same place mapped twice a few metres apart (two "Pallavaram Bus Stand" points): it's one place
        if len(cs) >= 2 and names(cs[0]) == names(cs[1]) and haversine((cs[0]["lat"], cs[0]["lon"]), (cs[1]["lat"], cs[1]["lon"])) < 300:
            s.chosen = cs[0]
            s.state, s.retries = "confirm", 0
            return _out(s, reply("readback_w" if s.witness else "readback", loc=location_phrase(s.chosen, s.lang),
                                 en_kw={"loc": location_phrase(s.chosen, "en")}))
        # two named landmarks that are not next to each other on the map: ask which one they are at
        pair = _conflicting_pair(ex, gz)
        if pair and "closer" not in s.told_off_map:
            s.told_off_map.append("closer")
            (said_a, poi_a), (said_b, poi_b) = pair
            s.conflict = [said_a, said_b]
            na = short_name({"name": poi_a["name"], "category": poi_a["category"]}, s.lang)
            nb = short_name({"name": poi_b["name"], "category": poi_b["category"]}, s.lang)
            na_en = short_name({"name": poi_a["name"], "category": poi_a["category"]}, "en")
            nb_en = short_name({"name": poi_b["name"], "category": poi_b["category"]}, "en")
            return _out(s, reply("which_closer", a=na, b=nb, en_kw={"a": na_en, "b": nb_en}))
        # "near the bus stop": ask WHICH one, by name, not about some other kind of place
        unnamed = [m for m in ex.mentions if not m.name]
        if ex.mentions and len(unnamed) == len(ex.mentions) and "which:" + unnamed[0].category not in s.told_off_map:
            s.told_off_map.append("which:" + unnamed[0].category)
            cat = unnamed[0].category
            return _out(s, reply("which_one", cat=CAT_WORD[s.lang].get(cat, cat), en_kw={"cat": CAT_WORD["en"].get(cat, cat)}))
        # "SBI bank": two branches with the same name -> say so and ask what is next to it
        if len(cs) >= 2 and cs[0]["landmarks"][0]["name"] == cs[1]["landmarks"][0]["name"] \
                and haversine((cs[0]["landmarks"][0]["lat"], cs[0]["landmarks"][0]["lon"]),
                              (cs[1]["landmarks"][0]["lat"], cs[1]["landmarks"][0]["lon"])) > 300 \
                and "same:" + cs[0]["landmarks"][0]["name"] not in s.told_off_map:
            nm = cs[0]["landmarks"][0]["name"]
            s.told_off_map.append("same:" + nm)
            return _out(s, reply("same_name", name=nm))
        q = discriminating_question(result, gz)
        if q:
            s.disc, s.state = q, "disc"
            return _out(s, reply("disc_w" if s.witness else "disc", cat=CAT_WORD[s.lang].get(q["category"], q["category"]),
                                 en_kw={"cat": q["category"].replace("_", " ")}))
        # weak evidence and nothing to tell candidates apart: ask for one more landmark once,
        # then read back the best guess (the caller's answer is still the safety net)
        if result["candidates"] and s.asked_more:
            s.chosen = result["candidates"][0]
            s.state, s.retries = "confirm", 0
            return _out(s, reply("readback_w" if s.witness else "readback", loc=location_phrase(s.chosen, s.lang),
                                 en_kw={"loc": location_phrase(s.chosen, "en")}))
        if result["candidates"]:
            s.asked_more = True
    if not result["candidates"]:
        rural_out = _try_rural(s, reply)
        if rural_out:
            return rural_out
        if s.clues and "rural" not in s.told_off_map:   # highway / village words: ask what an operator would ask
            s.told_off_map.append("rural")
            return no_progress("rural")
        off = [u for u in (result.get("unmatched") or []) if u and u not in s.told_off_map]
        if off:
            s.told_off_map.append(off[-1])                                    # tell the caller WHY we can't use it, instead of repeating ourselves
            return no_progress("off_map", name=off[-1].title())
        if not s.emergency and not ex.mentions and "what_where" not in s.told_off_map:
            s.told_off_map.append("what_where")          # "hello" / "I need help": not "Ambulance is starting" yet
            return no_progress("what_where")
        return no_progress("need_landmark")
    return _out(s, reply("need_landmark"))


# caller says there is nothing to describe: skip "name a shop" and go straight to road / trip questions
STRANGER_WORDS = ["don't know this place", "dont know this place", "do not know this place", "new to this place",
                  "new place", "no shops", "no shop", "nothing here", "nothing around", "only trees", "only fields",
                  "forest", "highway", "no landmark", "no building", "empty road", "middle of nowhere", "ghat",
                  "intha idam theriyadhu", "idam theriyala", "edhuvum illa", "onnum illa", "kaadu", "vayal", "malai",
                  "pata nahi kahan", "kuch nahi dikh", "khet", "jungle", "pahad", "sunsaan",
                  "காடு", "வயல்", "மலை", "ஒண்ணும் இல்ல", "जंगल", "खेत", "पहाड़"]
RURAL_LADDER = ["rural_road", "rural_trip", "rural_feature", "rural_link"]
AREA_KINDS = {"suburb", "neighbourhood", "quarter", "locality", "city"}
CITY_ONLY = {"chennai", "madras", "bengaluru", "bangalore", "bengalooru"}


def _conflicting_pair(ex, gz):
    """Two landmarks the caller named clearly, that the map puts 300 m+ apart (so 'opposite' can't be true)."""
    from .locate import name_similarity, CAT_COMPAT
    best = []
    for m in ex.mentions:
        if not m.name or len(m.name) < 4:
            continue
        pool = [p for p in gz.pois if not m.category or p["category"] == m.category
                or CAT_COMPAT.get((m.category, p["category"]), 0) > 0]
        scored = [(name_similarity(m.name, p), p) for p in (pool or gz.pois)]
        scored = [x for x in scored if x[0] >= 0.8]
        if not scored:
            continue
        top = max(scored, key=lambda x: x[0])
        # a name that fits several far-apart places is not "clear" (that's the which-area question)
        same = [p for sim, p in scored if sim >= top[0] - 0.05]
        if any(haversine((p["lat"], p["lon"]), (top[1]["lat"], top[1]["lon"])) > 400 for p in same):
            continue
        best.append((m.name, top[1]))
    for i in range(len(best)):
        for j in range(i + 1, len(best)):
            pa, pb = best[i][1], best[j][1]
            if pa["name"] != pb["name"] and haversine((pa["lat"], pa["lon"]), (pb["lat"], pb["lon"])) > 300:
                return best[i], best[j]
    return None


def _nearest_area(c: dict) -> str:
    from .lexicon import AREAS
    return min(AREAS, key=lambda a: haversine((c["lat"], c["lon"]), AREAS[a]))


def _prefer_area(result: dict, area: str) -> dict:
    """Keep the candidates inside the area the caller named; if that leaves one place, it is the answer."""
    from .lexicon import AREAS
    if area not in AREAS:
        return result
    cs = result["candidates"]
    inside = [c for c in cs if haversine((c["lat"], c["lon"]), AREAS[area]) < 1500]
    if not inside or len(inside) == len(cs):
        return result
    tot = sum(c["confidence"] for c in inside) or 1
    for c in inside:
        c["confidence"] = round(c["confidence"] / tot, 3)
    names = {tuple(sorted(lm["name"] for lm in c["landmarks"])) for c in inside}
    status = "confident" if len(inside) == 1 or inside[0]["confidence"] >= 0.6 else "ambiguous"
    return dict(result, candidates=inside, confidence=inside[0]["confidence"], status=status)


def _town_area(ex, gz) -> str | None:
    """An area our street map covers, named by the caller ("Chromepet", "Pallavaram")."""
    from .lexicon import AREAS
    return ex.area if ex.area and ex.area in AREAS else None


def _strong_highway(s: Session) -> bool:
    """Words that only a highway / stranger call has: came from a town, minutes, a km stone."""
    from . import rural as RU
    c = RU.parse(" , ".join(s.location_text))
    return bool(c["origin"] or c["km"] is not None or c.get("minutes")) or any(_has(t, STRANGER_WORDS) for t in s.location_text)


def _rural_signals(s: Session) -> bool:
    from . import rural as RU
    c = RU.parse(" , ".join(s.location_text))
    return bool(c["roads"] or c["origin"] or c["km"] is not None) or any(_has(t, STRANGER_WORDS) for t in s.location_text)


def _rural_text(s: Session) -> str:
    """Read a short answer in the light of the question we just asked."""
    from . import rural as RU
    texts = list(s.location_text)
    if s.rural_asked and texts:
        last, t = s.rural_asked[-1], texts[-1]
        p = RU.parse(t)
        if (last.startswith("rural_stone_again:") or last.startswith("rural_dest_again:")) and t.strip():
            heard = last.split(":", 1)[1]
            R = RU.get()
            words = [w for w in re.findall(r"[a-z]{4,}", t.lower()) if w not in RU.STOP]
            town = next((w for w in words if R and R.match_name(w)), None)
            if town:                                # "Madurantakam" replaces "varunthanagam" in the whole call
                s.location_text[:-1] = [x.replace(heard, town) for x in s.location_text[:-1]]
                texts = list(s.location_text)
                texts[-1] = "" if not p["km"] else t
            s.location_text[-1] = texts[-1]
            return " , ".join(x for x in texts if x)
        if last == "rural_trip" and not p["origin"] and t.strip():
            texts[-1] = "from " + t                 # "Chengalpattu" = the town they passed
        elif last == "rural_road" and not p["dest"] and not p["roads"] and t.strip():
            texts[-1] = "towards " + t              # "Trichy" = where they are heading
        s.location_text[-1] = texts[-1]             # keep that meaning for later turns
    return " , ".join(texts)


def _try_rural(s: Session, reply) -> dict | None:
    """Outside the landmark map: highway / km stone / trip / village reasoning (app/rural.py)."""
    if s.city != "chennai":
        return None                                # the highway road data covers Chennai-Madurantakam only
    from . import rural as RU
    R = RU.get()
    if R is None:
        return None                                # data still downloading: old behaviour
    rr = RU.locate(_rural_text(s), R)
    stranger = any(_has(t, STRANGER_WORDS) for t in s.location_text)
    if rr["status"] == "none" and not stranger:
        return None
    c = rr["clues"]
    # a town name speech-to-text misheard ("varunthanagam"): ask once, never guess a town or a direction
    for kind, heard in (("stone", c["km_town"] if c["km"] is not None else None), ("dest", c["dest"])):
        if heard and not R.match_name(heard) and not any(fuzz.ratio(k, heard) >= 85 for k in RU.FAR_TOWNS) \
                and not any(k.startswith(f"rural_{kind}_again") for k in s.rural_asked):
            s.rural_asked.append(f"rural_{kind}_again:" + heard)
            return _out(s, reply(f"rural_{kind}_again"))
    # spots the caller already said "no" to are never read back again
    cands = [x for x in rr["candidates"]
             if all(haversine((x["lat"], x["lon"]), e) > 80 for e in (s.excluded or []))]
    # "Chennai" alone is the whole city, not a place to send an ambulance to (28 Nov: "You are in the Chennai area")
    cands = [x for x in cands if not all((lm.get("name") or "").lower() in CITY_ONLY for lm in x["landmarks"])]
    if cands:
        s.fails = 0
        top = cands[0]
        kinds = {lm.get("category") for lm in top["landmarks"]}
        city_area = kinds <= AREA_KINDS and not c["roads"] and not c["origin"] and c["km"] is None
        s.result = {"rough": {"lat": top["lat"], "lon": top["lon"], "radius_m": max(3000, top["radius_m"] * 3)},
                    "candidates": cands, "confidence": top["confidence"], "status": rr["status"],
                    "unmatched": [], "rural": True}
        if city_area:                              # "Velachery": an area pin now, details from the operator
            s.chosen, s.state, s.retries, s.area_only = top, "confirm", 0, True
            name = top["landmarks"][0]["name"]
            return _out(s, reply("readback_area", loc=name, en_kw={"loc": name}))
        # read back as "you are here" only when tight enough for the caller to recognise
        tight = top["radius_m"] <= 500 and (c["features"] or c["km"] is not None or bool(c["tolls"]))
        if (rr["status"] == "ok" and (top["radius_m"] <= 1000 or "rural_feature" in s.rural_asked or c["features"]
                                      or c["km"] is not None)) or (rr["status"] == "ambiguous" and tight):
            # ambiguous but tight (two petrol bunks in the window): read back the best; "no" tries the next
            s.chosen, s.state, s.retries = top, "confirm", 0
            return _out(s, reply("readback_r", loc=RU.describe(top, s.lang), en_kw={"loc": RU.describe(top, "en")}))
    if rr["status"] == "conflict" and "rural_conflict" not in s.rural_asked:
        s.rural_asked.append("rural_conflict")
        a, b = rr["conflict"]
        word = {"ta": {"km stone": "கிலோமீட்டர் கல்", "toll": "டோல்", "travel time": "பயண நேரம்"},
                "hi": {"km stone": "किलोमीटर पत्थर", "toll": "टोल", "travel time": "सफ़र का समय"}}.get(s.lang, {})
        return _out(s, reply("rural_conflict", a=word.get(a, a), b=word.get(b, b), km=rr["gap_km"],
                             en_kw={"a": a, "b": b, "km": rr["gap_km"]}))
    # what is still missing decides the next question (each asked once)
    missing = []
    if not rr.get("road_found"):
        missing.append("rural_road")
    if not (c["origin"] and c["minutes"]):
        missing.append("rural_trip")
    if c["km"] is None and not c["features"]:
        missing.append("rural_feature")
    missing.append("rural_link")
    nxt = next((k for k in RURAL_LADDER if k in missing and k not in s.rural_asked), None)
    if nxt and not (nxt == "rural_link" and cands and len(s.rural_asked) >= 3):
        s.rural_asked.append(nxt)
        return _out(s, reply(nxt))
    if cands:                                      # questions used up: honest best guess with radius
        top = cands[0]
        s.chosen, s.state, s.retries = top, "confirm", 0
        km = max(1, round(top["radius_m"] / 1000))
        return _out(s, reply("readback_r_weak", loc=RU.describe(top, s.lang), km=km,
                             en_kw={"loc": RU.describe(top, "en"), "km": km}))
    return handoff(s, "outside the town map and not enough clues", reply)


def _out(s: Session, say: str, sms: str | None = None) -> dict:
    return {"session": s.id, "snapshot": session_to_dict(s), "state": s.state, "lang": s.lang, "say": say,
            "say_en": getattr(s, "_say_en", say) if say else "",
            "emergency": s.emergency, "extraction": s.extraction, "result": s.result,
            "chosen": s.chosen, "sms": sms, "elapsed": round(time.time() - s.started, 1),
            "log": s.log[-12:], "handoff": handoff_summary(s) if s.state == "handoff" else None,
            "witness": s.witness, "casualties": s.casualties, "clues": s.clues, "incident": s.incident,
            "hospital": _hospital_for(s) if (s.state == "confirmed" or (s.state == "handoff" and s.incident)) else None,
            "done": s.state == "handoff" or (s.state == "confirmed" and s.triage in ("", "done")),
            "patient": s.patient}


# "is the person awake and breathing?" -> anything but a clear yes that sounds like trouble is CRITICAL
NOT_OK_WORDS = ["not breathing", "no breathing", "not breath", "stopped breathing", "can't breathe", "cannot breathe",
                "not awake", "unconscious", "not responding", "no response", "not moving", "not talking", "fainted",
                "moochu illa", "moochu vidala", "mucchu illa", "mayakkam", "mayangi", "pesala", "pechu illa",
                "asaivu illa", "kann thorakala", "kanna thorakala", "saans nahi", "behosh", "hil nahi",
                "dead", "no pulse"]
OK_WORDS = ["breathing", "awake", "talking", "conscious", "moochu vidraru", "moochu vidranga", "pesuranga", "pesraru",
            "saans le raha", "hosh mein"]


def _triage(s: Session, text: str, reply) -> dict:
    """Two questions for the crew after the pin. Never more: the ambulance is already on its way."""
    from .extract import _detect_emergency, _norm
    t = _norm(text)
    if s.triage == "what":
        s.patient["said"] = text
        s.emergency = s.emergency or _detect_emergency(t)
        s.triage = "breath"
        return _out(s, reply("ask_breath"))
    # s.triage == "breath"
    yn = detect_yes_no(text)
    if len(t.split()) > 2:                         # "yes, awake, but his leg is bleeding": the crew reads it as said
        s.patient["said"] = (s.patient.get("said", "") + " / " + text).strip(" /")
    bad = _has(t, NOT_OK_WORDS)
    good = _has(t, OK_WORDS) and not bad
    s.triage = "done"
    if bad or yn == "no":
        s.patient["condition"] = ("CALLER (THE PATIENT) CAN'T BREATHE NORMALLY - CRITICAL" if s.self_patient
                                  else "NOT AWAKE OR NOT BREATHING - CRITICAL")
        s.emergency = s.emergency or "unconscious / fainted"
        s.state, s.handoff_reason = "handoff", "patient not awake / not breathing: operator to guide the caller"
        return _out(s, reply("handoff_cpr"), sms=sms_text(s))
    s.patient["condition"] = "awake and breathing" if (yn == "yes" or good) else f'unclear ("{text[:40]}")'
    if s.self_patient:
        s.patient["condition"] = "CALLER IS THE PATIENT, " + s.patient["condition"]
        return _out(s, reply("triage_done_self"), sms=sms_text(s))
    return _out(s, reply("triage_done"), sms=sms_text(s))


def _hospital_for(s: Session) -> dict | None:
    from .incidents import choose_hospital
    try:
        critical = "CRITICAL" in (s.patient.get("condition") or "")
        # not breathing: the nearest full emergency department beats the right speciality
        return choose_hospital(s.chosen["lat"], s.chosen["lon"], "unconscious / fainted" if critical else s.emergency)
    except Exception:
        return None


def handoff_summary(s: Session) -> dict:
    cands = (s.result or {}).get("candidates") or []
    best = cands[0] if cands else None
    return {"reason": s.handoff_reason, "emergency": s.emergency, "heard": s.location_text,
            "best_guess": ({"lat": best["lat"], "lon": best["lon"], "confidence": best["confidence"],
                            "landmarks": [lm["name"] for lm in best["landmarks"]]} if best else None),
            "witness": s.witness, "casualties": s.casualties, "clues": s.clues}
