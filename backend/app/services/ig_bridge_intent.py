"""
IG Lead Bridge: what does this person want? Deterministic and testable.

Built from the real @carboncraft.india comments and DMs (Oct 2026), which arrive
misspelled, mixed with emojis and in Hinglish, English, Bangla and Urdu. Rules
cover the bulk; anything they cannot place is OTHER and goes to a human (DMs) or
is left alone (comments). No LLM decides what is said on Instagram.

Order matters: protective intents (junk, government ID / duplicates, legality,
complaints, opt-out) are checked before buying intents, so "price of duplicate
card?" is never treated as a sale.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Iterable, Optional

# Intents ---------------------------------------------------------------------
JUNK = "junk"                    # spam, engagement-bait, app/game links, random noise
OPT_OUT = "opt_out"              # stop / band karo
ID_REQUEST = "id_request"        # Aadhaar, PAN, licence, game ID: never engage
DUPLICATE = "duplicate"          # "duplicate of black metal card": human only
LEGAL = "legal"                  # "is it legal?": human only
COMPLAINT = "complaint"          # existing order / delivery / refund: human
NEGATIVE = "negative"            # "fraud", "scam", "paise khaali": human, no auto
PHONE = "phone"                  # typed their own number: human (not WhatsApp opt-in)
KEYWORD = "keyword"              # the reel's keyword ("Onix🔥")
PRICE = "price"
WANT = "want"                    # "mujhe bhi banwana hai", "send details"
NETWORK = "network"              # "convert to American Express": a lead; never echo the name
ATM_NFC = "atm_nfc"
LOCATION = "location"
INTERNATIONAL = "international"
SHARED_REEL = "shared_reel"
SHARED_POST = "shared_post"
PHOTO = "photo"
GREETING = "greeting"            # "Hi", "Hello sir"
PRAISE = "praise"                # emojis, "nice work🔥", tags
FEEDBACK = "feedback"            # about the reel itself ("aawaj me dam nahi")
TEAM = "team"                    # tapped / typed "team se baat"
EMPTY = "empty"                  # story mention / reaction / unsupported: nothing to answer
OTHER = "other"

BUYING = {KEYWORD, PRICE, WANT, NETWORK, SHARED_REEL, SHARED_POST, PHOTO}
FACTUAL = {ATM_NFC, LOCATION, INTERNATIONAL}
HUMAN_ONLY = {DUPLICATE, LEGAL, COMPLAINT, NEGATIVE, PHONE, TEAM, OTHER}
# Reel keywords that mean the same as "I am sending a photo" when a picture comes with them.
PHOTO_KEYWORDS = {"foto", "fotos", "photo", "photos", "pic", "pics", "picture", "pictures", "image", "images", "img"}
SILENT = {JUNK, ID_REQUEST, PRAISE, FEEDBACK, OPT_OUT, EMPTY}


@dataclass(frozen=True)
class Intent:
    name: str
    reason: str


def normalize(text: str) -> str:
    t = unicodedata.normalize("NFKC", text or "").lower()
    t = re.sub(r"[​-‏ㅤᅟᅠ⠀]", " ", t)  # invisible "blank" characters
    return re.sub(r"\s+", " ", t).strip()


def _letters(text: str) -> str:
    return re.sub(r"[^a-z]", "", text)


def _squash(word: str) -> str:
    """Collapse repeats and vowel noise: onyxx → onyx, oniks → onks (approx)."""
    word = re.sub(r"(.)\1+", r"\1", word)
    return word


def _skeleton(word: str) -> str:
    """Consonants only, with sound-alikes merged (x/ks/z, ph/f, c/k): onyx = onez = onix."""
    w = word.replace("ks", "z").replace("x", "z").replace("ph", "f").replace("c", "k")
    return re.sub(r"[aeiouy]", "", w)


def _edit_distance(a: str, b: str, cap: int = 3) -> int:
    """Levenshtein with swapped neighbours counted once ("pohto" is one slip from "photo")."""
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    rows = [list(range(len(b) + 1))]
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            best = min(rows[-1][j] + 1, cur[j - 1] + 1, rows[-1][j - 1] + (ca != cb))
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                best = min(best, rows[-2][j - 2] + 1)
            cur.append(best)
        rows.append(cur)
    return rows[-1][-1]


def matches_keyword(text: str, keywords: Iterable[str]) -> Optional[str]:
    """Return the keyword a comment means, tolerating typos ("Onix", "Onez6", "ONYX🔥")."""
    words = [_squash(w) for w in re.findall(r"[a-z]+", normalize(text))]
    for kw in keywords:
        k = _squash(_letters(normalize(kw)))
        if not k:
            continue
        budget = 0 if len(k) <= 3 else (1 if len(k) <= 5 else 2)
        for w in words[:6]:  # the keyword is near the start of a keyword comment
            if w == k or (len(w) >= 3 and _edit_distance(w, k) <= budget):
                return kw
            # "onyx" vs "onix"/"onez": compare sound-alike consonant skeletons too
            if len(k) >= 4 and _skeleton(w) == _skeleton(k) and abs(len(w) - len(k)) <= 1:
                return kw
    return None


def _any(patterns: Iterable[str], text: str) -> bool:
    return any(re.search(p, text) for p in patterns)


_JUNK = [
    r"like\s*(,|and|&)?\s*comment", r"like\s*(and|&)?\s*(share|repost)", r"vote\s+for", r"follow\s*(back|me|kro|karo)",
    r"check\s*out\s*this", r"\bapp\b.*https?://", r"https?://(?!(?:www\.)?(?:instagram\.com|carboncraft\.in))",
    r"\bgame\s*link\b", r"\bearn\b.*(daily|money|₹|rs)", r"\bcrypto\b", r"\btelegram\b", r"\bpromotion\b",
    r"story\s*(and|&)\s*mention", r"\bdm\s+for\s+(promo|collab)", r"le\s*re\s*dekh", r"\bteri\s*gf\b",
    r"instagram\.com/channel/", r"^\s*like\b(?!.*\b(card|design|this|it)\b)", r"\bagenc(y|ies)\b", r"\bmarketing\b",
    r"\bcollab", r"\bfollowers?\b", r"\d+\s*age\s*girl|\bagegirl\b",
]
_OPT_OUT = [r"^\s*(stop|unsubscribe|block)\s*$", r"band\s*kar", r"mat\s*bhej", r"don'?t\s+(message|msg|text)", r"spam\s*mat"]
_ID = [r"aadh?aa?r", r"\badhar\b", r"\bpan\s*card\b", r"licen[cs]e", r"\bvoter\b", r"\bid\s*card\b",
       r"free\s*fire", r"\bmetro\s*card\b", r"\bsim\s*card\b", r"passport", r"\brc\b", r"\bdl\b"]
_DUPLICATE = [r"duplicate", r"\bclone\b", r"\bcopy\b", r"same\s*to\s*same", r"skim", r"\bcvv\b", r"\botp\b"]
_LEGAL = [r"\bil+[ei]g+[ae]?l\b", r"\bleg[ae]?l\b", r"\blegit\b", r"\bkanoon", r"\ballowed\b", r"\brbi\b.*(allow|rule)", r"\bvalid\b"]
_COMPLAINT = [r"\border\b.*(status|kab|when|update|nahi|not)", r"\brefund\b", r"not\s*received", r"\bdeliver(y|ed)?\b.*(kab|nahi|not|late)",
              r"\btracking\b", r"\bcomplain", r"\bmera\s*card\s*(kab|nahi)", r"\bedit\s*my\s*card\b", r"\bpayment\s*(kiya|done|ho\s*gaya)"]
_NEGATIVE = [r"\bfraud\b", r"\bscam", r"\bfake\b", r"\bchor\b", r"\bdhokha", r"paise\s*khaali", r"\bthug\b", r"\bloot"]
_TEAM = [r"team\s*se\s*baat", r"talk\s*to\s*(a\s*)?(human|person|team|someone)", r"\bcall\s*(me|karo|kro)\b", r"\bowner\b"]
_PRICE = [r"\bpri[cs]e?\b", r"\bpra?ice\b", r"\bpaa?ric", r"\brate\b", r"\bkit+na\b", r"\bkit+ne\b", r"\bcost\b", r"\bhow\s*m[au]ch\b",
          r"\bcharges?\b", r"\bpaise?\b", r"\bdam\b\s*\?", r"₹", r"\bfees?\b", r"\bkya\s*(lete|loge|lagega|padega)", r"\bpp\b", r"\bpricing\b"]
_WANT = [r"mu[jg]?h?e\s*(bhi|v|bi)?\b", r"\bbn[ae]?\b", r"\bbna\s*(dega|doge|do)\b", r"ban\s*jaye?ga", r"can\s*i\s*(get|have)",
         r"mujhe\s*(bhi|v|bi)?", r"\bham(a|ra|ara)\s*(bhi|v)?", r"banw?a?n?a", r"\bbnana\b", r"\bbana\b", r"karwana", r"karana", r"\bkarbana",
         r"\bkrna\b", r"\bkarna\b", r"i\s*(need|want)", r"\bneed\s*this\b", r"\bdetails?\b", r"\binfo\b", r"\binterested\b",
         r"\border\b", r"\bbuy\b", r"\bkaise\b", r"how\s*(to|can|do)", r"\bdm\b", r"\bsend\b", r"\bbhejo\b", r"\bchahiye\b", r"\bconvert\b",
         r"de\s*do", r"kar\s*do", r"\bavailable\b", r"\bwhats?app\b"]
_NETWORK = [r"american\s*exp", r"\bamex\b", r"\bamrican\b", r"\bvisa\b", r"master\s*card", r"\brupay\b", r"platinum", r"centurion", r"american\s*card", r"american\s*wala"]
_ATM_NFC = [r"\batm\b", r"\bnfc\b", r"\btap\b", r"\bswipe\b", r"contactless", r"wi-?fi\s*pay", r"\brfid\b", r"\bpos\b", r"\bchip\b.*(work|chalega|kaam)",
            r"\bchal(ega|egi|ta)\b", r"\bwork(s|ing)?\b\s*\?", r"kaam\s*kare"]
_LOCATION = [r"\blocation\b", r"📍", r"\baddress\b", r"\bshop\b", r"\bbranch\b", r"\boffice\b", r"\bkaha+n?\b", r"\bkidhar\b", r"\bkaha\s*se\b",
             r"where\s*(are|is|r)\b", r"\bstore\b", r"\bvisit\b", r"kaha\s*(aana|jana)", r"\bcity\b"]
_INTERNATIONAL = [r"bangladesh", r"pakistan", r"\bnepal\b", r"\bdubai\b", r"\buae\b", r"\busa\b", r"\buk\b", r"\bcanada\b", r"international",
                  r"abroad", r"outside\s*india", r"\bhobe\b", r"پاکستان", r"[ঀ-৿]"]
_FEEDBACK = [r"aawaj", r"awaaz", r"\bvoice\b", r"\bmusic\b", r"\bsong\b", r"\bediting\b", r"\bbo+ring\b", r"\bvideo\s*quality\b"]
_GREETING = [r"^(hi+|hello+|hey+|hlo+|helo+|hii+|hy|oi+|hola|namaste|sir|bhai|bro|brother|bhaiya|ji|hello\s*sir|hi\s*sir|hello\s*bhai|hi\s*bro|good\s*(morning|evening|night))[\s!.🙏👋]*$"]
_GREET_WORDS = {"hi", "helo", "holo", "hlo", "hey", "hy", "oi", "hola", "namaste", "sir", "bhai", "bro", "brother", "bhaiya",
                "ji", "god", "morning", "evening", "night", "dear", "al", "my", "mam", "madam", "team", "halo", "hel"}
_PRAISE_WORDS = r"\b(nice|wow|super|great|awesome|osm|op|mast|badhiya|bahut\s*badiya|love|beautiful|cool|amazing|thala|fire|lit|best|perfect|good)\b"
_PHONE = r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)"


def classify(text: Optional[str], *, attachment: Optional[str] = None, keywords: Iterable[str] = ()) -> Intent:
    """Classify one comment or DM. `attachment` is the IG attachment type, if any."""
    t = normalize(text or "")
    if attachment in ("ig_reel", "reel"):
        return Intent(SHARED_REEL, "shared a reel")
    if attachment in ("ig_post", "share"):
        return Intent(SHARED_POST, "shared a post")
    if attachment == "image" and not t.strip("[] image"):
        return Intent(PHOTO, "sent a photo")
    if attachment in ("audio", "video") and not t.strip("[] audiovideo"):
        return Intent(OTHER, f"sent {attachment}: needs a person")
    if not t or t in ("[message]", "[unsupported_type]", "[share]") or not re.sub(r"[\s\u3164]", "", t):
        return Intent(EMPTY, "no text to answer (story mention, reaction or unsupported)")

    if _any(_JUNK, t):
        return Intent(JUNK, "spam / engagement-bait pattern")
    if _any(_OPT_OUT, t):
        return Intent(OPT_OUT, "asked us to stop")
    if _any(_ID, t):
        return Intent(ID_REQUEST, "government / game ID request")
    if _any(_DUPLICATE, t):
        return Intent(DUPLICATE, "duplicate / copy request")
    if _any(_LEGAL, t):
        return Intent(LEGAL, "legality question")
    if _any(_NEGATIVE, t):
        return Intent(NEGATIVE, "accusation or distrust")
    if _any(_COMPLAINT, t):
        return Intent(COMPLAINT, "existing order or complaint")
    if re.search(_PHONE, t):
        return Intent(PHONE, "typed a phone number")
    if _any(_TEAM, t):
        return Intent(TEAM, "asked for a person")

    kw = matches_keyword(t, keywords) if keywords else None
    if kw:
        # A reel may ask people to DM PHOTO. Alone, that is the keyword. Sent together with a picture,
        # it is someone showing us their own photo/design, and the photo answer fits that.
        if attachment == "image" and _squash(_letters(normalize(kw))) in PHOTO_KEYWORDS:
            return Intent(PHOTO, f"sent a photo with the words '{kw}'")
        return Intent(KEYWORD, f"reel keyword {kw}")
    if _any(_INTERNATIONAL, t):
        return Intent(INTERNATIONAL, "outside India")
    if _any(_NETWORK, t):
        return Intent(NETWORK, "wants a network-style design")
    if _any(_ATM_NFC, t):
        return Intent(ATM_NFC, "ATM / tap question")
    if _any(_PRICE, t):
        return Intent(PRICE, "price question")
    if _any(_LOCATION, t):
        return Intent(LOCATION, "where are you")
    if _any(_WANT, t):
        return Intent(WANT, "wants one / asked for details")
    if _any(_FEEDBACK, t):
        return Intent(FEEDBACK, "feedback on the reel")
    words = [_squash(w) for w in re.findall(r"[a-z]+", t)]
    if _any(_GREETING, t) or (words and all(w in _GREET_WORDS for w in words)):
        return Intent(GREETING, "greeting only")
    letters = re.sub(r"[^a-zऀ-ॿ]", "", t)
    if not letters or re.search(_PRAISE_WORDS, t) or t.startswith("#") or re.fullmatch(r"(@[\w.]+\s*)+", t):
        return Intent(PRAISE, "emoji, praise or tag")
    if len(letters) <= 3:
        return Intent(PRAISE, "too short to mean anything")
    return Intent(OTHER, "not recognised")


_HI_STRONG = {"kya", "kitna", "kitne", "kaise", "mujhe", "chahiye", "karna", "karwana", "banwana", "nahi", "nhi",
              "padega", "lagega", "batao", "hai", "hain", "kaha", "kahan", "kidhar", "hamara", "hamra", "mera", "aapka",
              "apki", "bhejo", "dijiye", "milega", "chalega", "accha", "acha", "haan", "theek", "krna", "karo", "kro"}
_HI_WEAK = {"ka", "ke", "ki", "ho", "ye", "yeh", "do", "de", "bhai", "bhi", "ji", "h", "se", "pe", "me", "mein", "aap", "ap"}


def is_hinglish(text: Optional[str]) -> bool:
    """Did the person write in Hindi / Hinglish? (Then we may answer in Hinglish.)"""
    t = normalize(text or "")
    if re.search(r"[\u0900-\u097f]", t):
        return True
    words = re.findall(r"[a-z]+", t)
    strong = sum(w in _HI_STRONG for w in words)
    weak = sum(w in _HI_WEAK for w in words)
    return strong >= 1 or weak >= 2


_QUESTION = [r"\?", r"\bkya\b", r"\bchal(ega|egi|ta)\b", r"\bwill\b", r"\bdoes\b", r"\bdo\s+(you|they|it)\b", r"\bcan\b",
             r"\bwork", r"\bkaam\b", r"\bhoga\b", r"\bhogi\b", r"\bpossible\b", r"\bmilega\b", r"\bhai\s*$", r"\bkaise\b"]


def is_question(text: Optional[str]) -> bool:
    return _any(_QUESTION, normalize(text or ""))
