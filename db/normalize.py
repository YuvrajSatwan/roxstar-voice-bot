"""Read-time normalisation of free-text profile values (pure functions, no I/O, never writes to the DB).

Stored profile answers are approximate (Gemini input transcription plus heuristic auto-capture), so the
dashboard cleans them when it reads them. Each function returns a :class:`Norm` with the canonical value
(or None), a status and the name of the rule that decided it, so a reviewer can see why a value was
treated the way it was. Markers cover Roman Hinglish and common Devanagari spellings.

Statuses:
  valid       a clean, recognised value, used as is
  normalised  recognised after mapping an alias or stripping filler
  unverified  looks like a real answer but is not in our lists (kept, but not counted as "valid")
  refused     the user declined, deflected or said goodbye
  off_topic   the user asked something back instead of answering
  garbage     keyboard mash, a masked value, a greeting or a sentence we cannot map
  empty       nothing stored
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any

from . import conversation_rules as rules

VALID, NORMALISED, UNVERIFIED, REFUSED, OFF_TOPIC, GARBAGE, EMPTY = (
    "valid", "normalised", "unverified", "refused", "off_topic", "garbage", "empty")
USABLE = (VALID, NORMALISED)  # statuses that count as "captured and valid"


@dataclass(frozen=True)
class Norm:
    value: str | None
    status: str
    rule: str

    @property
    def usable(self) -> bool:
        return self.status in USABLE

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _tidy(raw: Any) -> str:
    if isinstance(raw, (list, tuple)):
        raw = ", ".join(str(x) for x in raw)
    return re.sub(r"\s+", " ", str(raw or "")).strip(" .,!?;:।\"'")


_MASK = re.compile(r"\*{3,}|x{4,}$", re.IGNORECASE)
_GREETING = {"hi", "hii", "hello", "hallo", "hey", "hlo", "namaste", "namaskar", "hola", "test", "testing", "abc",
             "नमस्ते", "हेलो", "हैलो"}
# A question put back to Simran instead of an answer.
_COUNTER_Q = re.compile(
    r"\?|^\s*(?:aap|tum|आप|तुम)\s+(?:kis|kaun|kya|kahan|kaise|कौन|क्या|कहाँ)|^\s*(?:kya|kaun|kyun|kyu|क्या|कौन)\b"
    r"|\baap\s+(?:kis|kaun|ho)\b|\bkaun\s+ho\b",
    re.IGNORECASE)


def _is_mash(text: str) -> bool:
    """Keyboard mash: a long Latin token with almost no vowels, a long consonant run or a repeated character."""
    for tok in re.findall(r"[A-Za-z]{5,}", text):
        low = tok.lower()
        vowels = sum(c in "aeiou" for c in low)
        if vowels / len(low) < 0.2 or re.search(r"[^aeiou]{5,}", low) or re.search(r"(.)\1{3,}", low):
            return True
    return False


def _precheck(raw: Any) -> Norm | None:
    """Verdict common to every field, or None when the value needs field-specific handling."""
    text = _tidy(raw)
    if not text:
        return Norm(None, EMPTY, "empty")
    if _MASK.search(text):
        return Norm(None, GARBAGE, "masked_text")
    if _COUNTER_Q.search(text):
        return Norm(None, OFF_TOPIC, "counter_question")
    if rules.is_not_an_answer(text):
        return Norm(None, REFUSED, "refusal_or_goodbye")
    if text.lower() in _GREETING:
        return Norm(None, GARBAGE, "greeting")
    if _is_mash(text):
        return Norm(None, GARBAGE, "keyboard_mash")
    return None


def _words(text: str) -> int:
    return len(text.split())


def _any(text: str, markers: tuple[str, ...]) -> bool:
    return any(m in text for m in markers)


# ------------------------------------------------------------------ musical role
_BOTH = ("dono", "donon", "both", "दोनों", "दोनो")
_SING = re.compile(r"gaata|gaati|gata\b|gati\b|\bsing|gunguna|गाता|गाती|गाना गा|गुनगुना|गायक", re.IGNORECASE)
_LISTEN = re.compile(r"sirf\s+sun|sunta|sunti|sunte|listen|sunne|सुनता|सुनती|सुनते|सिर्फ़?\s*सुन", re.IGNORECASE)
_NOT_SING = re.compile(r"gaat[ai]\s+nahi|gata\s+nahi|don'?t\s+sing|गाता\s+नहीं", re.IGNORECASE)
_NOT_LISTEN = re.compile(r"sun(?:ta|ti|ne)?\s+(?:hi\s+)?nahi|not\s+(?:just\s+)?listen", re.IGNORECASE)


def normalize_role(raw: Any) -> Norm:
    bad = _precheck(raw)
    if bad:
        return bad
    text = _tidy(raw)
    low = text.lower()
    if low in ("listener", "singer", "both"):
        return Norm(low, VALID, "canonical")
    if _any(low, _BOTH):
        return Norm("both", NORMALISED, "alias_both")
    sings = bool(_SING.search(low)) and not _NOT_SING.search(low)
    listens = bool(_LISTEN.search(low)) and not _NOT_LISTEN.search(low)
    if sings and listens:
        return Norm("both", NORMALISED, "sings_and_listens")
    if sings:
        return Norm("singer", NORMALISED, "sings_marker")
    if listens:
        return Norm("listener", NORMALISED, "listens_marker")
    return Norm(None, GARBAGE, "no_role_marker")


# ------------------------------------------------------------ singing comfort
_COMFORT = (
    ("professional", ("professional", "pro singer", "recording", "studio", "stage show", "perform karta", "perform karti")),
    ("stage", ("stage", "on stage", "concert", "mic pe")),
    # Bathroom wins when both appear ("bathroom singer and sometimes with friends"): it is the lowest-comfort answer.
    ("bathroom", ("bathroom", "shower", "bathtub", "बाथरूम", "akele", "alone")),
    ("with_friends", ("friends", "dost", "दोस्त", "yaaron", "family", "gathering", "party")),
)


def normalize_comfort(raw: Any) -> Norm:
    bad = _precheck(raw)
    if bad:
        return bad
    low = _tidy(raw).lower().replace("_", " ")
    if low in ("bathroom", "with friends", "stage", "professional"):
        return Norm(low.replace(" ", "_"), VALID, "canonical")
    for label, markers in _COMFORT:
        if _any(low, markers):
            return Norm(label, NORMALISED, f"marker_{label}")
    return Norm(None, UNVERIFIED if _words(low) <= 5 else GARBAGE, "no_comfort_marker")


# -------------------------------------------------------------------- referral
_REFERRAL = (
    ("friend", ("friend", "dost", "दोस्त", "yaar", "bhai", "sister", "behen", "cousin", "colleague")),
    ("instagram", ("insta", "reel", "इंस्टा", "रील")),
    ("facebook_meta", ("facebook", "fb ", " fb", "meta ", "फेसबुक")),
    ("youtube", ("youtube", "yt ", "यूट्यूब", "यूटयूब")),
    ("play_store", ("play store", "playstore", "google play", "app store", "प्ले स्टोर")),
)


def normalize_referral(raw: Any) -> Norm:
    bad = _precheck(raw)
    if bad:
        return bad
    low = f" {_tidy(raw).lower()} "
    if low.strip() in {k for k, _ in _REFERRAL}:
        return Norm(low.strip(), VALID, "canonical")
    for label, markers in _REFERRAL:
        if _any(low, markers):
            return Norm(label, NORMALISED, f"marker_{label}")
    return Norm("other", NORMALISED if _words(low) <= 6 else UNVERIFIED, "other_channel")


# ------------------------------------------------------------------------ city
_CITY_ALIASES = {
    "delhi": "Delhi", "new delhi": "Delhi", "dilli": "Delhi", "दिल्ली": "Delhi", "ncr": "Delhi",
    "mumbai": "Mumbai", "bombay": "Mumbai", "मुंबई": "Mumbai",
    "bangalore": "Bengaluru", "bengaluru": "Bengaluru", "banglore": "Bengaluru", "बेंगलुरु": "Bengaluru",
    "gurgaon": "Gurugram", "gurugram": "Gurugram", "गुरुग्राम": "Gurugram",
    "noida": "Noida", "greater noida": "Noida", "नोएडा": "Noida", "ghaziabad": "Ghaziabad", "faridabad": "Faridabad",
    "pune": "Pune", "पुणे": "Pune", "kolkata": "Kolkata", "calcutta": "Kolkata", "कोलकाता": "Kolkata",
    "chennai": "Chennai", "madras": "Chennai", "hyderabad": "Hyderabad", "हैदराबाद": "Hyderabad",
    "ahmedabad": "Ahmedabad", "jaipur": "Jaipur", "जयपुर": "Jaipur", "lucknow": "Lucknow", "लखनऊ": "Lucknow",
    "kanpur": "Kanpur", "patna": "Patna", "पटना": "Patna", "bhopal": "Bhopal", "indore": "Indore",
    "chandigarh": "Chandigarh", "ludhiana": "Ludhiana", "amritsar": "Amritsar", "dehradun": "Dehradun",
    "nagpur": "Nagpur", "surat": "Surat", "vadodara": "Vadodara", "ranchi": "Ranchi", "varanasi": "Varanasi",
    "kochi": "Kochi", "cochin": "Kochi", "guwahati": "Guwahati", "bhubaneswar": "Bhubaneswar",
    "meerut": "Meerut", "agra": "Agra", "prayagraj": "Prayagraj", "allahabad": "Prayagraj", "kathmandu": "Kathmandu",
}
_REGIONS = {
    "bihar", "rajasthan", "punjab", "haryana", "gujarat", "maharashtra", "karnataka", "kerala", "tamil nadu",
    "uttar pradesh", "up", "mp", "madhya pradesh", "west bengal", "odisha", "assam", "jharkhand", "uttarakhand",
    "himachal", "telangana", "andhra pradesh", "goa", "india", "pakistan", "nepal", "bangladesh", "usa", "uk",
    "dubai", "uae", "canada", "australia", "भारत", "नेपाल", "पाकिस्तान", "बिहार", "राजस्थान", "पंजाब",
}
_CITY_FRAME = re.compile(
    r"\b(?:main|mai|mein|me|se|from|in|live|rehta|rehti|rahta|rahti|hoon|hun|hu|hai|city|shehar|ka|ki)\b|मैं|मै|से|में|रहता|रहती|हूँ|हूं",
    re.IGNORECASE)


def normalize_city(raw: Any) -> Norm:
    bad = _precheck(raw)
    if bad:
        return bad
    text = _tidy(raw)
    stripped = re.sub(r"\s+", " ", _CITY_FRAME.sub(" ", text)).strip(" .,")
    key = stripped.lower()
    framed = key != text.lower()
    if not key:
        return Norm(None, GARBAGE, "only_filler")
    if key in _REGIONS:
        return Norm(None, GARBAGE, "state_or_country")
    if key in _CITY_ALIASES:
        city = _CITY_ALIASES[key]
        if framed or key != city.lower():
            return Norm(city, NORMALISED, "alias_or_frame")
        return Norm(city, VALID, "known_city")
    if _words(key) <= 2 and re.fullmatch(r"[A-Za-zऀ-ॿ .'-]{3,}", stripped):
        return Norm(stripped.title(), UNVERIFIED, "unlisted_city")
    return Norm(None, GARBAGE, "not_a_city")


# --------------------------------------------------------- taste / occupation / intent
_GENRES = (
    ("bollywood", ("bollywood", "hindi film", "filmi", "बॉलीवुड")),
    ("retro", ("retro", "old", "purane", "classic hindi", "kishore", "rafi", "lata", "पुराने")),
    ("punjabi", ("punjabi", "पंजाबी", "diljit", "sidhu")),
    ("hip_hop", ("hip hop", "hiphop", "rap", "badshah", "honey singh")),
    ("rock", ("rock", "metal", "band")),
    ("pop", ("pop", "english", "arijit", "romantic")),
    ("sufi_ghazal", ("sufi", "ghazal", "qawwali", "ग़ज़ल", "गजल", "सूफी")),
    ("classical", ("classical", "shastriya", "शास्त्रीय")),
    ("devotional", ("bhajan", "devotional", "bhakti", "भजन")),
    ("regional", ("bhojpuri", "haryanvi", "marathi", "bengali", "tamil", "telugu", "भोजपुरी", "हरयाणवी")),
)


def normalize_taste(raw: Any) -> list[Norm]:
    """Genres for a music-taste list or string; one Norm per recognised genre, or a single failing Norm."""
    items = list(raw) if isinstance(raw, (list, tuple)) else [raw]
    out: list[Norm] = []
    seen: set[str] = set()
    worst: Norm | None = None
    for item in items:
        bad = _precheck(item)
        if bad:
            worst = worst or bad
            continue
        low = _tidy(item).lower()
        hit = False
        for genre, markers in _GENRES:
            if _any(low, markers) and genre not in seen:
                seen.add(genre)
                out.append(Norm(genre, NORMALISED, f"marker_{genre}"))
                hit = True
        if not hit:
            worst = worst or Norm(None, UNVERIFIED if _words(low) <= 4 else GARBAGE, "no_genre_marker")
    return out or [worst or Norm(None, EMPTY, "empty")]


_OCCUPATION = (
    ("student", ("student", "college", "school", "padh", "study", "btech", "mba", "ba ", "bsc", "स्टूडेंट", "पढ़")),
    ("business", ("business", "shop", "dukaan", "startup", "founder", "bijnes", "व्यापार", "बिज़नेस", "बिजनेस")),
    ("creator_artist", ("singer", "artist", "musician", "creator", "youtuber", "influencer", "dancer", "actor", "producer")),
    ("working", ("job", "engineer", "developer", "software", "teacher", "doctor", "manager", "work", "office",
                 "bank", "nurse", "lawyer", "designer", "analyst", "नौकरी", "जॉब", "इंजीनियर")),
)


def normalize_occupation(raw: Any) -> Norm:
    bad = _precheck(raw)
    if bad:
        return bad
    low = f" {_tidy(raw).lower()} "
    for label, markers in _OCCUPATION:
        if _any(low, markers):
            return Norm(label, NORMALISED, f"marker_{label}")
    return Norm("other", UNVERIFIED if _words(low) <= 5 else GARBAGE, "no_occupation_marker")


_INTENT = (
    ("record", ("record", "recording", "duet", "collab", "jam")),
    ("sing", ("gaana", "gaane", "sing", "gaa ", "gaun", "try karna", "khud", "गाना", "गाने")),
    ("listen", ("sun", "listen", "enjoy", "सुन")),
    ("explore", ("explore", "dekh", "curious", "timepass", "time pass", "check", "friends", "dost", "मजा", "मज़ा")),
)


def normalize_expectation(raw: Any) -> Norm:
    bad = _precheck(raw)
    if bad:
        return bad
    low = f" {_tidy(raw).lower()} "
    for label, markers in _INTENT:
        if _any(low, markers):
            return Norm(label, NORMALISED, f"marker_{label}")
    return Norm(None, UNVERIFIED if _words(low) <= 5 else GARBAGE, "no_intent_marker")


# ------------------------------------------------------------------ whole user
_FIELD_NORMALISERS = {
    "musical_role": normalize_role,
    "singing_comfort": normalize_comfort,
    "referral_source": normalize_referral,
    "location": normalize_city,
    "occupation": normalize_occupation,
    "expectations": normalize_expectation,
}


def normalize_user(user: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Normalised view of one user dict (as from ``User.to_dict``): field -> {value, status, rule}."""
    out: dict[str, dict[str, Any]] = {}
    for field, fn in _FIELD_NORMALISERS.items():
        out[field] = fn(user.get(field)).to_dict()
    taste = normalize_taste(user.get("music_taste") or [])
    usable = [n.value for n in taste if n.usable]
    out["music_taste"] = {"value": usable, "status": VALID if usable else taste[0].status,
                          "rule": "genres" if usable else taste[0].rule}
    out["name"] = _name_verdict(user.get("name"))
    hobbies = [h for h in (user.get("hobbies") or []) if _precheck(h) is None]
    out["hobbies"] = ({"value": hobbies, "status": VALID, "rule": "no_taxonomy_filtered_only"} if hobbies else
                      {"value": [], "status": EMPTY if not user.get("hobbies") else GARBAGE, "rule": "no_usable_hobby"})
    return out


def _name_verdict(raw: Any) -> dict[str, Any]:
    bad = _precheck(raw)
    if bad:
        return bad.to_dict()
    text = _tidy(raw)
    if _words(text) > 3:
        return Norm(None, GARBAGE, "too_long_for_name").to_dict()
    return Norm(text.title(), VALID, "plausible_name").to_dict()


def valid_completeness(user: dict[str, Any], fields: tuple[str, ...]) -> int:
    """Percent of ``fields`` holding a usable (valid or normalised) value, unlike a plain "is filled" check."""
    verdicts = normalize_user(user)
    ok = sum(1 for f in fields if f in verdicts and verdicts[f]["status"] in USABLE)
    return round(100 * ok / len(fields)) if fields else 0
