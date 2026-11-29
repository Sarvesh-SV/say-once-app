from __future__ import annotations

# ~300+ Hindi/Hinglish/English kirana synonyms mapped to canonical English item specs.
# Each entry: (canonical_name, default_unit, [(spoken_native, transliterated, lang), ...])
KIRANA_SEED_CATALOG: list[tuple[str, str, list[tuple[str, str, str]]]] = [
    ("Chana Dal", "kg", [("चना दाल", "chana dal", "hi"), ("चना", "chana daal", "hi"), ("बंगाल चना", "bengal gram", "hi"), ("chana dal", "chana dal", "en"), ("split bengal gram", "split bengal gram", "en"), ("harbara dal", "harbara dal", "mr")]),
    ("Toor Dal", "kg", [("तूर दाल", "toor dal", "hi"), ("अरहर दाल", "arhar dal", "hi"), ("तुवर दाल", "tuvar dal", "hi"), ("arhar", "arhar", "hi"), ("pigeon pea", "pigeon pea", "en"), ("tuar dal", "tuar dal", "hi")]),
    ("Moong Dal", "kg", [("मूंग दाल", "moong dal", "hi"), ("मूंग", "mung dal", "hi"), ("पीली मूंग", "peeli moong", "hi"), ("हरी मूंग", "hari moong", "hi"), ("green gram", "green gram", "en"), ("moog dal", "moog dal", "mr")]),
    ("Masoor Dal", "kg", [("मसूर दाल", "masoor dal", "hi"), ("लाल मसूर", "lal masoor", "hi"), ("masur dal", "masur dal", "hi"), ("red lentil", "red lentil", "en"), ("malka masoor", "malka masoor", "hi")]),
    ("Urad Dal", "kg", [("उड़द दाल", "urad dal", "hi"), ("काली दाल", "kali dal", "hi"), ("धोई दाल", "dhoi dal", "hi"), ("black gram", "black gram", "en"), ("udid dal", "udid dal", "mr")]),
    ("Rajma", "kg", [("राजमा", "rajma", "hi"), ("चित्रा राजमा", "chitra rajma", "hi"), ("लाल राजमा", "lal rajma", "hi"), ("kidney beans", "kidney beans", "en"), ("raajma", "raajma", "hi")]),
    ("Kabuli Chana", "kg", [("काबुली चना", "kabuli chana", "hi"), ("छोले", "chhole", "hi"), ("सफेद चना", "safed chana", "hi"), ("chickpeas", "chickpeas", "en"), ("chole", "chole", "hi")]),
    ("Kala Chana", "kg", [("काला चना", "kala chana", "hi"), ("देसी चना", "desi chana", "hi"), ("black chana", "black chana", "en"), ("harbara", "harbara", "mr")]),
    ("Sugar", "kg", [("चीनी", "cheeni", "hi"), ("शक्कर", "shakkar", "hi"), ("साखर", "sakhar", "mr"), ("chini", "chini", "hi"), ("white sugar", "white sugar", "en"), ("sugar", "sugar", "en")]),
    ("Jaggery", "kg", [("गुड़", "gud", "hi"), ("गूळ", "gul", "mr"), ("भेली", "bheli", "hi"), ("gur", "gur", "hi"), ("jaggery", "jaggery", "en"), ("gud", "gud", "en")]),
    ("Wheat Flour", "kg", [("आटा", "atta", "hi"), ("गेहूं का आटा", "gehu ka atta", "hi"), ("चक्की आटा", "chakki atta", "hi"), ("aata", "aata", "hi"), ("ashirvad atta", "aashirvaad atta", "en"), ("wheat flour", "wheat flour", "en")]),
    ("Basmati Rice", "kg", [("बासमती चावल", "basmati chawal", "hi"), ("बासमती", "basmati", "hi"), ("बिरयानी चावल", "biryani chawal", "hi"), ("basmati rice", "basmati rice", "en"), ("india gate basmati", "india gate basmati", "en")]),
    ("Regular Rice", "kg", [("चावल", "chawal", "hi"), ("सादा चावल", "sada chawal", "hi"), ("परमल चावल", "parmal chawal", "hi"), ("तंदूल", "tandul", "mr"), ("plain rice", "plain rice", "en"), ("kolam rice", "kolam rice", "en")]),
    ("Poha", "kg", [("पोहा", "poha", "hi"), ("चिवड़ा", "chiwda", "hi"), ("चूड़ा", "chura", "hi"), ("flattened rice", "flattened rice", "en"), ("kanda poha", "kanda poha", "mr")]),
    ("Suji", "kg", [("सूजी", "suji", "hi"), ("रवा", "rava", "hi"), ("sooji", "sooji", "hi"), ("semolina", "semolina", "en"), ("rawa", "rawa", "hi")]),
    ("Besan", "kg", [("बेसन", "besan", "hi"), ("चने का आटा", "chane ka atta", "hi"), ("gram flour", "gram flour", "en"), ("fortune besan", "fortune besan", "en")]),
    ("Maida", "kg", [("मैदा", "maida", "hi"), ("refined flour", "refined flour", "en"), ("all purpose flour", "all purpose flour", "en"), ("maidaa", "maidaa", "hi")]),
    ("Mustard Oil", "l", [("सरसों का तेल", "sarson ka tel", "hi"), ("कड़वा तेल", "kadwa tel", "hi"), ("राई का तेल", "rai ka tel", "hi"), ("mustard oil", "mustard oil", "en"), ("dhara mustard oil", "dhara mustard oil", "en")]),
    ("Refined Oil", "l", [("रिफाइंड तेल", "refined tel", "hi"), ("फॉर्च्यून तेल", "fortune oil", "en"), ("सनफ्लावर ऑयल", "sunflower oil", "en"), ("soya oil", "soybean oil", "en"), ("refined oil", "refined oil", "en")]),
    ("Groundnut Oil", "l", [("मूंगफली का तेल", "moongfali ka tel", "hi"), ("शेंगदाणा तेल", "shengdana tel", "mr"), ("peanut oil", "peanut oil", "en"), ("groundnut oil", "groundnut oil", "en")]),
    ("Coconut Oil", "ml", [("नारियल का तेल", "nariyal ka tel", "hi"), ("पैराशूट तेल", "parachute oil", "en"), ("khopra tel", "khopra tel", "mr"), ("coconut oil", "coconut oil", "en"), ("parachute", "parachute", "en")]),
    ("Ghee", "kg", [("घी", "ghee", "hi"), ("देसी घी", "desi ghee", "hi"), ("तूप", "tup", "mr"), ("amul ghee", "amul ghee", "en"), ("cow ghee", "cow ghee", "en")]),
    ("Salt", "pack", [("नमक", "namak", "hi"), ("टाटा नमक", "tata salt", "en"), ("मीठ", "meeth", "mr"), ("iodized salt", "iodized salt", "en"), ("tata namak", "tata namak", "hi")]),
    ("Black Salt", "pack", [("काला नमक", "kala namak", "hi"), ("सेंधा नमक", "sendha namak", "hi"), ("rock salt", "rock salt", "en"), ("black salt", "black salt", "en")]),
    ("Turmeric Powder", "pack", [("हल्दी", "haldi", "hi"), ("हल्दी पाउडर", "haldi powder", "hi"), ("हळद", "halad", "mr"), ("turmeric", "turmeric", "en"), ("haldee", "haldee", "hi")]),
    ("Red Chilli Powder", "pack", [("लाल मिर्च", "lal mirch", "hi"), ("मिर्ची पाउडर", "mirchi powder", "hi"), ("तिखट", "tikhat", "mr"), ("chilli powder", "chilli powder", "en"), ("kashmiri mirch", "kashmiri mirch", "hi")]),
    ("Coriander Powder", "pack", [("धनिया पाउडर", "dhaniya powder", "hi"), ("पिसा धनिया", "pisa dhaniya", "hi"), ("धने पूड", "dhane pud", "mr"), ("coriander powder", "coriander powder", "en"), ("dhania powder", "dhania powder", "hi")]),
    ("Cumin Seeds", "pack", [("जीरा", "jeera", "hi"), ("साबुत जीरा", "sabut jeera", "hi"), ("jira", "jira", "hi"), ("cumin", "cumin", "en"), ("jeeraa", "jeeraa", "hi")]),
    ("Mustard Seeds", "pack", [("राई", "rai", "hi"), ("सरसों", "sarson", "hi"), ("मोहरी", "mohari", "mr"), ("mustard seeds", "mustard seeds", "en"), ("kali sarson", "kali sarson", "hi")]),
    ("Garam Masala", "pack", [("गरम मसाला", "garam masala", "hi"), ("एवरेस्ट गरम मसाला", "everest garam masala", "en"), ("एमडीएच मसाला", "mdh masala", "en"), ("spices mix", "garam masala", "en"), ("kitchen king", "kitchen king", "en")]),
    ("Black Pepper", "pack", [("काली मिर्च", "kali mirch", "hi"), ("गोलकी", "golki", "hi"), ("मिरि", "miri", "mr"), ("black pepper", "black pepper", "en"), ("kali mirchi", "kali mirchi", "hi")]),
    ("Cardamom", "pack", [("इलायची", "elaichi", "hi"), ("हरी इलायची", "hari elaichi", "hi"), ("वेलची", "velchi", "mr"), ("cardamom", "cardamom", "en"), ("ilaychi", "ilaychi", "hi")]),
    ("Cloves", "pack", [("लौंग", "laung", "hi"), ("लवंग", "lavang", "mr"), ("cloves", "cloves", "en"), ("long", "long", "hi")]),
    ("Asafoetida", "pack", [("हींग", "hing", "hi"), ("heeng", "heeng", "hi"), ("asafoetida", "asafoetida", "en"), ("everest hing", "everest hing", "en")]),
    ("Tea Leaves", "pack", [("चाय पत्ती", "chai patti", "hi"), ("चहा पावडर", "chaha powder", "mr"), ("ताजमहल चाय", "taj mahal chai", "en"), ("red label", "red label tea", "en"), ("tata tea", "tata tea", "en")]),
    ("Coffee", "pack", [("कॉफी", "coffee", "hi"), ("नेस्कैफे", "nescafe", "en"), ("ब्रू कॉफी", "bru coffee", "en"), ("instant coffee", "coffee", "en"), ("kofi", "kofi", "hi")]),
    ("Milk", "l", [("दूध", "doodh", "hi"), ("अमूल दूध", "amul doodh", "en"), ("मदर डेयरी दूध", "mother dairy milk", "en"), ("full cream milk", "milk", "en"), ("dudh", "dudh", "hi")]),
    ("Curd", "pack", [("दही", "dahi", "hi"), ("अमूल दही", "amul dahi", "en"), ("ताक", "taak", "mr"), ("yogurt", "curd", "en"), ("dahee", "dahee", "hi")]),
    ("Paneer", "kg", [("पनीर", "paneer", "hi"), ("अमूल पनीर", "amul paneer", "en"), ("cottage cheese", "paneer", "en"), ("panir", "panir", "hi")]),
    ("Butter", "pack", [("मक्खन", "makkhan", "hi"), ("अमूल बटर", "amul butter", "en"), ("maska", "maska", "hi"), ("butter", "butter", "en"), ("makhan", "makhan", "hi")]),
    ("Bread", "pack", [("ब्रेड", "bread", "hi"), ("डबल रोटी", "double roti", "hi"), ("पाव", "pav", "mr"), ("white bread", "bread", "en"), ("brown bread", "brown bread", "en")]),
    ("Eggs", "pcs", [("अंडा", "anda", "hi"), ("अंडे", "ande", "hi"), ("egg", "egg", "en"), ("eggs", "eggs", "en"), ("aanda", "aanda", "hi")]),
    ("Parle-G", "pack", [("पार्ले जी", "parle g", "hi"), ("parle-g", "parle-g", "en"), ("parleg", "parleg", "en"), ("glucose biscuit", "parle g biscuit", "en")]),
    ("Marie Gold", "pack", [("मैरी गोल्ड", "marie gold", "hi"), ("marie biscuit", "marie biscuit", "en"), ("britannia marie", "britannia marie", "en"), ("mari", "mari", "hi")]),
    ("Good Day", "pack", [("गुड डे", "good day", "hi"), ("good day biscuit", "good day biscuit", "en"), ("butter biscuit", "good day", "en")]),
    ("Oreo", "pack", [("ओरियो", "oreo", "hi"), ("oreo biscuit", "oreo biscuit", "en"), ("chocolate biscuit", "oreo", "en")]),
    ("Maggi", "pack", [("मैगी", "maggi", "hi"), ("मैगी नूडल्स", "maggi noodles", "en"), ("2 minute noodles", "maggi", "en"), ("yippee", "yippee noodles", "en")]),
    ("Surf Excel", "pack", [("सर्फ एक्सेल", "surf excel", "hi"), ("सर्फ", "surf", "hi"), ("washing powder", "surf excel", "en"), ("detergent powder", "detergent", "en")]),
    ("Rin Bar", "pcs", [("रिन साबुन", "rin sabun", "hi"), ("रिन बार", "rin bar", "en"), ("कपड़े का साबुन", "kapde ka sabun", "hi"), ("vim bar", "rin", "en")]),
    ("Vim Bar", "pcs", [("विम बार", "vim bar", "hi"), ("बर्तन का साबुन", "bartan ka sabun", "hi"), ("vim gel", "vim", "en"), ("dishwash bar", "vim bar", "en")]),
    ("Lifebuoy Soap", "pcs", [("लाइफबॉय", "lifebuoy", "hi"), ("नहाने का साबुन", "nahane ka sabun", "hi"), ("lifebuoy soap", "lifebuoy soap", "en"), ("bath soap", "lifebuoy", "en")]),
    ("Lux Soap", "pcs", [("लक्स साबुन", "lux sabun", "hi"), ("lux soap", "lux soap", "en"), ("लक्स", "lux", "hi")]),
    ("Dettol Soap", "pcs", [("डेटॉल साबुन", "dettol sabun", "hi"), ("dettol", "dettol", "en"), ("antiseptic soap", "dettol soap", "en")]),
    ("Colgate", "pack", [("कोलगेट", "colgate", "hi"), ("टूथपेस्ट", "toothpaste", "hi"), ("मंजन", "manjan", "hi"), ("colgate paste", "colgate", "en")]),
    ("Clinic Plus", "pack", [("क्लिनिक प्लस", "clinic plus", "hi"), ("शैंपू", "shampoo", "hi"), ("shampoo pouch", "clinic plus shampoo", "en")]),
    ("Peanuts", "kg", [("मूंगफली", "moongfali", "hi"), ("शेंगदाणे", "shengdane", "mr"), ("mungfali", "mungfali", "hi"), ("peanuts", "peanuts", "en")]),
    ("Almonds", "kg", [("बादाम", "badam", "hi"), ("badaam", "badaam", "hi"), ("almonds", "almonds", "en")]),
    ("Cashews", "kg", [("काजू", "kaju", "hi"), ("cashew", "cashew", "en"), ("cashews", "cashews", "en")]),
    ("Raisins", "kg", [("किशमिश", "kishmish", "hi"), ("मनुका", "manuka", "mr"), ("raisins", "raisins", "en")]),
    ("Tamarind", "kg", [("इमली", "imli", "hi"), ("चिंच", "chinch", "mr"), ("tamarind", "tamarind", "en")]),
    ("Potato", "kg", [("आलू", "aloo", "hi"), ("बटाटा", "batata", "mr"), ("aalu", "aalu", "hi"), ("potato", "potato", "en")]),
    ("Onion", "kg", [("प्याज", "pyaz", "hi"), ("कांदा", "kanda", "mr"), ("pyaaz", "pyaaz", "hi"), ("onion", "onion", "en")]),
    ("Tomato", "kg", [("टमाटर", "tamatar", "hi"), ("टोमॅटो", "tomato", "mr"), ("tomato", "tomato", "en")]),
    ("Garlic", "kg", [("लहसुन", "lahsun", "hi"), ("लसूण", "lasun", "mr"), ("garlic", "garlic", "en")]),
    ("Ginger", "kg", [("अदरक", "adrak", "hi"), ("आलं", "aala", "mr"), ("ginger", "ginger", "en")]),
    ("Agarbatti", "pack", [("अगरबत्ती", "agarbatti", "hi"), ("धूप", "dhoop", "hi"), ("उदबत्ती", "udbatti", "mr"), ("incense sticks", "agarbatti", "en")]),
    ("Matchbox", "pack", [("माचिस", "machis", "hi"), ("माचिस की डिब्बी", "machis dibbi", "hi"), ("काडीपेटी", "kadipeti", "mr"), ("matchbox", "matchbox", "en")]),
    ("Papad", "pack", [("पापड़", "papad", "hi"), ("लिज्जत पापड़", "lijjat papad", "en"), ("papadam", "papad", "en")]),
    ("Pickle", "pack", [("अचार", "achar", "hi"), ("आम का अचार", "aam ka achar", "hi"), ("लोणचं", "loncha", "mr"), ("pickle", "pickle", "en")]),
    ("Haldiram Bhujia", "pack", [("भुजिया", "bhujia", "hi"), ("हल्दीराम भुजिया", "haldiram bhujia", "en"), ("नमकीन", "namkeen", "hi"), ("sev", "sev", "hi")]),
    ("Lays Chips", "pack", [("चिप्स", "chips", "hi"), ("लेज़ चिप्स", "lays chips", "en"), ("potato chips", "lays", "en")]),
    ("Cold Drink", "bottle", [("कोल्ड ड्रिंक", "cold drink", "hi"), ("कोक", "coke", "en"), ("पेप्सी", "pepsi", "en"), ("thums up", "thums up", "en")]),
    ("Soybean Chunks", "pack", [("सोयाबीन", "soyabean", "hi"), ("न्यूट्रेला", "nutrela", "en"), ("soya chunks", "soya chunks", "en")]),
    ("Sabudana", "kg", [("साबूदाना", "sabudana", "hi"), ("sago", "sago", "en")]),
    ("Vermicelli", "pack", [("सेवई", "sewai", "hi"), ("सेवइयां", "seviyan", "hi"), ("vermicelli", "vermicelli", "en")]),
    ("Baking Soda", "pack", [("मीठा सोडा", "meetha soda", "hi"), ("खाने का सोडा", "khane ka soda", "hi"), ("baking soda", "baking soda", "en")]),
]


def count_seed_synonyms() -> int:
    return sum(len(aliases) for _, _, aliases in KIRANA_SEED_CATALOG)


def get_seed_aliases_for_item_name(item_name: str) -> list[tuple[str, str, str]]:
    """Return known (spoken, transliterated, lang) aliases if item_name matches a seed entry."""
    needle = item_name.strip().lower()
    for canonical, _, aliases in KIRANA_SEED_CATALOG:
        if canonical.lower() == needle:
            return aliases
    return []
