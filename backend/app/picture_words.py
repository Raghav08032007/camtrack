"""Common Tamil and Hindi words for searching in photos, turned into English first.

The picture model knows both languages, but much less well than English (docs/DECISIONS.md has the numbers). Written by machine:
a native speaker should check it. Words that are not listed go to the model as they are.
"""

import re

_WORDS = {  # English: (Tamil forms, Hindi forms)
    "man": ("ஆண்", "ஆடவர்", "आदमी", "पुरुष"), "woman": ("பெண்", "औरत", "महिला"), "child": ("குழந்தை", "சிறுவன்", "சிறுமி", "बच्चा", "बच्चे", "बच्ची"),
    "person": ("நபர்", "ஒருவர்", "மனிதர்", "व्यक्ति", "इंसान"), "people": ("மக்கள்", "ஆட்கள்", "लोग", "लोगों"), "police": ("போலீஸ்", "காவலர்", "पुलिस"),
    "worker": ("தொழிலாளி", "ஊழியர்", "मज़दूर", "मजदूर", "कर्मचारी"), "crowd": ("கூட்டம்", "भीड़"),
    "car": ("கார்", "कार", "गाड़ी"), "motorcycle": ("மோட்டார் சைக்கிள்", "பைக்", "मोटरसाइकिल", "मोटरसाइकल", "बाइक"), "scooter": ("ஸ்கூட்டர்", "स्कूटर", "स्कूटी"),
    "bicycle": ("மிதிவண்டி", "சைக்கிள்", "साइकिल"), "truck": ("லாரி", "ட்ரக்", "ट्रक", "लॉरी"), "bus": ("பேருந்து", "பஸ்", "बस"), "auto rickshaw": ("ஆட்டோ", "ऑटो", "रिक्शा"),
    "van": ("வேன்", "वैन"), "train": ("ரயில்", "रेलगाड़ी", "ट्रेन"), "tractor": ("டிராக்டர்", "ट्रैक्टर"),
    "dog": ("நாய்", "कुत्ता", "कुत्ते"), "cat": ("பூனை", "बिल्ली"), "cow": ("மாடு", "பசு", "गाय"), "bird": ("பறவை", "चिड़िया", "पक्षी"), "monkey": ("குரங்கு", "बंदर"),
    "backpack": ("முதுகுப்பை", "पिट्ठू बैग", "पीठ पर बैग"), "bag": ("பை", "बैग", "थैला", "थैली"), "box": ("பெட்டி", "डिब्बा", "डिब्बे", "बक्सा", "पेटी"),
    "umbrella": ("குடை", "छाता", "छतरी"), "helmet": ("ஹெல்மெட்", "தலைக்கவசம்", "हेलमेट"), "cap": ("தொப்பி", "टोपी"), "glasses": ("கண்ணாடி", "चश्मा"),
    "mask": ("முகக்கவசம்", "मास्क"), "shirt": ("சட்டை", "कमीज़", "कमीज", "शर्ट"), "saree": ("சேலை", "புடவை", "साड़ी"), "uniform": ("சீருடை", "वर्दी"), "safety vest": ("பாதுகாப்பு உடை", "सेफ्टी जैकेट"),
    "phone": ("போன்", "கைபேசி", "फ़ोन", "फोन", "मोबाइल"), "laptop": ("மடிக்கணினி", "लैपटॉप"), "money": ("பணம்", "पैसा", "पैसे", "रुपये"), "bottle": ("பாட்டில்", "போத்தல்", "बोतल"),
    "chair": ("நாற்காலி", "कुर्सी"), "table": ("மேசை", "मेज़", "मेज", "टेबल"), "door": ("கதவு", "दरवाज़ा", "दरवाजा"), "ladder": ("ஏணி", "सीढ़ी"), "knife": ("கத்தி", "चाकू"),
    "fire": ("நெருப்பு", "தீ", "आग"), "smoke": ("புகை", "धुआँ", "धुआं"), "water": ("தண்ணீர்", "पानी"), "food": ("உணவு", "खाना"), "gas cylinder": ("சிலிண்டர்", "सिलेंडर", "सिलिंडर"),
    "shop": ("கடை", "दुकान"), "shop counter": ("கவுண்டர்", "काउंटर"), "road": ("சாலை", "தெரு", "सड़क"), "gate": ("வாசல்", "கேட்", "गेट", "फाटक"), "shelf": ("அலமாரி", "शेल्फ", "अलमारी"),
    "kitchen": ("சமையலறை", "रसोई"), "floor": ("தரை", "फ़र्श", "फर्श"), "stairs": ("படிக்கட்டு", "सीढ़ियाँ"), "vegetables": ("காய்கறி", "सब्ज़ी", "सब्जी"), "fruit": ("பழம்", "फल"),
    "red": ("சிவப்பு", "लाल"), "blue": ("நீல", "नीला", "नीली", "नीले"), "green": ("பச்சை", "हरा", "हरी", "हरे"), "yellow": ("மஞ்சள்", "पीला", "पीली", "पीले"),
    "white": ("வெள்ளை", "सफ़ेद", "सफेद"), "black": ("கருப்பு", "கறுப்பு", "काला", "काली", "काले"), "orange": ("ஆரஞ்சு", "नारंगी"), "pink": ("இளஞ்சிவப்பு", "गुलाबी"), "brown": ("பழுப்பு", "भूरा", "भूरी"),
    "carrying": ("எடுத்துச் செல்லும்", "சுமக்கும்", "उठाए", "उठाया"), "sitting": ("உட்கார்ந்து", "அமர்ந்து", "बैठा", "बैठी", "बैठे"), "running": ("ஓடும்", "दौड़ता", "दौड़ते"), "sleeping": ("தூங்கும்", "सोता", "सोते"),
}
_SMALL = {"வைத்திருப்பவர்", "நிற", "நிறம்", "रंग", "உள்ள", "அணிந்த", "ஒரு", "மற்றும்", "वाला", "वाली", "वाले", "एक", "और", "का", "की", "के", "में", "पर", "को", "हुए", "हुआ", "हुई", "पहने", "से", "है", "हैं"}
_FORMS = {form: en for en, forms in _WORDS.items() for form in forms}
_LONGEST_FIRST = sorted(_FORMS, key=len, reverse=True)
_OTHER = re.compile(r"[\u0900-\u097f\u0b80-\u0bff]")
_VOWEL = re.compile(r"[\u0bbe-\u0bcc]")  # Tamil vowel signs


def _one(word: str) -> str:
    """The English for one word, or the word itself. Tamil joins endings to words: காரில் is "in the car"."""
    if word in _FORMS:
        return _FORMS[word]
    for form in _LONGEST_FIRST:
        if len(form) < (3 if form.endswith("\u0bc8") else 4) or not "\u0b80" <= form[0] <= "\u0bff":
            continue
        if word.startswith(form) and len(word) - len(form) <= 6:
            return _FORMS[form]
        if form[-1] in "\u0bcd\u0bc1" and word.startswith(form[:-1]) and _VOWEL.match(word[len(form) - 1:]) and len(word) - len(form) <= 6:
            return _FORMS[form]
    return word


def to_english(words: str) -> str:
    if not _OTHER.search(words):
        return words
    text = " " + " ".join(words.split()) + " "
    for form in _LONGEST_FIRST:  # the ones made of several words
        if " " in form:
            text = text.replace(f" {form} ", f" {_FORMS[form]} ")
    return " ".join(_one(w) for w in text.split() if w not in _SMALL)
