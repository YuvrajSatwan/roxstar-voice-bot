"""Pure text rules used by the recorder (no I/O, easy to unit test).

The live model decides when to call ``save_profile``, and it sometimes forgets.
These rules read the transcript so the dashboard still shows the funnel phase,
the likely exit reason and (clearly marked as "auto") the answer to a profile
question Simran has just asked.

Markers cover Roman Hinglish and the common Devanagari spellings, because the
input transcription can return either script.
"""

from __future__ import annotations

import re

# --------------------------------------------------------------------- funnel phase
_STAGE_MARKERS: list[tuple[int, tuple[str, ...]]] = [
    (4, ("live duet stage", "duet stage pe", "kiske saath jam", "gaa raha hai, aur", "gaa rahe hain live",
         "गा रहा है", "गा रहे हैं लाइव")),
    (3, ("roxstar pe log", "live duets gaate", "sunne aaye ho ya khud", "welcome coins", "free coins",
         "coins aa gaye", "coins mile", "वेलकम कॉइन", "फ्री कॉइन")),
    (2, ("sunte ho ya", "gaane sirf sunte", "gunguna lete", "bathroom singer", "सुनते हो या", "गुनगुना")),
]


def detect_stage(simran_text: str) -> int:
    """Funnel phase (1 to 4) implied by something Simran said. 1 means no marker found."""
    low = simran_text.lower()
    for stage, markers in _STAGE_MARKERS:
        if any(m in low for m in markers):
            return stage
    return 1


# --------------------------------------------------------------------- exit lines
_EXIT_MARKERS = ("swiggy", "chai ke liye", "client ka", "laptop chaar", "ritika ka phone", "deadline yaad", "doorbell",
                 "स्विगी", "चाय के लिए", "क्लाइंट", "डेडलाइन", "डोरबेल")
_LEAVING = re.compile(r"chalti|nikalti|bhaagti|bhagti|चलती|निकलती|भागती")
_BYE = re.compile(r"\bbye\b|बाय")


def is_exit_line(simran_text: str) -> bool:
    """True for one of Simran's leave-taking excuses: a bye, a known excuse and a "I'm leaving" verb, and no question."""
    low = simran_text.lower()
    if "?" in low or not _BYE.search(low) or not _LEAVING.search(low):
        return False
    return any(m in low for m in _EXIT_MARKERS)


# ----------------------------------------------------------- which question was asked
_TOPIC_MARKERS: list[tuple[str, tuple[str, ...]]] = [
    ("name", ("naam kya", "apna naam", "aapka naam", "नाम क्या", "आपका नाम", "अपना नाम")),
    ("location", ("kis shehar", "kis sheher", "kaunse shehar", "kaunse sheher", "kahan se ho", "kahan se hain",
                  "kahan rehte", "kahan rehti", "कहाँ से", "कहां से", "किस शहर")),
    ("favorite_song", ("dimaag mein atka", "gaana loop pe")),
    ("musical_role", ("sunte ho ya", "sunte hain ya", "sirf sunte", "gunguna lete", "सुनते हो या")),
    ("singing_comfort", ("bathroom singer",)),
    ("expectations", ("sunne aaye ho ya khud", "khud bhi try karne", "kya karne aaye")),
    ("referral_source", ("kaise pahunche", "roxstar tak", "kaise pata chala", "kahan se pata chala")),
    ("hobbies", ("free time",)),
    ("occupation", ("job ya college", "kya karte ho", "kya karte hain", "job kis field", "role kya", "kya padh rahe",
                    "kaunsi stream", "kis cheez ka business", "business mein kya", "kya bana rahe", "kis field mein")),
    ("music_taste", ("kis tarah ke gaane", "kis type ke gaane", "kaunse gaane", "kaunsa gaana", "kaunse artist",
                     "gaane gungunana", "loop pe rehte")),
]


def detect_question_topic(simran_text: str) -> str | None:
    """Profile field Simran's LAST question in this turn is asking about, if any."""
    if "?" not in simran_text:
        return None
    head = simran_text[: simran_text.rfind("?")]
    last_sentence = re.split(r"[.!।]", head)[-1].lower()
    for topic, markers in _TOPIC_MARKERS:
        if any(m in last_sentence for m in markers):
            return topic
    return None


# ------------------------------------------------------------------ answer cleaning
_FILLER = {
    "name": {"mera", "meri", "naam", "name", "is", "hai", "main", "mai", "hoon", "hun", "my", "i", "am", "ji", "toh",
             "to", "haan", "han", "ha", "yes", "yeah", "boliye", "bolo", "hello", "hi", "hey", "ok", "okay", "sure",
             "achha", "accha", "so", "well", "um", "umm", "hmm", "मेरा", "मेरी", "नाम", "है", "मैं", "मै", "हूँ", "हूं",
             "जी", "हाँ", "हां"},
    "location": {"mai", "main", "me", "mein", "se", "hu", "hun", "hoon", "rehta", "rehti", "rahta", "rahti", "from",
                 "i", "am", "in", "live", "ka", "ki", "toh", "to", "abhi", "filhal", "fillhal", "hai", "reh", "raha",
                 "rahi", "rha", "rhi", "city", "shehar", "hi", "bhi", "ji", "haan", "han", "ha", "yes", "hee",
                 "मैं", "मै", "से", "में", "मे", "हूँ", "हूं", "है", "रहता", "रहती", "रहते", "जी", "हाँ", "हां"},
}
_NO_ANSWER = {"", "o", "ok", "okay", "hmm", "hm", "mhm", "haan", "han", "ha", "nahi", "nhi", "no", "nope", "pata nahi",
              "pta nhi", "kuch nahi", "chhodo", "chhodo yaar", "rehne do", "yes", "yeah", "acha", "achha", "oh", "ohh",
              "pata nhi", "nahin", "kuch bhi", "kuch nhi", "पता नहीं", "नहीं", "हाँ", "हां"}
# A refusal or a deflection is not an answer, whatever the field is.
_REFUSAL = re.compile(
    r"\b(?:nahi|nhi|nahin|no|na)\s+(?:batana|bataunga|bataungi|bataoonga|bolna|bata|batau|batani|batani hai|dena|chahta|chahti)\b"
    r"|\bkyun?\s+bata|\bkyu\s+bata|\brehne\s+do\b|\bchh?odo\b|\bpata\s+n(?:ahi|hi)\b|\bn(?:ahi|hi)\s+pat[ae]\b|\bpta\s+nhi\b|\bskip\b|\bprivate\b"
    r"|\baap\s+(?:pehle\s+)?bata|\bpehle\s+aap\b|\bdon'?t\s+want\b|\bnot\s+telling\b"
    r"|नहीं\s*बताना|क्यों\s*बताऊं|छोड़ो|रहने\s*दो",
    re.IGNORECASE,
)
# A goodbye or "I have to go" is the user leaving, not an answer to the open question.
_LEAVING_USER = re.compile(
    r"\b(?:by+e*|bbye|tata|ta ta|alvida|good\s*night|gn|see\s*you|cya|gotta\s*go|have\s*to\s*go|got\s*to\s*go|"
    r"kaam\s*(?:aa|a|ag?)\s*ga?ya|kaam\s*hai|busy|baad\s*mein|baad\s*me|phir\s*milte|chalta\s*hoon|chalti\s*hoon|"
    r"chalta\s*hu|chalti\s*hu|jaana\s*hai|jana\s*hai|jaana\s*padega|call\s*aa|phone\s*aa|mummy\s*bula|later)\b"
    r"|बाय|अलविदा|काम\s*आ\s*गया|बाद\s*में",
    re.IGNORECASE,
)


def is_not_an_answer(text: str) -> bool:
    """True for refusals, deflections and goodbyes: things that must never be stored as profile data."""
    t = _tidy(text or "")
    return t.lower() in _NO_ANSWER or len(t) < 2 or bool(_REFUSAL.search(t)) or bool(_LEAVING_USER.search(t))


_CONTRAST = re.compile(r"\b(?:par|lekin|but|magar)\b", re.IGNORECASE)


def _tidy(text: str) -> str:
    text = re.sub(r"\s+", " ", text.strip())
    return text.strip(" .,!?;:।\"'")


# ------------------------------------------------------------------ noise that is never an answer
# Shared with db/normalize.py so what we refuse to store and what the dashboard calls unusable cannot drift apart.
MASK = re.compile(r"\*{3,}|x{4,}$", re.IGNORECASE)
GREETINGS = {"hi", "hii", "hello", "hallo", "hey", "hlo", "namaste", "namaskar", "hola", "test", "testing", "abc",
             "नमस्ते", "हेलो", "हैलो"}
# A question put back to Simran ("Aap kis ho", "kya aap...") instead of an answer. A trailing "?" alone is just
# transcription punctuation and is stripped before this runs.
COUNTER_Q = re.compile(
    r"\?|^\s*(?:aap|tum|आप|तुम)\s+(?:kis|kaun|kya|kahan|kaise|कौन|क्या|कहाँ)|^\s*(?:kya|kaun|kyun|kyu|क्या|कौन)\b"
    r"|\baap\s+(?:kis|kaun|ho)\b|\bkaun\s+ho\b",
    re.IGNORECASE)
# States, regions and countries are not a city, so they must not be stored as one.
NON_CITY_PLACES = {
    "bihar", "rajasthan", "punjab", "haryana", "gujarat", "maharashtra", "karnataka", "kerala", "tamil nadu",
    "uttar pradesh", "up", "mp", "madhya pradesh", "west bengal", "odisha", "assam", "jharkhand", "uttarakhand",
    "himachal", "telangana", "andhra pradesh", "goa", "india", "pakistan", "nepal", "bangladesh", "usa", "uk",
    "dubai", "uae", "canada", "australia", "भारत", "नेपाल", "पाकिस्तान", "बिहार", "राजस्थान", "पंजाब",
}


def is_mash(text: str) -> bool:
    """Keyboard mash: a long Latin token with almost no vowels, a long consonant run or a repeated character."""
    for tok in re.findall(r"[A-Za-z]{5,}", text):
        low = tok.lower()
        vowels = sum(c in "aeiou" for c in low)
        if vowels / len(low) < 0.2 or re.search(r"[^aeiou]{5,}", low) or re.search(r"(.)\1{3,}", low):
            return True
    return False


def is_noise(text: str) -> bool:
    """True for masked text, a counter-question, a bare greeting or keyboard mash (checked on the tidied text)."""
    t = _tidy(text or "")
    return bool(MASK.search(t) or COUNTER_Q.search(t) or t.lower() in GREETINGS or is_mash(t))



def clean_answer(field: str, text: str) -> str | None:
    """Short, storable value for a profile field from the user's reply, or None if it is not an answer."""
    text = _tidy(text)
    if is_not_an_answer(text) or is_noise(text):
        return None
    if field in _FILLER:
        if field == "location":
            text = _CONTRAST.split(text, maxsplit=1)[0].strip()  # "Noida mein hoon par Patna se" -> current city
        words = [w for w in re.split(r"\s+", text) if w.lower().strip(".,!?") not in _FILLER[field]]
        if not words or len(words) > (3 if field == "name" else 4) or any(re.search(r"\d", w) for w in words):
            return None
        value = " ".join(words)
        if field == "location" and value.lower() in NON_CITY_PLACES:
            return None  # a state or country is not a city
        return value.title()
    if field == "musical_role":
        low = text.lower()
        if any(k in low for k in ("dono", "both", "donon", "दोनों", "दोनो")):
            return "both"
        sings = bool(re.search(r"gaata|gaati|\bsing|gunguna|gana gata|गाता|गाती|गुनगुना|गाना गा", low)) and not re.search(r"gaat[ai]\s+nahi|गात[ाी]\s+नहीं", low)
        listens = bool(re.search(r"sirf sun|sunta|sunti|listen|sunne|सुनता|सुनती|सुनते|सिर्फ़? सुन", low))
        not_listen = bool(re.search(r"sun(?:ta|ti|ne)?\s+(?:hi\s+)?nahi|not\s+(?:just\s+)?listen", low))
        if sings and (not_listen or not listens):
            return "singer"
        if sings and listens:
            return "both"
        if listens:
            return "listener"
        return None  # not clearly listener, singer or both: leave it blank rather than store a sentence
    return text[:120]


AUTO_KEY = "_auto"

# "ye bataiye", "yeh bata do", "aur ye bataayiye". No longer flagged automatically (it is normal for Simran to say);
# kept so the pattern can still be used for analysis.
INTERVIEW_PHRASE = re.compile(r"\b(?:aur\s+)?yeh?\s+bata(?:a)?\s*(?:iye|yiye|yeiye|o|do)\b|\bbatayeiye\b", re.IGNORECASE)
