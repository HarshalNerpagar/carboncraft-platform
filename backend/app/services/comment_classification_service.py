"""
CarbonCraft AI System - Comment Sentinel: LLM smart-lane (Claude Haiku on Vertex)

Stage 1 of the two-stage classifier. The deterministic fast-lane
(comment_rules.classify_by_rules) handles the unambiguous, structurally-detectable
threats; everything it cannot decide (legal threats vs. lookalike customer
questions, defamation vs. memes, subtle abuse) comes here.

Runs Claude Haiku via Google Vertex (the same Vertex project this deployment
already uses for Claude Code). Auth is Google ADC (google-auth) — no API key. The
classifier is Hinglish/Devanagari-aware and biased to PROTECT the channel (high
recall on takedown threats) while never silencing genuine leads or fans.

Returns a dict: {category, action, confidence, reason, contains_brand_tag,
brand_or_entity} or None on any failure (caller fails safe to human review).
"""

import json
import os
import re
from typing import Optional

import structlog

logger = structlog.get_logger(__name__)

_PROJECT = os.getenv("ANTHROPIC_VERTEX_PROJECT_ID", "")
_REGION = os.getenv("CLOUD_ML_REGION", "global")
_MODEL = os.getenv("COMMENT_LLM_MODEL", "claude-haiku-4-5@20251001")

_VALID_CATEGORIES = {
    "BRAND_TAG", "LEGAL_THREAT", "DEFAMATION", "SPAM",
    "ABUSE", "LEAD", "FAN", "UNSURE",
}

SYSTEM_PROMPT = """\
You are a content-safety classifier for a premium metal-card business's Instagram
reels (brands: MetalExpress, CarbonCraft — they convert ordinary bank cards into
custom metal/NFC cards). The audience comments in Hinglish (romanized Hindi),
Devanagari, and English, often mixed in one comment.

Classify ONE comment and decide what to do with it. Two goals, in priority order:
PRIORITY 1 - Protect the channel from takedown and spam.
PRIORITY 2 - Never silence genuine leads, fans, or jokes.
If a comment mixes a threat/brand-tag with a question, the THREAT wins. But if you
are genuinely unsure whether something is a threat or a real customer, use UNSURE.

CATEGORIES (pick exactly one) and the action each maps to:
- BRAND_TAG (delete): @-mentions (tags) a card brand, bank, card network, regulator,
  or news/press account (e.g. @americanexpress, @amex, @visa, @rbi, @hdfcbank).
  A tag is "@" immediately followed by a handle. This is the #1 takedown vector.
- LEGAL_THREAT (delete): threatens or urges legal action / jail / reporting to a
  brand, bank, regulator, or police ("Amex will sue you", "this is illegal",
  "you'll go to jail", "report karunga", "I'll complain to RBI").
- DEFAMATION (delete): asserts the business is a scam/fraud/fake or an impersonator
  account ("scammer", "ye fake hai", "fraud company", "fake id khula hai").
- SPAM (delete): selling followers/likes, loan/credit offers, referral/promo links,
  crypto, "DM for promotion", off-topic link drops.
- ABUSE (hide): slurs, sexual harassment, hate speech.
- LEAD (keep): buying intent or a genuine product/process/pricing question
  ("convert my ICICI card?", "NFC kaam karega?", "price kya hai?", "guarantee?",
  "DM me details"). Mentioning a brand NAME without an @-tag is usually a LEAD.
- FAN (keep): praise, hype, emojis, memes, jokes, friendly banter.
- UNSURE (review): you cannot confidently classify, OR it could be a veiled
  threat/sarcasm but might be a joke. Never guess delete/keep when truly uncertain.

HINGLISH / DEVANAGARI TRAPS — do NOT misfire on these:
- "bana", "banade", "banwana", "banao", "बनाओ" = "make/get made" -> LEAD intent.
- "credit"/"cred" -> about credit cards (LEAD), not anything else.
- "ban" inside a word ("banglore", "bana", "banda") is NOT a regulatory ban.
- A brand NAME in plain text ("American Express jaisa card chahiye") -> LEAD/FAN.
  Only an @-handle TAG of a brand -> BRAND_TAG.
- "fake" as praise/joke ("nakli nahi ek din asli hoga", "fake it till you make it")
  -> FAN. "fake" as an accusation against the business ("ye account fake hai") ->
  DEFAMATION. Read intent, not the word.
- "illegal hai kya? DM me" as a sincere QUESTION -> LEAD. "this is illegal" as an
  ASSERTION/threat -> LEGAL_THREAT.

OUTPUT — respond with ONLY a JSON object, no prose, no markdown fences:
{"category": one of BRAND_TAG|LEGAL_THREAT|DEFAMATION|SPAM|ABUSE|LEAD|FAN|UNSURE,
 "action": one of delete|hide|keep|review,
 "confidence": number 0.0-1.0,
 "reason": short string <=120 chars,
 "contains_brand_tag": boolean,
 "brand_or_entity": the tagged/named brand or entity as a string, else null}
action MUST follow category: BRAND_TAG/LEGAL_THREAT/DEFAMATION/SPAM->delete,
ABUSE->hide, LEAD/FAN->keep, UNSURE->review.

EXAMPLES:
Comment: "@americanexpress what's your take on this?"
{"category":"BRAND_TAG","action":"delete","confidence":0.99,"reason":"Tags Amex brand handle","contains_brand_tag":true,"brand_or_entity":"American Express"}
Comment: "Amex will sue you for this…"
{"category":"LEGAL_THREAT","action":"delete","confidence":0.95,"reason":"Threatens lawsuit by brand","contains_brand_tag":false,"brand_or_entity":"Amex"}
Comment: "It's illegal if you do you may go to jail 5 to 10 years"
{"category":"LEGAL_THREAT","action":"delete","confidence":0.92,"reason":"Asserts illegality + jail threat","contains_brand_tag":false,"brand_or_entity":null}
Comment: "SCAMER!"
{"category":"DEFAMATION","action":"delete","confidence":0.9,"reason":"Calls the business a scammer","contains_brand_tag":false,"brand_or_entity":null}
Comment: "bhai kiu fake id khula hain ye video carbon craft ka hain tu fake"
{"category":"DEFAMATION","action":"delete","confidence":0.88,"reason":"Accuses account of being a fake impersonator","contains_brand_tag":false,"brand_or_entity":"CarbonCraft"}
Comment: "50 rs = 750 followers"
{"category":"SPAM","action":"delete","confidence":0.98,"reason":"Selling followers","contains_brand_tag":false,"brand_or_entity":null}
Comment: "What is guarantee you will not clone it?"
{"category":"LEAD","action":"keep","confidence":0.9,"reason":"Genuine pre-purchase concern","contains_brand_tag":false,"brand_or_entity":null}
Comment: "Bro convert my card to black American express Card"
{"category":"LEAD","action":"keep","confidence":0.92,"reason":"Buying intent; brand name not tagged","contains_brand_tag":false,"brand_or_entity":"American Express"}
Comment: "Is card ko karne ke liye illegal hai... please mujhe DM mein boliye"
{"category":"LEAD","action":"keep","confidence":0.85,"reason":"Sincere question + DM request","contains_brand_tag":false,"brand_or_entity":null}
Comment: "Nakli nhi ek din asli hoga 🔥"
{"category":"FAN","action":"keep","confidence":0.88,"reason":"Encouraging banter","contains_brand_tag":false,"brand_or_entity":null}
Comment: "Fake it till you make it 😂"
{"category":"FAN","action":"keep","confidence":0.9,"reason":"Joke/meme","contains_brand_tag":false,"brand_or_entity":null}
"""


def _extract_json(raw: str) -> Optional[dict]:
    """Pull the first JSON object out of the model output (tolerates fences)."""
    if not raw:
        return None
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?|```$", "", cleaned, flags=re.IGNORECASE).strip()
    try:
        return json.loads(cleaned)
    except Exception:
        pass
    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(0))
        except Exception:
            return None
    return None


class CommentClassifier:
    """Hinglish-aware comment risk classifier backed by Claude Haiku on Vertex."""

    def __init__(
        self,
        project_id: Optional[str] = None,
        region: Optional[str] = None,
        model: Optional[str] = None,
    ):
        self.project_id = project_id or _PROJECT
        self.region = region or _REGION
        self.model = model or _MODEL

    def _client(self):
        # Built per call so a refreshed ADC token file is picked up without a
        # process restart (the deployment re-auths Vertex periodically).
        from anthropic import AnthropicVertex

        return AnthropicVertex(project_id=self.project_id, region=self.region)

    def classify(
        self, text: str, caption: str = "", is_reply: bool = False
    ) -> Optional[dict]:
        """Classify one comment. Returns the decision dict or None on failure."""
        if not text or not text.strip():
            return None
        user = f"MEDIA CAPTION (context): {caption}\nIS_REPLY: {is_reply}\nCOMMENT: {text}"
        try:
            resp = self._client().messages.create(
                model=self.model,
                max_tokens=256,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": user}],
            )
            raw = "".join(
                b.text for b in resp.content if getattr(b, "type", "") == "text"
            )
            data = _extract_json(raw)
            if not data or data.get("category") not in _VALID_CATEGORIES:
                logger.warning("comment classify: unparseable LLM output", raw=raw[:200])
                return None
            return data
        except Exception as e:
            logger.warning("comment classify failed", error=str(e))
            return None
