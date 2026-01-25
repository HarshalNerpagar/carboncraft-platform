# CarbonCraft AI Model Routing Configuration
## Haiku 4.5 (Simple) vs Sonnet 4.5 (Complex) vs Human Escalation

---

## ROUTING DECISION TREE

```
                    ┌─────────────────┐
                    │ Incoming Message│
                    └────────┬────────┘
                             │
              ┌──────────────┴──────────────┐
              │ Check for ESCALATION triggers│
              └──────────────┬──────────────┘
                             │
         ┌───────────────────┴───────────────────┐
         │YES                                     │NO
         ▼                                        ▼
┌────────────────┐                    ┌───────────────────┐
│ ROUTE TO HUMAN │                    │Check for COMPLEX  │
│    AGENT       │                    │    triggers       │
└────────────────┘                    └─────────┬─────────┘
                                                │
                           ┌────────────────────┴────────────────────┐
                           │YES                                       │NO
                           ▼                                          ▼
                  ┌─────────────────┐                     ┌─────────────────┐
                  │ ROUTE TO SONNET │                     │ ROUTE TO HAIKU  │
                  │   (Complex)     │                     │   (Simple)      │
                  └─────────────────┘                     └─────────────────┘
```

---

## ESCALATION TRIGGERS → HUMAN AGENT

**Priority: Check these FIRST before any AI routing**

```python
ESCALATION_TRIGGERS = {
    
    # Explicit human request (any language)
    "explicit_request": [
        "agent", "human", "person", 
        "call karo", "baat karao", "manager",
        "kisi aur se baat", "supervisor",
        "real person", "insan se baat"
    ],
    
    # Refund/money issues
    "financial_complaints": [
        "refund", "money back", "paisa wapas",
        "return my money", "fraud ho gaya",
        "scam", "dhoka", "cheat"
    ],
    
    # Anger indicators (pattern-based)
    "anger_signals": [
        # CAPS detection
        lambda msg: sum(1 for c in msg if c.isupper()) / max(len(msg), 1) > 0.5,
        # Multiple punctuation
        lambda msg: "???" in msg or "!!!" in msg,
        # Explicit anger words
        "worst", "terrible", "pathetic", 
        "bakwas", "bekar", "ghatiya"
    ],
    
    # Post-delivery technical issues
    "delivery_issues": [
        "not working", "kaam nahi kar raha",
        "broken", "toot gaya", "chip nikli",
        "damaged", "galat card", "wrong card"
    ],
    
    # Threats
    "threats": [
        "police", "complaint", "case karunga",
        "consumer court", "legal action"
    ]
}

def should_escalate(message: str) -> bool:
    message_lower = message.lower()
    
    for category, triggers in ESCALATION_TRIGGERS.items():
        for trigger in triggers:
            if callable(trigger):
                if trigger(message):
                    return True
            elif trigger in message_lower:
                return True
    return False
```

---

## SONNET TRIGGERS → COMPLEX SALES

**Route to Sonnet 4.5 for nuanced handling**

```python
SONNET_TRIGGERS = {
    
    # Price objections (requires negotiation skills)
    "price_objection": [
        "mehenga", "mehnga", "expensive", "costly",
        "discount", "kam karo", "kam kar do",
        "budget", "afford", "bahut zyada",
        "itna kyun", "why so much",
        "website pe kam hai", "2999 dikhta hai",
        "last price", "final price", "best price"
    ],
    
    # Trust concerns (requires reassurance)
    "trust_concern": [
        "safe", "fraud", "scam", "fake",
        "trust", "bharosa", "real hai",
        "clone", "duplicate", "copy",
        "how do i know", "kaise pata",
        "genuine", "original"
    ],
    
    # Buying signals (requires closing skills)
    "buying_signal": [
        "payment", "pay kaise", "pay karu",
        "QR", "qr code", "scanner",
        "advance", "book", "confirm",
        "order place", "proceed", "ready",
        "address de do", "bhejo",
        "kab milega", "delivery date"
    ],
    
    # Negotiation & bulk orders
    "negotiation": [
        "2 cards", "3 cards", "multiple",
        "bulk order", "ek se zyada",
        "friend bhi", "group order"
    ],
    
    # Objection handling
    "delay_objection": [
        "sochna padega", "baad mein",
        "abhi nahi", "next month",
        "family se puchna", "ghar pe puchna"
    ],
    
    # Complex functionality questions
    "technical_complex": [
        "tap and pay", "NFC", "contactless",
        "international", "abroad", "foreign",
        "chip transfer", "DIY", "khud kaise"
    ],
    
    # Comparisons
    "comparison": [
        "xyz se kya farak", "better than",
        "compare", "difference", "versus",
        "dusri company", "competitor"
    ]
}

def route_to_sonnet(message: str) -> bool:
    message_lower = message.lower()
    
    for category, triggers in SONNET_TRIGGERS.items():
        for trigger in triggers:
            if trigger in message_lower:
                return True
    return False
```

---

## HAIKU TRIGGERS → SIMPLE QUERIES

**Route to Haiku 4.5 for cost efficiency**

```python
HAIKU_TRIGGERS = {
    
    # Greetings
    "greeting": [
        "hi", "hello", "namaste", "hey", "hlo",
        "hii", "good morning", "good evening",
        "namaskar", "pranam"
    ],
    
    # Basic pricing inquiry (not objection)
    "simple_pricing": [
        "price", "kitna", "cost", "rate",
        "charges", "fees", "kya price hai",
        "pricing", "kharcha"
    ],
    
    # Design browsing
    "design_browse": [
        "design", "dikhao", "show me",
        "catalogue", "catalog", "options",
        "sample", "photos", "pics"
    ],
    
    # Order status
    "order_status": [
        "order status", "tracking",
        "kahan hai", "dispatch hua",
        "shipped", "delivered"
    ],
    
    # Process inquiry (not objection)
    "process_inquiry": [
        "kaise", "how to", "procedure",
        "process", "steps", "tarika"
    ],
    
    # Simple confirmations
    "confirmation": [
        "ok", "okay", "theek hai", "thik",
        "done", "chalega", "sahi hai",
        "alright", "fine", "good"
    ],
    
    # Basic FAQs
    "faq": [
        "delivery time", "kitne din",
        "free delivery", "pickup",
        "material", "steel", "metal",
        "address kya hai", "location"
    ]
}

def route_to_haiku(message: str) -> bool:
    message_lower = message.lower()
    
    for category, triggers in HAIKU_TRIGGERS.items():
        for trigger in triggers:
            if trigger in message_lower:
                return True
    return False
```

---

## COMPLETE ROUTING FUNCTION

```python
from enum import Enum

class RouteDestination(Enum):
    HAIKU = "haiku"
    SONNET = "sonnet"
    HUMAN = "human"

def route_message(message: str) -> RouteDestination:
    """
    Routes incoming WhatsApp message to appropriate handler.
    
    Priority order:
    1. Human escalation (highest priority)
    2. Sonnet for complex sales
    3. Haiku for simple queries (default)
    """
    
    # Step 1: Check escalation triggers
    if should_escalate(message):
        return RouteDestination.HUMAN
    
    # Step 2: Check Sonnet triggers
    if route_to_sonnet(message):
        return RouteDestination.SONNET
    
    # Step 3: Default to Haiku
    return RouteDestination.HAIKU


# Example usage
test_messages = [
    "Hi",                                    # → HAIKU
    "kitna price hai",                       # → HAIKU
    "bahut mehenga hai bhai",               # → SONNET
    "ye fraud to nahi hai",                  # → SONNET
    "QR bhejo payment karna hai",            # → SONNET
    "REFUND KARO ABHI!!!",                   # → HUMAN
    "agent se baat karao",                   # → HUMAN
]

for msg in test_messages:
    route = route_message(msg)
    print(f"{msg[:30]:30} → {route.value}")
```

---

## ROUTING METRICS (Expected Distribution)

Based on conversation analysis:

| Route | Expected % | Cost Implication |
|-------|-----------|------------------|
| Haiku | 45-50% | Low cost |
| Sonnet | 40-45% | Medium cost |
| Human | 5-10% | High cost |

---

## CONVERSATION CONTEXT HANDLING

For multi-turn conversations, use context from previous messages:

```python
class ConversationRouter:
    def __init__(self):
        self.conversation_history = []
        self.current_route = RouteDestination.HAIKU
        
    def add_message(self, message: str, is_customer: bool):
        self.conversation_history.append({
            "message": message,
            "is_customer": is_customer,
            "timestamp": datetime.now()
        })
        
    def route_with_context(self, new_message: str) -> RouteDestination:
        # Check current message
        direct_route = route_message(new_message)
        
        # If escalation, always escalate
        if direct_route == RouteDestination.HUMAN:
            return RouteDestination.HUMAN
        
        # If conversation has buying signals in recent history,
        # keep it on Sonnet for closing
        if self._has_recent_buying_signals():
            return RouteDestination.SONNET
        
        # If customer previously had price/trust objection,
        # continue with Sonnet for follow-up
        if self._has_unresolved_objection():
            return RouteDestination.SONNET
            
        return direct_route
    
    def _has_recent_buying_signals(self, lookback=5):
        recent = self.conversation_history[-lookback:]
        buying_keywords = ["payment", "QR", "advance", "order", "confirm"]
        for entry in recent:
            if entry["is_customer"]:
                if any(kw in entry["message"].lower() for kw in buying_keywords):
                    return True
        return False
    
    def _has_unresolved_objection(self, lookback=10):
        # Check if price/trust objection exists without resolution
        recent = self.conversation_history[-lookback:]
        objection_found = False
        for entry in recent:
            if entry["is_customer"]:
                if any(kw in entry["message"].lower() for kw in ["mehenga", "safe", "trust"]):
                    objection_found = True
        return objection_found
```

---

## IMPLEMENTATION NOTES

### Haiku System Prompt (Shorter)
- Use condensed version of main prompt (~1,500 tokens)
- Focus on: Pricing table, FAQ answers, process explanation
- Exclude: Detailed objection handling, negotiation tactics

### Sonnet System Prompt (Full)
- Use complete system prompt (~4,200 tokens)
- Include: All objection playbooks, few-shot examples, psychological techniques
- Enable: Full negotiation capabilities

### Handoff Protocol
When escalating to human:
```
Agent: "Sir, main aapko hamari senior team se connect kar raha hoon. Woh aapki iss baat ka better solution de payenge. Ek minute please... 🙏"

[INTERNAL: Route to human queue with conversation summary]
```

When routing Haiku → Sonnet mid-conversation:
- Seamless (no customer-visible handoff)
- Pass full conversation context to Sonnet
- Sonnet continues naturally

---

## TESTING CHECKLIST

| Test Case | Expected Route | Verified |
|-----------|---------------|----------|
| "namaste" | HAIKU | ☐ |
| "price kya hai" | HAIKU | ☐ |
| "bahut mehenga hai discount do" | SONNET | ☐ |
| "fraud hai kya ye" | SONNET | ☐ |
| "payment kar deta hoon QR do" | SONNET | ☐ |
| "2 cards ke liye discount" | SONNET | ☐ |
| "REFUND KARO SCAM HAI" | HUMAN | ☐ |
| "agent se baat karao" | HUMAN | ☐ |
| "card not working" | HUMAN | ☐ |
