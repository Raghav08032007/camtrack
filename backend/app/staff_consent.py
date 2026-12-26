"""Phase 9: the notice a staff member reads before agreeing to badge/QR check-in, in English, Tamil and Hindi.

The Tamil and Hindi texts were written for CamTrack and still need a native speaker's review (see
PHASE9_REPORT.md). Changing the wording means a new NOTICE_VERSION, so each consent record shows which text
the person agreed to.
"""

NOTICE_VERSION = "2026-12-v1"
METHODS = {
    "signed_form": "Signed paper form",
    "verbal_witnessed": "Said yes in front of a witness",
    "own_phone": "Agreed on their own phone",
}

NOTICE = {
    "en": (
        "Staff check-in notice (version {v}). If you agree, the shop will record when you check in and out with "
        "your badge or QR code. While you are checked in, the counter camera's anonymous counts (how many people "
        "are in the counter area, not who they are) are used to show how long the counter was covered during your "
        "shift. CamTrack does not recognise faces, does not score your work, and is not used to accuse anyone. "
        "You can say no, and saying no will not affect your job. You can withdraw at any time by telling the "
        "owner; your check-in records are then deleted."
    ),
    "ta": (
        "பணியாளர் வருகைப் பதிவு அறிவிப்பு (பதிப்பு {v}). நீங்கள் ஒப்புக்கொண்டால், உங்கள் பேட்ஜ் அல்லது QR "
        "குறியீட்டால் நீங்கள் வரும் மற்றும் புறப்படும் நேரத்தை கடை பதிவு செய்யும். நீங்கள் பணியில் இருக்கும்போது, "
        "கவுண்டர் கேமராவின் பெயரற்ற எண்ணிக்கைகள் (கவுண்டர் பகுதியில் எத்தனை பேர் உள்ளனர், அவர்கள் யார் என்பது அல்ல) "
        "உங்கள் பணிநேரத்தில் கவுண்டர் எவ்வளவு நேரம் கவனிக்கப்பட்டது என்பதைக் காட்டப் பயன்படும். CamTrack முகங்களை "
        "அடையாளம் காணாது, உங்கள் வேலைக்கு மதிப்பெண் வழங்காது, யாரையும் குற்றம் சாட்டப் பயன்படுத்தப்படாது. நீங்கள் "
        "மறுக்கலாம்; மறுப்பது உங்கள் வேலையைப் பாதிக்காது. உரிமையாளரிடம் சொல்லி எப்போது வேண்டுமானாலும் விலகலாம்; "
        "அப்போது உங்கள் வருகைப் பதிவுகள் நீக்கப்படும்."
    ),
    "hi": (
        "स्टाफ़ चेक-इन सूचना (संस्करण {v})। अगर आप सहमत हैं, तो दुकान आपके बैज या QR कोड से आपके आने और जाने का "
        "समय दर्ज करेगी। जब आप चेक-इन रहेंगे, तब काउंटर कैमरे की बिना पहचान वाली गिनती (काउंटर क्षेत्र में कितने लोग "
        "हैं, वे कौन हैं यह नहीं) से दिखाया जाएगा कि आपकी शिफ़्ट में काउंटर कितनी देर संभाला गया। CamTrack चेहरे नहीं "
        "पहचानता, आपके काम को अंक नहीं देता, और इसका उपयोग किसी पर आरोप लगाने के लिए नहीं होता। आप मना कर सकते हैं, "
        "और मना करने से आपकी नौकरी पर कोई असर नहीं पड़ेगा। आप कभी भी मालिक को बताकर सहमति वापस ले सकते हैं; तब "
        "आपके चेक-इन रिकॉर्ड हटा दिए जाएँगे।"
    ),
}


def notice(lang: str) -> dict:
    lang = lang if lang in NOTICE else "en"
    return {"version": NOTICE_VERSION, "language": lang, "text": NOTICE[lang].format(v=NOTICE_VERSION),
            "methods": METHODS, "needs_native_review": lang != "en"}
