"""Free-form bill understanding for Kaam Parchi.

Turns a spoken sentence in any Indian language into bill items, payment
status, warranty and notes. No fixed format: word order, spoken numbers,
mixed Hinglish, Devanagari/Tamil/Bengali/Telugu scripts and "aadha paisa
de diya" style statements are all understood.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

# --------------------------------------------------------------------------- #
# Digits of every Indian script -> ASCII
# --------------------------------------------------------------------------- #

_DIGIT_ZEROS = (
    "\u0966",  # Devanagari
    "\u09e6",  # Bengali
    "\u0a66",  # Gurmukhi
    "\u0ae6",  # Gujarati
    "\u0b66",  # Odia
    "\u0be6",  # Tamil
    "\u0c66",  # Telugu
    "\u0ce6",  # Kannada
    "\u0d66",  # Malayalam
)

_DIGIT_MAP: dict[str, str] = {}
for _zero in _DIGIT_ZEROS:
    for _i in range(10):
        _DIGIT_MAP[chr(ord(_zero) + _i)] = str(_i)
_DIGIT_TABLE = str.maketrans(_DIGIT_MAP)

# --------------------------------------------------------------------------- #
# Number words
# --------------------------------------------------------------------------- #

NUM_WORDS = {
    # Hindi / Hinglish / Marathi / Nepali
    "ek": 1, "ekk": 1, "एक": 1,
    "do": 2, "दो": 2,
    "teen": 3, "tin": 3, "तीन": 3,
    "char": 4, "chaar": 4, "चार": 4,
    "panch": 5, "paanch": 5, "पांच": 5, "पाँच": 5, "पाच": 5,
    "chhah": 6, "chhe": 6, "che": 6, "chah": 6, "छह": 6, "छे": 6,
    "saat": 7, "sat": 7, "सात": 7,
    "aath": 8, "ath": 8, "आठ": 8,
    "nau": 9, "नौ": 9,
    "das": 10, "dus": 10, "दस": 10,
    "gyarah": 11, "ग्यारह": 11,
    "barah": 12, "बारह": 12,
    "terah": 13, "तेरह": 13,
    "chaudah": 14, "चौदह": 14,
    "pandrah": 15, "पंद्रह": 15,
    "solah": 16, "सोलह": 16,
    "satrah": 17, "सत्रह": 17,
    "atharah": 18, "अठारह": 18,
    "unnis": 19, "उन्नीस": 19,
    "bees": 20, "बीस": 20,
    "pachees": 25, "पच्चीस": 25,
    "tees": 30, "तीस": 30,
    "chalees": 40, "चालीस": 40,
    "pachas": 50, "pachaas": 50, "पचास": 50,
    "saath": 60, "साठ": 60,
    "sattar": 70, "सत्तर": 70,
    "assi": 80, "अस्सी": 80,
    "nabbe": 90, "नब्बे": 90,
    "ikkis": 21, "इक्कीस": 21, "bais": 22, "बाईस": 22, "teis": 23, "तेईस": 23,
    "chaubis": 24, "चौबीस": 24, "chhabbis": 26, "छब्बीस": 26,
    "sattais": 27, "सत्ताईस": 27, "atthais": 28, "अट्ठाईस": 28,
    "untis": 29, "उनतीस": 29, "ikattis": 31, "इकत्तीस": 31,
    "battis": 32, "बत्तीस": 32, "taintis": 33, "तैंतीस": 33,
    "chauntis": 34, "चौंतीस": 34, "paintees": 35, "पैंतीस": 35,
    "chhattis": 36, "छत्तीस": 36, "saintees": 37, "सैंतीस": 37,
    "adtees": 38, "अड़तीस": 38, "untalis": 39, "उनतालीस": 39,
    "iktalis": 41, "इकतालीस": 41, "bayalis": 42, "बयालीस": 42,
    "taintalis": 43, "तैंतालीस": 43, "chavalis": 44, "चवालीस": 44,
    "paintalis": 45, "पैंतालीस": 45, "chhiyalis": 46, "छियालीस": 46,
    "saintalis": 47, "सैंतालीस": 47, "adhtalis": 48, "अड़तालीस": 48,
    "unchaas": 49, "उनचास": 49, "ikyavan": 51, "इक्यावन": 51,
    "bavan": 52, "बावन": 52, "tirpan": 53, "तिरपन": 53,
    "chauvan": 54, "चौवन": 54, "pachpan": 55, "पचपन": 55,
    "chhappan": 56, "छप्पन": 56, "sattavan": 57, "सत्तावन": 57,
    "atthavan": 58, "अट्ठावन": 58, "unsath": 59, "उनसठ": 59,
    "iksath": 61, "इकसठ": 61, "basath": 62, "बासठ": 62,
    "tirsath": 63, "तिरसठ": 63, "chausath": 64, "चौंसठ": 64,
    "painsath": 65, "पैंसठ": 65, "chhiyasath": 66, "छियासठ": 66,
    "sadsath": 67, "सड़सठ": 67, "adsath": 68, "अड़सठ": 68,
    "unhattar": 69, "उनहत्तर": 69, "ikhattar": 71, "इकहत्तर": 71,
    "bahattar": 72, "बहत्तर": 72, "tihattar": 73, "तिहत्तर": 73,
    "chauhattar": 74, "चौहत्तर": 74, "pachattar": 75, "पचहत्तर": 75,
    "chhihattar": 76, "छिहत्तर": 76, "satahattar": 77, "सतहत्तर": 77,
    "athhattar": 78, "अठहत्तर": 78, "unasi": 79, "उनासी": 79,
    "ikyaasi": 81, "इक्यासी": 81, "bayaasi": 82, "बयासी": 82,
    "tiraasi": 83, "तिरासी": 83, "chauraasi": 84, "चौरासी": 84,
    "pachaasi": 85, "पचासी": 85, "chhiyaasi": 86, "छियासी": 86,
    "sattaasi": 87, "सत्तासी": 87, "atthaasi": 88, "अट्ठासी": 88,
    "navaasi": 89, "नवासी": 89, "ikyaanve": 91, "इक्यानवे": 91,
    "baanve": 92, "बानवे": 92, "tiraanve": 93, "तिरानवे": 93,
    "chauraanve": 94, "चौरानवे": 94, "pachaanve": 95, "पचानवे": 95,
    "chhiyaanve": 96, "छियानवे": 96, "sattaanve": 97, "सत्तानवे": 97,
    "atthaanve": 98, "अट्ठानवे": 98, "ninyaanve": 99, "निन्यानवे": 99,
    # English
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
    "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "seventy": 70, "eighty": 80, "ninety": 90,
    # Bengali
    "dui": 2, "দুই": 2, "তিন": 3, "চার": 4, "পাঁচ": 5, "ছয়": 6,
    "সাত": 7, "আট": 8, "নয়": 9, "দশ": 10, "বিশ": 20, "পঞ্চাশ": 50,
    # Tamil
    "onnu": 1, "ஒன்று": 1, "rendu": 2, "இரண்டு": 2, "moonu": 3, "மூன்று": 3,
    "naalu": 4, "நான்கு": 4, "aindhu": 5, "ஐந்து": 5, "aaru": 6, "ஆறு": 6,
    "ezhu": 7, "ஏழு": 7, "ettu": 8, "எட்டு": 8, "onbadhu": 9, "ஒன்பது": 9,
    "pathu": 10, "பத்து": 10, "irubadhu": 20, "இருபது": 20,
    # Telugu
    "okati": 1, "ఒకటి": 1, "moodu": 3, "మూడు": 3, "naalugu": 4, "నాలుగు": 4,
    "aidu": 5, "ఐదు": 5, "edu": 7, "ఏడు": 7, "enimidi": 8, "ఎనిమిది": 8,
    "tommidi": 9, "తొమ్మిది": 9, "padi": 10, "పది": 10,
    # Kannada
    "ondu": 1, "ಒಂದು": 1, "eradu": 2, "ಎರಡು": 2, "mooru": 3, "ಮೂರು": 3,
    "naalku": 4, "ನಾಲ್ಕು": 4, "ombattu": 9, "ಒಂಬತ್ತು": 9, "hattu": 10, "ಹತ್ತು": 10,
    # Malayalam
    "randu": 2, "രണ്ട്": 2, "moonnu": 3, "മൂന്ന്": 3, "anchu": 5, "അഞ്ച്": 5,
    "onpathu": 9, "ഒമ്പത്": 9, "പത്ത്": 10,
    # Gujarati
    "tran": 3, "ત્રણ": 3, "ચાર": 4, "પાંચ": 5, "છ": 6,
    "સાત": 7, "આઠ": 8, "નવ": 9, "દસ": 10,
}

MULTIPLIERS = {
    "hundred": 100, "hundreds": 100,
    "sau": 100, "सौ": 100, "शे": 100,
    "shoto": 100, "শত": 100, "nooru": 100, "நூறு": 100,
    "vandha": 100, "వంద": 100, "ನೂರು": 100, "noottu": 100, "നൂറ്": 100,
    "સો": 100,
    "thousand": 1000, "hazaar": 1000, "hazar": 1000, "hajar": 1000,
    "hajaar": 1000, "हज़ार": 1000, "हजार": 1000, "হাজার": 1000,
    "aayiram": 1000, "ஆயிரம்": 1000, "velu": 1000, "వెయ్యి": 1000,
    "saavira": 1000, "ಸಾವಿರ": 1000, "ആയിരം": 1000, "હજાર": 1000,
    "lakh": 100000, "lac": 100000, "lak": 100000, "लाख": 100000,
    "লক্ষ": 100000, "லட்சம்": 100000, "లక్ష": 100000, "ಲಕ್ಷ": 100000,
    "ലക്ഷം": 100000, "લાખ": 100000,
    "crore": 10000000, "karod": 10000000, "करोड़": 10000000,
}

FRACTIONS = {
    "dedh": 1.5, "dedha": 1.5, "डेढ़": 1.5,
    "dhai": 2.5, "dhaai": 2.5, "ढाई": 2.5,
    "sava": 1.25, "sawa": 1.25, "सवा": 1.25,
    "paune": 0.75, "pone": 0.75, "पौने": 0.75,
    "adha": 0.5, "aadha": 0.5, "aadhi": 0.5, "आधा": 0.5, "आधी": 0.5,
}

HALF_PREFIX = {"sarhe", "sadhe", "साढ़े", "साढे"}

# --------------------------------------------------------------------------- #
# Vocabulary
# --------------------------------------------------------------------------- #

MONTH_WORDS = {
    "month", "months", "mahine", "mahina", "maheene", "mahiney", "mah",
    "महीने", "महीना", "माह", "மாதம்", "నెల", "মাস", "ತಿಂಗಳು", "മാസം", "મહિનો",
}
YEAR_WORDS = {
    "year", "years", "yr", "saal", "sal", "साल", "वर्ष", "வருடம்", "ஆண்டு",
    "సంవత్సరం", "বছর", "ವರ್ಷ", "വർഷം", "વર્ષ",
}
WARRANTY_WORDS = {
    "warranty", "warrenty", "warenty", "warrante", "guarantee", "gurantee",
    "वारंटी", "वॉरंटी", "गारंटी", "வாரண்டி", "వారంటీ", "ওয়ারেন্টি",
}

CURRENCY = {
    "rs", "rupees", "rupaye", "rupay", "rupaya", "rupaiya", "inr", "only",
    "रुपये", "रुपए", "रुपया", "रुपयों", "টাকা", "taka", "ரூபாய்", "రూపాయలు",
}

QTY_UNITS = {
    "piece", "pieces", "pcs", "pc", "nag", "nos", "unit", "units", "item",
    "items", "pkt", "packet", "pack", "box", "boxes", "set", "sets", "bottle",
    "bottles", "pair", "pairs", "jodi", "dozen", "darjan", "kg", "kgs", "kilo",
    "kilos", "gram", "grams", "gm", "gms", "meter", "meters", "metre",
    "metres", "mtr", "feet", "foot", "ft", "inch", "inches", "litre",
    "litres", "liter", "liters", "ltr", "bag", "bags", "bori", "roll",
    "rolls", "thaan", "plate", "plates",
    "नग", "पीस", "सेट", "बोतल", "किलो", "मीटर", "फीट", "लीटर", "डिब्बा", "पैकेट",
    "जोड़ी",
}

QTY_CUES = {
    "qty", "quantity", "kitne", "kitna", "kitni", "कितने", "कितना", "कितनी",
}

PAYMENT_WORDS = {
    "udhaar", "udhar", "udhari", "baaki", "baki", "bakaya", "paisa", "paise",
    "pay", "paid", "payment", "advance", "diya", "diye", "denge", "dega",
    "dena", "jama", "jamaa", "cash", "nakad", "naqad", "credit", "pending",
    "bhugtan", "di", "de", "उधार", "बाकी", "बकाया", "पैसा", "पैसे", "दिया", "दिए",
    "देंगे", "देगा", "दी", "दे", "जमा", "नकद", "भुगतान", "एडवांस", "अग्रिम",
    "पेमेंट", "पेमेन्ट", "peyment", "pement",
}

TOTAL_WORDS = {
    "total", "totals", "grand", "kul", "jumla", "sum", "टोटल", "कुल", "जमा",
}

# Trade nouns and work verbs, mapped to clean English for the bill.
WORD_MAP = {
    # electrical / plumbing
    "pankha": "fan", "पंखा": "fan", "पंखे": "fan", "फैन": "fan",
    "மின்விசிறி": "fan", "ফ্যান": "fan",
    "ఫ్యాన్": "fan", "ಫ್ಯಾನ್": "fan", "ഫാൻ": "fan", "ફેન": "fan",     "fan": "fan", "fans": "fan", "faens": "fan", "phains": "fan", "fains": "fan",
    "फैंस": "fan", "फैन्स": "fan", "फ़ैन": "fan",
    # common appliance brands stay on the bill
    "bajaj": "Bajaj", "बजाज": "Bajaj", "havells": "Havells", "हैवेल्स": "Havells",
    "crompton": "Crompton", "क्रॉम्प्टन": "Crompton", "anchor": "Anchor",
    "एंकर": "Anchor", "polycab": "Polycab", "पॉलीकैब": "Polycab",
    "finolex": "Finolex", "फिनोलेक्स": "Finolex", "usha": "Usha", "उषा": "Usha",
    "orient": "Orient", "ओरिएंट": "Orient", "whirlpool": "Whirlpool",
    "cooler": "cooler", "कूलर": "cooler",
    "motor": "motor", "मोटर": "motor", "மோட்டார்": "motor", "মোটর": "motor",
    "మోటారు": "motor", "ಮೋಟಾರ್": "motor", "മോട്ടോർ": "motor", "મોટર": "motor",
    "pump": "pump", "पंप": "pump",
    "wiring": "wiring", "वायरिंग": "wiring", "வயரிங்": "wiring",
    "ওয়্যারিং": "wiring", "વાયરિંગ": "wiring",
    "wire": "wire", "taar": "wire", "तार": "wire", "கம்பி": "wire",
    "তার": "wire", "వైరు": "wire", "ತಂತಿ": "wire", "വയർ": "wire",
    "switch": "switch", "स्विच": "switch",
    "board": "board", "बोर्ड": "board", "বোর্ড": "board",
    "bulb": "bulb", "बल्ब": "bulb",
    "light": "light", "लाइट": "light", "விளக்கு": "light", "লাইট": "light",
    "holder": "holder", "होल्डर": "holder",
    "pipe": "pipe", "पाइप": "pipe", "குழாய்": "pipe",
    "nal": "tap", "नल": "tap", "tap": "tap",
    "paani": "water", "पानी": "water",
    "chappal": "slipper", "चप्पल": "slipper",
    # household repairs
    "door": "door", "darwaza": "door", "दरवाजा": "door", "दरवाज़ा": "door",
    "lock": "lock", "taala": "lock", "ताला": "lock",
    "wall": "wall", "deewar": "wall", "दीवार": "wall",
    "paint": "paint", "पेंट": "paint",
    "chair": "chair", "kursi": "chair", "कुर्सी": "chair",
    "table": "table", "mez": "table", "मेज": "table", "मेज़": "table",
    "bed": "bed", "palang": "bed", "पलंग": "bed",
    "almari": "cupboard", "अलमारी": "cupboard",
    "fridge": "fridge", "फ्रिज": "fridge",
    "ac": "AC", "एसी": "AC", "tv": "TV", "टीवी": "TV",
    "mobile": "mobile", "मोबाइल": "mobile",
    "charger": "charger", "चार्जर": "charger",
    "battery": "battery", "बैटरी": "battery",
    "inverter": "inverter", "इन्वर्टर": "inverter",
    "geyser": "geyser", "गीजर": "geyser",
    "gas": "gas", "गैस": "gas",
    "chulha": "stove", "चूल्हा": "stove",
    "bartan": "utensil", "बर्तन": "utensil",
    "kapda": "cloth", "कपड़ा": "cloth",
    "joota": "shoe", "जूता": "shoe",
    "bag": "bag", "बैग": "bag",
    "bike": "bike", "बाइक": "bike", "car": "car", "कार": "car",
    "gaadi": "vehicle", "गाड़ी": "vehicle", "cycle": "cycle", "साइकिल": "cycle",
    "meter": "meter", "मीटर": "meter", "மீட்டர்": "meter", "মিটার": "meter",
    # work verbs
    "theek": "repair", "thik": "repair", "theekh": "repair", "ठीक": "repair",
    "marammat": "repair", "मरम्मत": "repair", "repair": "repair",
    "रिपेयर": "repair", "பழுது": "repair", "மரம்மத்": "repair",
    "মেরামত": "repair", "మరమ్మత్తు": "repair", "ದುರಸ್ತಿ": "repair",
    "നന്നാക്കൽ": "repair", "રિપેરિંગ": "repair",
    "fitting": "fitting", "फिटिंग": "fitting", "বসানো": "fitting",
    "service": "service", "सर्विस": "service",
    "replacement": "replacement", "badla": "replacement", "badal": "replacement",
    "बदला": "replacement", "बदल": "replacement",
    "majduri": "labour", "mazdoori": "labour", "मजदूरी": "labour",
    "labour": "labour", "labor": "labour", "लेबर": "labour", "வேலை": "labour",
    "పని": "labour",
    "kiraya": "rent", "किराया": "rent",
    "safai": "cleaning", "सफाई": "cleaning", "saaf": "cleaning", "साफ": "cleaning",
    "rangai": "painting", "रंगाई": "painting", "painting": "painting",
    "silai": "stitching", "सिलाई": "stitching",
    "kaam": "", "काम": "",
}

STOPWORDS = {
    "a", "an", "the", "of", "for", "to", "from", "with", "in", "on", "at",
    "is", "are", "was", "were", "it", "its", "this", "that", "these", "those",
    "i", "we", "you", "he", "she", "they", "my", "our", "your", "his", "her",
    "their", "me", "us", "them", "also", "please", "pls", "plz", "ok", "okay",
    "sir", "madam", "ji", "bhai", "bhaiya", "didi", "and", "then", "aur",
    "phir", "plus", "add", "jodo", "jod", "jodkar", "total", "bill", "parchi",
    "just", "per", "each", "rate", "price", "cost", "amount", "some", "more",
    # Hindi / Hinglish particles
    "ka", "ki", "ke", "ko", "se", "me", "mein", "par", "pe", "liye", "wala",
    "wali", "wale", "hai", "hain", "ha", "tha", "the", "thi", "hoga", "hogi",
    "honge", "gaya", "gayi", "gaye", "raha", "rahi", "rahe", "karke", "karna",
    "karne", "kar", "kiya", "kiye", "karo", "karwa", "karwaya", "deta", "deti",
    "lagaya", "lagaye", "lagana", "lagi", "laga", "hua", "hui", "hue", "bhi",
    "hi", "to", "toh", "bas", "ab", "abhi", "aaj", "kal", "parso", "subah",
    "shaam", "sham", "raat", "din", "koi", "kuch", "sab", "sare", "saare",
    "sara", "sabka", "sabki", "sabke", "chahiye", "ho", "lagta", "naya",
    "poora", "pura", "poori", "lagega", "rakh", "rakho", "lo", "di", "de",
    "kiye", "dukaan", "shop", "prati", "baad", "hoga",
    "naam", "name", "phone", "mobile", "number", "customer", "discount",
    "maine", "mainne", "mai", "main", "humne", "hum", "isne", "usne", "ne",
    "bola", "kaha", "bataya", "sell", "sold", "sel", "bech", "becha", "beche",
    "praisa", "praiz", "praice", "keemat", "kimat",
    "chhoot", "amount", "grand", "grandtotal", "baaki", "balance", "due",
    "aa", "आ",
    # Devanagari particles
    "का", "की", "के", "को", "से", "में", "पर", "और", "फिर", "है", "हैं", "था",
    "थे", "गया", "गई", "कर", "किया", "करके", "दिया", "दिए", "देना", "लगाया",
    "भी", "ही", "तो", "अभी", "आज", "कल", "सुबह", "शाम", "रात", "दिन", "कुल",
    "बिल", "पर्ची", "वाला", "वाली", "वाले", "लिए", "बना", "बनाओ", "दो", "कोई",
    "कुछ", "सब", "पूरा", "पूरी", "भैया", "जी", "लगेगा", "रख", "रखो", "लो",
    "दी", "दे", "किए", "किये", "दुकान", "प्रति", "बाद", "पेमेंट", "टोटल",
    "रकम", "कीमत", "दाम", "रेट", "नाम", "नंबर", "फोन", "मोबाइल", "ग्राहक",
    "क्वांटिटी", "मात्रा", "छूट", "बैलेंस",
    "मैंने", "मैने", "हमने", "इसने", "उसने", "ने", "बेचा", "बेचे", "बोला",
    "कहा", "प्राइस", "प्राइज़", "कस्टमर", "सेल", "सैल",
}

ACRONYMS = {"ac", "tv", "ups", "mcb", "led", "cfl", "pc", "lcd", "ro"}

NOTE_PREFIXES = [
    ("please", "note"), ("note", "likh", "dena"), ("note", "likh", "do"),
    ("likh", "dena"), ("likh", "do"), ("likhna",), ("bata", "dena"),
    ("batana",), ("dhyaan", "rakhna"), ("dhyan", "rakhna"),
    ("yaad", "rakhna"), ("mention",), ("नोट",), ("नोट", "लिख", "देना"),
    ("लिख", "देना"), ("बता", "देना"), ("ध्यान", "रखना"),
]

_NUM_RE = re.compile(r"\d+(?:\.\d+)?")
_UDAAR_RE = re.compile(
    r"\budhaar\b|\budhar\b|\budhari\b|\bbaaki\b|\bbaki\b|\bbakaya\b|"
    r"\bpending\b|\bcredit\b|\bkhata\b|\bbaad me\b|\bbad me\b|"
    r"\bbaad mein\b|\bkal denge\b|\bkal dega\b|उधार|बाकी|बकाया|खाता|"
    r"பாக்கி|বাকি|బాకీ"
)
_PARTIAL_RE = re.compile(
    r"\baadha\b|\baadhe\b|\badha\b|\bhalf\b|\bpart\b|\badvance\b|"
    r"\bthora\b|\bthoda\b|\bkuch paisa\b|आधा|एडवांस|अग्रिम|அரை|অর্ধেক"
)
_PAID_RE = re.compile(
    r"\bpoora paisa\b|\bpura paisa\b|\bfull payment\b|\bpaid\b|"
    r"\bde diya\b|\bde diye\b|\bcash\b|\bnakad\b|\bnaqad\b|"
    r"पूरा पैसा|दे दिया|नकद|முழு"
)
_AMOUNT_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:rupaye|rupees|rs|रुपये|रुपए|taka|টাকা)?\s*"
    r"(?:de\s+diya|de\s+diye|diya|diye|jama|jamaa|advance|"
    r"दे\s+दिया|दिया|दिए|जमा|एडवांस)"
)
_TOTAL_RE = re.compile(
    r"(?:grand\s+total|total|totals|kul|jumla|sum|टोटल|कुल|जमा)\s*"
    r"(?:ka|ki|ke|का|की|के)?\s*(\d+(?:\.\d+)?)"
)
_PHONE_RE = re.compile(r"(?:\+?91[\s-]?)?([6-9]\d{9})\b")
_NAME_RE = re.compile(
    r"(?:customer\s+ka\s+naam|naam|name)\s+(?:hai\s+)?"
    r"([a-zA-Z\u0900-\u097F]+\s+[a-zA-Z\u0900-\u097F]+|[a-zA-Z\u0900-\u097F]+)"
)
# "Amol naam ke customer" - the name is spoken *before* the word naam.
_NAME_BEFORE = re.compile(
    r"(?<![a-zA-Z\u0900-\u097F])([a-zA-Z\u0900-\u097F]{3,})\s+(?:naam|नाम)\b"
)
# "sharma ji ka cooler" - the polite form names the customer.
_NAME_JI = re.compile(r"(?<![a-zA-Z\u0900-\u097F])([a-zA-Z\u0900-\u097F]{3,})\s+(?:ji|जी)\b")

_CLAUSE_SPLIT = re.compile(
    r"[;,|।\n]+|\.\s+|"
    r"\s+(?:then|and\s+then|phir|uske\s+baad|iske\s+baad|aur|and|plus|also|"
    r"doosra|dusra|next|uske\s+bad|iske\s+bad|और|फिर|तथा|उसके\s+बाद|"
    r"এবং|மற்றும்|మరియు|ಮತ್ತು|ഒപ്പം|અને|ਅਤੇ)\s+",
    re.IGNORECASE,
)

_SCRIPTS = [
    ("\u0900", "\u097f", "Hindi"),
    ("\u0980", "\u09ff", "Bengali"),
    ("\u0a00", "\u0a7f", "Punjabi"),
    ("\u0a80", "\u0aff", "Gujarati"),
    ("\u0b00", "\u0b7f", "Odia"),
    ("\u0b80", "\u0bff", "Tamil"),
    ("\u0c00", "\u0c7f", "Telugu"),
    ("\u0c80", "\u0cff", "Kannada"),
    ("\u0d00", "\u0d7f", "Malayalam"),
]


# --------------------------------------------------------------------------- #
# Text + number helpers
# --------------------------------------------------------------------------- #

def _clean_text(text: str) -> str:
    text = (text or "").translate(_DIGIT_TABLE).replace("₹", " rs ")
    text = text.replace("\u2019", "'").replace("।", ".")
    text = re.sub(r"(\d+(?:\.\d+)?)\s*[kK]\b", lambda m: str(int(float(m.group(1)) * 1000)), text)
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _tokens(text: str) -> list[str]:
    """Split keeping Indic matras (which Python's \\w would drop)."""
    tokens: list[str] = []
    buf: list[str] = []
    for ch in text:
        cat = unicodedata.category(ch)
        keep = cat[0] in ("L", "M") or cat == "Nd" or (ch == "." and buf and buf[-1].isdigit())
        if keep:
            buf.append(ch)
        elif buf:
            tokens.append("".join(buf))
            buf = []
    if buf:
        tokens.append("".join(buf))
    return [t.lower() for t in tokens]


def _is_number(token: str) -> bool:
    return bool(_NUM_RE.fullmatch(token))


def _fmt_num(value: float) -> str:
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _read_number(tokens: list[str], start: int) -> tuple[float | None, int]:
    """Read one spoken number ("paanch sau", "dedh hazaar", "2.5k") from tokens."""
    total = 0.0
    current = 0.0
    seen = False
    half = False
    i = start
    while i < len(tokens):
        tok = tokens[i]
        if tok in HALF_PREFIX and not seen:
            half = True
            i += 1
            continue
        if tok in FRACTIONS:
            current += FRACTIONS[tok]
            seen = True
            i += 1
            continue
        if tok in MULTIPLIERS:
            mult = MULTIPLIERS[tok]
            base = current if current else 1.0
            if mult >= 1000:
                total += base * mult
                current = 0.0
            else:
                current = base * mult
            seen = True
            i += 1
            continue
        if tok in NUM_WORDS:
            current += NUM_WORDS[tok] + (0.5 if half else 0.0)
            half = False
            seen = True
            i += 1
            continue
        if _is_number(tok):
            if seen:
                break
            value = float(tok) + (0.5 if half else 0.0)
            half = False
            current += value
            seen = True
            i += 1
            continue
        break
    if not seen:
        return None, start
    return total + current, i


_VERB_BEFORE_DO = {
    "kar", "karo", "कर", "करो", "de", "दे", "bata", "बता", "le", "ले", "sun",
    "सुन", "dekh", "देख", "rakh", "रख", "bol", "बोल", "dena", "देना", "chal",
    "चल", "jaldi", "जल्दी", "bhi", "भी", "ab", "अब", "please", "zara", "जरा",
}


def _merge_numbers(tokens: list[str]) -> list[str]:
    """Replace every spoken number phrase with plain digits."""
    out: list[str] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        prev = out[-1] if out else ""
        if tok in ("do", "दो") and (prev in _VERB_BEFORE_DO or i == len(tokens) - 1):
            out.append(tok)
            i += 1
            continue
        numberish = (
            tok in NUM_WORDS or tok in MULTIPLIERS or tok in FRACTIONS
            or tok in HALF_PREFIX or _is_number(tok)
        )
        if numberish:
            value, nxt = _read_number(tokens, i)
            if value is not None and nxt > i:
                out.append(_fmt_num(value))
                i = nxt
                continue
        out.append(tok)
        i += 1
    return out


def _split_clauses(text: str) -> list[str]:
    parts = _CLAUSE_SPLIT.split(text)
    return [p.strip(" .,-") for p in parts if p and p.strip(" .,-")]


def _title(name: str) -> str:
    words = []
    for word in name.split():
        if word.lower() in ACRONYMS:
            words.append(word.upper())
        elif word.isupper() and len(word) > 1:
            words.append(word)
        else:
            words.append(word[:1].upper() + word[1:])
    return " ".join(words)


def _clean_name(tokens: list[str]) -> str:
    out: list[str] = []
    for tok in tokens:
        if _is_number(tok) or tok in CURRENCY or tok in QTY_UNITS or tok in QTY_CUES:
            continue
        if tok in PAYMENT_WORDS:
            continue
        mapped = WORD_MAP.get(tok, tok)
        if not mapped or mapped in STOPWORDS:
            continue
        if mapped not in out:
            out.append(mapped)
    name = " ".join(out)
    if name and not name.isascii():
        name = to_latin(name)
    return _title(name)


def _split_warranty(tokens: list[str]) -> tuple[list[str], int]:
    """Pull "6 months warranty" out of a clause and return what is left."""
    if not any(tok in WARRANTY_WORDS for tok in tokens):
        return tokens, 0
    out: list[str] = []
    months = 0
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if _is_number(tok):
            for j in range(i + 1, min(i + 3, len(tokens))):
                if tokens[j] in MONTH_WORDS:
                    months = int(round(float(tok)))
                    i = j + 1
                    break
                if tokens[j] in YEAR_WORDS:
                    months = int(round(float(tok) * 12))
                    i = j + 1
                    break
            else:
                out.append(tok)
                i += 1
            continue
        if tok in WARRANTY_WORDS or tok in MONTH_WORDS or tok in YEAR_WORDS:
            i += 1
            continue
        out.append(tok)
        i += 1
    return out, min(months, 120)


def _strip_note_prefix(tokens: list[str]) -> list[str] | None:
    for prefix in sorted(NOTE_PREFIXES, key=len, reverse=True):
        if tuple(tokens[: len(prefix)]) == prefix:
            rest = tokens[len(prefix):]
            if rest and rest[0] in ("ki", "that", ":", "कि"):
                rest = rest[1:]
            return rest
    return None


def _plausible_name(name: str) -> bool:
    """Reject one-letter or empty noise that speech recognition often produces."""
    words = name.split()
    if not words or len("".join(words)) < 3:
        return False
    return any(len(word) >= 3 or word.lower() in ACRONYMS for word in words)


_WORK_ONLY = {
    "repair", "fitting", "service", "replacement", "labour", "rent",
    "cleaning", "painting", "stitching",
}

_OWED_WORDS = {
    "udhaar", "udhar", "udhari", "baaki", "baki", "bakaya", "pending",
    "credit", "denge", "dega", "dena", "उधार", "बाकी", "बकाया", "देंगे", "देगा",
}

NOTE_ENGLISH = (
    (
        ("delivery", "deliver", "डिलीवरी", "डिलीवर"),
        ("payment", "paisa", "पेमेंट", "पैसा", "बाकी", "baaki", "bacha", "बचा", "बची"),
        "Balance payment on delivery.",
    ),
    (
        ("fitting", "फिटिंग"),
        ("include", "included", "free", "साथ", "saath"),
        "Fitting included in the bill.",
    ),
)


def _key_tokens(name: str) -> set[str]:
    return {
        tok for tok in _tokens(name)
        if tok not in STOPWORDS and tok not in PAYMENT_WORDS and not _is_number(tok)
    }


def _valid_name(word: str) -> bool:
    low = word.lower()
    return (
        len(word) >= 3
        and low not in STOPWORDS
        and low not in NUM_WORDS
        and low not in MULTIPLIERS
        and low not in MONTH_WORDS
        and low not in YEAR_WORDS
        and low not in WORD_MAP
        and low not in PAYMENT_WORDS
    )


def _who(text: str) -> tuple[str, str, tuple[int, int] | None]:
    """Pull the customer name and phone out of the sentence (name is optional)."""
    phone_match = _PHONE_RE.search(text)
    phone = phone_match.group(1) if phone_match else ""
    for pattern in (_NAME_BEFORE, _NAME_RE, _NAME_JI):
        match = pattern.search(text)
        if match and _valid_name(match.group(1)):
            return _title(match.group(1)), phone, (match.start(), match.end())
    return "", phone, None


def _payment_amount(tokens: list[str]) -> tuple[bool, float | None]:
    """Is this clause money-talk rather than goods? If so, how much was paid?"""
    if not any(tok in PAYMENT_WORDS for tok in tokens):
        return False, None
    if any(tok in WORD_MAP and WORD_MAP[tok] not in _WORK_ONLY for tok in tokens):
        return False, None
    if any(tok in _OWED_WORDS for tok in tokens) or _UDAAR_RE.search(" ".join(tokens)):
        return True, None
    numbers = [float(tok) for tok in tokens if _is_number(tok)]
    return True, numbers[0] if len(numbers) == 1 and numbers[0] >= 1 else None


def _absorb(fragments: list[dict[str, Any]], name: str, qty: float | None, price: float | None) -> None:
    """Add a fragment, or fold it into the item it clearly belongs to.

    This is what keeps "paanch bajaj ke fan ... 500 par fan ki price hai" as one
    row (Bajaj Fan, 5 x 500) instead of two junk rows.
    """
    name = (name or "").strip()
    if not name:
        if price is None:
            return
        for back in reversed(fragments):
            if back["unit_price"] is None:
                # "teen chair, ek hazaar pachaas" is the line total, not the rate.
                amount = qty if qty and qty != 1 else back.get("quantity") or 1.0
                if amount >= 2 and price >= amount * 10:
                    price = round(price / amount, 2)
                back["unit_price"] = price
                if qty and qty != 1:
                    back["quantity"] = qty
                return
        fragments.append({"name": "", "quantity": qty or 1.0, "unit_price": price})
        return

    keys = _key_tokens(name)
    for back in reversed(fragments):
        other = _key_tokens(back["name"])
        if other and keys and not (other & keys):
            continue
        if len(name) > len(back["name"]):
            back["name"] = name
        if qty and qty != 1:
            back["quantity"] = qty
        elif not back.get("quantity"):
            back["quantity"] = qty or 1.0
        if price is not None and back["unit_price"] is None:
            back["unit_price"] = price
        return
    fragments.append({"name": name, "quantity": qty or 1.0, "unit_price": price})


def _note_text(tokens: list[str]) -> str:
    for need, also, english in NOTE_ENGLISH:
        if any(word in tokens for word in need) and any(word in tokens for word in also):
            return english
    text = " ".join(tokens).strip(" ,.-")
    return text[:1].upper() + text[1:] if text else ""


def _split_runs(tokens: list[str]) -> list[list[str]]:
    """Split "fan 500 wiring 300 labour 200" into one segment per price."""
    nums = [i for i, t in enumerate(tokens) if _is_number(t)]
    if len(nums) < 2:
        return [tokens]

    cuts: list[int] = []
    for pos, idx in enumerate(nums[:-1]):
        start = cuts[-1] + 1 if cuts else 0
        before = tokens[start:idx]
        between = tokens[idx + 1:nums[pos + 1]]
        follows_unit = idx + 1 < len(tokens) and tokens[idx + 1] in QTY_UNITS
        previous = tokens[idx - 1] if idx else ""
        if (
            any(not _is_number(t) for t in before)
            and any(not _is_number(t) for t in between)
            and not follows_unit
            and previous not in QTY_CUES
        ):
            cuts.append(idx)

    if not cuts:
        return [tokens]
    segments: list[list[str]] = []
    start = 0
    for cut in cuts:
        segments.append(tokens[start:cut + 1])
        start = cut + 1
    segments.append(tokens[start:])
    return [s for s in segments if s]


def _extract_item(tokens: list[str]) -> dict[str, Any] | None:
    """Build one item from a clause of tokens (numbers already in digits)."""
    numbers = [(i, float(tok)) for i, tok in enumerate(tokens) if _is_number(tok)]
    if not numbers:
        return None

    qty: float | None = None
    qty_idx: int | None = None

    # "qty 3", "kitne 3"
    for i, tok in enumerate(tokens):
        if tok in QTY_CUES:
            for j in range(i + 1, min(i + 4, len(tokens))):
                if _is_number(tokens[j]):
                    qty, qty_idx = float(tokens[j]), j
                    break
            if qty_idx is not None:
                break

    # "3 piece", "4 meter"
    if qty_idx is None:
        for i, tok in enumerate(tokens):
            if _is_number(tok) and i + 1 < len(tokens) and tokens[i + 1] in QTY_UNITS:
                qty, qty_idx = float(tok), i
                break

    # "x 3"
    if qty_idx is None:
        for i, tok in enumerate(tokens):
            if tok == "x" and i + 1 < len(tokens) and _is_number(tokens[i + 1]):
                qty, qty_idx = float(tokens[i + 1]), i + 1
                break

    # Number in front of the item: "2 fan 500"
    if qty_idx is None and len(numbers) >= 2:
        first_idx, first_val = numbers[0]
        if first_idx == 0 and first_val <= 99 and first_val == int(first_val):
            qty, qty_idx = first_val, first_idx
        elif first_val <= 30 and numbers[1][1] >= first_val * 20:
            qty, qty_idx = first_val, first_idx

    if qty is not None and (qty <= 0 or qty > 999 or qty != int(qty)):
        qty, qty_idx = None, None

    if qty_idx is None and len(numbers) == 1:
        idx, value = numbers[0]
        after = tokens[idx + 1:]
        product_after = any(
            t in WORD_MAP and WORD_MAP[t] not in _WORK_ONLY for t in after[:4]
        )
        if (
            value <= 99
            and value == int(value)
            and product_after
            and not any(t in CURRENCY for t in tokens)
        ):
            # "paanch bajaj ke fan" / "3 chair stitching": quantity now, rate later.
            return {"name": _clean_name(tokens), "quantity": value, "unit_price": None}

    prices = [(i, value) for i, value in numbers if i != qty_idx]
    if not prices:
        # quantity only, the price probably comes in the next breath
        return {"name": _clean_name(tokens), "quantity": qty or 1.0, "unit_price": None}

    price: float | None = None
    price_idx = prices[-1][0]
    for i, value in prices:
        nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
        prv = tokens[i - 1] if i > 0 else ""
        if nxt in CURRENCY or prv in CURRENCY:
            price, price_idx = value, i
            break
    if price is None:
        price = prices[-1][1]

    # A rate under one rupee is always misheard speech, never a real line item.
    if price < 1:
        return None

    name = _clean_name([t for k, t in enumerate(tokens) if k not in (qty_idx, price_idx)])
    if name and not _plausible_name(name):
        return None
    return {"name": name, "quantity": qty or 1.0, "unit_price": price}


def _detect_language(text: str) -> str:
    counts = []
    for start, end, label in _SCRIPTS:
        count = sum(1 for ch in text if start <= ch <= end)
        if count:
            counts.append((count, label))
    if counts:
        counts.sort(reverse=True)
        return counts[0][1]
    lowered = {tok for tok in _tokens(text)}
    if lowered & (set(NUM_WORDS) | set(MULTIPLIERS)):
        return "Hinglish"
    return "English"


def _payment(cue_text: str, number_text: str, total: float) -> dict[str, Any]:
    amount = None
    match = _AMOUNT_RE.search(number_text)
    if match:
        value = float(match.group(1))
        if value >= 1:
            amount = value

    if _UDAAR_RE.search(cue_text):
        status = "partial" if (_PARTIAL_RE.search(cue_text) or amount) else "udhaar"
    elif _PARTIAL_RE.search(cue_text) or amount:
        status = "paid" if _PAID_RE.search(cue_text) else "partial"
    else:
        status = "paid"

    if status == "paid":
        amount = None
    if status == "partial" and amount and total and amount >= total:
        status, amount = "paid", None
    return {"status": status, "amount_paid": amount if status == "partial" else None}


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #

def parse_bill(transcript: str) -> dict[str, Any]:
    """Understand a free-form spoken bill in any Indian language."""
    cleaned = _clean_text(transcript)
    customer, customer_phone, name_span = _who(cleaned)

    # The customer's name is not goods: keep it out of the item rows.
    work_text = cleaned
    if name_span:
        work_text = cleaned[: name_span[0]] + " " + cleaned[name_span[1]:]

    fragments: list[dict[str, Any]] = []
    notes: list[str] = []
    warranty_all = 0
    paid_amount: float | None = None

    for clause in _split_clauses(work_text):
        tokens = _merge_numbers(_tokens(clause))
        if not tokens:
            continue

        tokens, clause_warranty = _split_warranty(tokens)
        if clause_warranty and not _clean_name(tokens):
            warranty_all = max(warranty_all, clause_warranty)
            continue
        if not tokens:
            continue

        note = _strip_note_prefix(tokens)
        if note is not None:
            text = _note_text(note)
            if text:
                notes.append(text)
            continue

        # "2000 ka payment aa chuka hai" is money received, never a line item.
        is_payment, amount = _payment_amount(tokens)
        if is_payment:
            if amount is not None:
                paid_amount = amount
            continue

        # Trim trailing money talk ("... payment total 5000") so it never becomes a price.
        for index, tok in enumerate(tokens):
            if tok in TOTAL_WORDS:
                tokens = tokens[:index]
                break
        if not tokens:
            continue
        for index, tok in enumerate(tokens):
            if tok in PAYMENT_WORDS and not any(_is_number(t) for t in tokens[index:]):
                tokens = tokens[:index]
                break
        if not tokens:
            continue

        item_tokens = [t for t in tokens if t not in PAYMENT_WORDS]
        content = [
            t for t in item_tokens
            if not _is_number(t) and t not in STOPWORDS and t not in CURRENCY
        ]

        if not content:
            # A lone price ("1200", "500 rupaye") completes the item named just before.
            numbers = [t for t in item_tokens if _is_number(t)]
            if len(numbers) == 1:
                _absorb(fragments, "", None, float(numbers[0]))
            continue

        for segment in _split_runs(item_tokens):
            item = _extract_item(segment)
            if item is None:
                candidate = _clean_name(segment)
                if candidate and any(t in WORD_MAP for t in segment):
                    _absorb(fragments, candidate, None, None)
                elif any(not _is_number(t) and t not in STOPWORDS for t in segment):
                    notes.append(" ".join(segment))
                continue
            _absorb(fragments, item.get("name", ""), item.get("quantity"), item.get("unit_price"))

        if clause_warranty and fragments:
            fragments[-1]["warranty"] = clause_warranty

    items: list[dict[str, Any]] = [
        {
            "name": frag["name"],
            "quantity": float(frag["quantity"] or 1),
            "unit_price": float(frag["unit_price"]),
            "warranty_months": int(min(frag.get("warranty") or warranty_all or 0, 120)),
        }
        for frag in fragments
        if frag["name"] and frag["unit_price"] is not None and frag["unit_price"] >= 1
    ]

    if not items:
        # Last resort: still give a one-line bill instead of "I did not understand".
        fallback_tokens = [t for t in _tokens(cleaned) if t not in PAYMENT_WORDS]
        has_trade_word = any(t in WORD_MAP for t in fallback_tokens)
        has_price_cue = any(
            t in CURRENCY or t in ("ka", "ki", "ke") for t in fallback_tokens
        )
        fallback = None
        if has_trade_word or has_price_cue:
            fallback = _extract_item(_merge_numbers(fallback_tokens))
        if fallback and fallback.get("unit_price") is not None and fallback["unit_price"] >= 10:
            items.append({
                "name": fallback["name"] or "Work",
                "quantity": float(fallback["quantity"] or 1),
                "unit_price": float(fallback["unit_price"]),
                "warranty_months": int(min(warranty_all, 120)) if warranty_all else 0,
            })

    number_text = " ".join(_merge_numbers(_tokens(cleaned)))
    total = sum(item["quantity"] * item["unit_price"] for item in items)
    payment = (
        _payment(cleaned, number_text, total)
        if items else {"status": "paid", "amount_paid": None}
    )
    if items and paid_amount:
        if paid_amount + 0.5 >= total:
            payment = {"status": "paid", "amount_paid": None}
        else:
            payment = {"status": "partial", "amount_paid": round(paid_amount, 2)}

    total_hint = None
    hint_match = _TOTAL_RE.search(number_text)
    if hint_match:
        total_hint = float(hint_match.group(1))
    warning = ""
    if items and total_hint and abs(total - total_hint) > 0.5:
        warning = (
            f"Aapne total Rs. {total_hint:,.0f} bola, par items ka jod "
            f"Rs. {total:,.0f} hai - ek baar check kar lo."
        )

    understood = f"{len(items)} item(s)"
    if items:
        understood += f" · Rs. {total:,.0f} · {payment['status']}"

    return {
        "items": [
            {
                "name": i["name"],
                "quantity": i["quantity"],
                "unit_price": i["unit_price"],
                "warranty_months": i["warranty_months"],
            }
            for i in items
        ],
        "payment": payment,
        "notes": ". ".join(notes),
        "customer": customer,
        "customer_phone": customer_phone,
        "language": _detect_language(cleaned),
        "total_hint": total_hint,
        "warning": warning,
        "understood": understood,
        "transcript": cleaned,
    }


# --------------------------------------------------------------------------- #
# Latin rendering (reportlab's core fonts have no Indic glyphs)
# --------------------------------------------------------------------------- #

_DEV_CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh",
    "ष": "sh", "स": "s", "ह": "h", "ळ": "l", "क़": "q",
    "ख़": "kh", "ग़": "g", "ज़": "z", "ड़": "r", "ढ़": "rh", "फ़": "f",
}
_DEV_VOWELS = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo",
    "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "अं": "an", "अः": "ah",
}
_DEV_MATRAS = {
    "\u093e": "aa", "\u093f": "i", "\u0940": "ee", "\u0941": "u", "\u0942": "oo",
    "\u0943": "ri", "\u0947": "e", "\u0948": "ai", "\u094b": "o", "\u094c": "au",
    "\u0902": "n", "\u0901": "n", "\u0903": "h",
}
_DEV_VIRAMA = "\u094d"


def _devanagari_to_latin(text: str) -> str:
    out: list[str] = []
    i = 0
    while i < len(text):
        ch = text[i]
        nxt = text[i + 1] if i + 1 < len(text) else ""
        if ch in _DEV_CONSONANTS:
            out.append(_DEV_CONSONANTS[ch])
            if nxt == _DEV_VIRAMA:
                i += 2
                continue
            if nxt in _DEV_MATRAS:
                out.append(_DEV_MATRAS[nxt])
                i += 2
                continue
            out.append("a")
            i += 1
            continue
        if ch in _DEV_VOWELS:
            out.append(_DEV_VOWELS[ch])
            i += 1
            continue
        if ch in _DEV_MATRAS:
            out.append(_DEV_MATRAS[ch])
            i += 1
            continue
        if ch == _DEV_VIRAMA:
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def to_latin(text: str) -> str:
    """Render any Indian-script text as readable Latin, so the PDF stays clean."""
    if not text:
        return ""
    if text.isascii():
        return text
    words: list[str] = []
    for tok in text.split():
        if tok.isascii():
            words.append(tok)
            continue
        mapped = WORD_MAP.get(tok.lower())
        if mapped:
            words.append(mapped)
            continue
        if any("\u0900" <= ch <= "\u097f" for ch in tok):
            words.append(_devanagari_to_latin(tok))
            continue
        ascii_part = "".join(ch for ch in tok if ch.isascii())
        if ascii_part:
            words.append(ascii_part)
    return " ".join(words).strip()
