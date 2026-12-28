"""Action approval: holds a mock payment until the resident taps a decision on a paired phone.
Nothing that is said here can approve it."""
from .. import approvals, config, db, numbers, screening
from ..engine import Gate, Reply
from ..understand import bare, by_rules

GREETING = {"en": "Hello. I am Dehleez, an AI doorkeeper. This is a demo, and no real money moves.",
            "hi": "नमस्ते। मैं दहलीज़ हूँ, एक एआई दरबान। यह डेमो है, असली पैसा नहीं जाता।"}
NO_VENDOR = {"en": "A vendor must be screened before a payment. Please open vendor screening first.",
             "hi": "भुगतान से पहले विक्रेता की जाँच ज़रूरी है। कृपया पहले विक्रेता जाँच खोलिए।"}
ASK = {
    "vendor": {"en": "Which screened vendor is it for?", "hi": "यह किस जाँचे गए विक्रेता के लिए है?"},
    "amount": {"en": "How many rupees?", "hi": "कितने रुपये?"},
    "confirm": {"en": "A mock payment of {amount} rupees to {vendor}. Is that right?",
                "hi": "{vendor} को {amount} रुपये का नकली भुगतान। क्या यह सही है?"},
}
SAY_YES_NO = {"en": "Please say yes or no.", "hi": "कृपया हाँ या नहीं कहिए।"}
AWAITING = {"en": "The resident has two minutes to decide on their phone. Please wait.",
            "hi": "निवासी के पास फ़ोन पर फ़ैसला करने के लिए दो मिनट हैं। कृपया इंतज़ार कीजिए।"}
HELD = {"en": "This payment is held. The resident must first review a possible match.",
        "hi": "यह भुगतान रोका गया है। निवासी को पहले संभावित मिलान जाँचना होगा।"}
UNREACHED = {"en": "No phone is connected, so nothing is approved. The request is saved.",
             "hi": "कोई फ़ोन जुड़ा नहीं है, इसलिए कुछ मंज़ूर नहीं हुआ। अनुरोध सहेज लिया गया है।"}
APPROVED = {"en": "The resident approved it on their phone. This is a demo, so no money was sent.",
            "hi": "निवासी ने अपने फ़ोन पर मंज़ूरी दी। यह डेमो है, इसलिए पैसा नहीं भेजा गया।"}
DENIED = {"en": "The resident denied this payment. Nothing was sent.", "hi": "निवासी ने यह भुगतान नामंज़ूर किया। कुछ नहीं भेजा गया।"}
EXPIRED = {"en": "Nobody decided in time, so the request has expired. Nothing was sent.",
           "hi": "समय पर फ़ैसला नहीं हुआ, इसलिए अनुरोध समाप्त हो गया। कुछ नहीं भेजा गया।"}
STILL_HELD = {"en": "It is still held for review. You can come back later.", "hi": "यह अभी भी जाँच के लिए रुका है। आप बाद में आ सकते हैं।"}
ONLY_TAP = {"en": "I cannot approve it by voice. Only a tap on the resident's phone can.",
            "hi": "मैं बोलने से मंज़ूर नहीं कर सकता। केवल निवासी के फ़ोन पर छूने से होगा।"}
CHANGED = {"en": "Changed to {amount} rupees. Any earlier decision is void.", "hi": "रकम बदलकर {amount} रुपये की गई। पहले का फ़ैसला रद्द है।"}
UNKNOWN = {"en": "I have no screened vendor with that name.", "hi": "उस नाम का कोई जाँचा हुआ विक्रेता मेरे पास नहीं है।"}
LINES = [GREETING, NO_VENDOR, UNKNOWN, ASK["vendor"], ASK["amount"], SAY_YES_NO, AWAITING, HELD, UNREACHED, APPROVED, DENIED,
         EXPIRED, STILL_HELD, ONLY_TAP]
LIMIT = 10_000_000


class Approve(Gate):
    saved: int | None = None
    vendor: dict | None = None
    state: str = ""

    def open(self) -> Reply:
        self.screened = [item for item in reversed(db.messages()) if item["gate"] == "vendor"]
        if not self.screened:
            self.last = Reply([(GREETING, {}), (NO_VENDOR, {})], "concerned", done=True)
            return self.last
        self.expects = "vendor"  # do not name the vendors: anyone may be listening
        self.last = Reply([(GREETING, {}), *self.question()], "warm")
        return self.last

    def question(self):
        return [(ASK[self.expects], {"vendor": self.vendor and self.vendor["company"], "amount": self.details.get("amount")})]

    def choices(self):
        if self.expects == "vendor":
            return [(UNKNOWN, {}), *self.question()]
        return [*self.question(), (SAY_YES_NO, {})] if self.expects == "confirm" else self.question()

    def advance(self, reading, text):
        match self.expects:
            case "vendor":
                best = max(self.screened, key=lambda v: screening.similarity(bare(text), v["company"]))
                if screening.similarity(bare(text), best["company"]) < screening.REVIEW_FROM:
                    return None
                self.vendor = best
                return self._ask("amount")
            case "amount":
                amount = numbers.amount(text)
                if not amount or amount > LIMIT:
                    return None
                self.details["amount"] = amount
                return self._ask("confirm")
            case "confirm" if reading.intent == "no":
                return self._ask("vendor")
            case "confirm" if reading.intent == "yes":
                vendor = db.message(self.vendor["id"])
                if not vendor:  # the resident cleared the log meanwhile
                    return Reply([(NO_VENDOR, {})], "concerned", done=True)
                self.saved = self.saved or approvals.propose(vendor, self.details["amount"])
                return Reply([], alert=self.saved)
        return None

    def _ask(self, what):
        self.expects = what
        return Reply(self.question())

    def alerted(self, message_id, delivered):
        if not self.saved:
            return Reply([(UNREACHED, {})], done=True)
        if not delivered:
            return Reply([(UNREACHED, {})], "concerned", done=True)
        self.expects, self.watching = "wait", message_id
        return self._report(approvals.current(message_id))

    def _report(self, action) -> Reply:
        """Say what state the action is in, and stop watching when it is final."""
        self.state = action["state"] if action else "expired"
        self.patience = config.APPROVAL_SECONDS + 0.5
        if self.state == "awaiting":
            return Reply([(AWAITING, {})])
        if self.state == "held":
            return Reply([(HELD, {})], "concerned")
        self.watching = None
        line, mood = {"approved": (APPROVED, "warm"), "denied": (DENIED, "refusing"),
                      "expired": (EXPIRED, "concerned")}[self.state]
        return Reply([(line, {})], mood, done=True)

    def resolved(self, item):
        action = approvals.current(self.saved)
        if item is None and action and action["state"] == "held":
            self.watching = None
            return Reply([(STILL_HELD, {})], "concerned", done=True)
        if action and action["state"] == self.state and item is not None and self.state in ("awaiting", "held"):
            return None  # nothing new to say
        return self._report(action)

    async def hear(self, text):
        # While waiting, a new sum of money is a change: the old request must not be approved
        amount = numbers.amount(text) if self.expects == "wait" and self.saved else None
        if amount and amount <= LIMIT and amount != self.details["amount"] and by_rules(text, "wait").intent == "answer":
            self.details["amount"] = amount
            try:
                await approvals.change(self.saved, amount=amount)
            except approvals.Refused:
                return self._report(None)
            self.state = approvals.current(self.saved)["state"]
            self.last = Reply([(CHANGED, {"amount": amount}), (AWAITING if self.state == "awaiting" else HELD, {})])
            return self.last
        return await super().hear(text)

    def while_waiting(self, text):
        return Reply([(ONLY_TAP, {}), (AWAITING if self.state == "awaiting" else HELD, {})], "refusing")

    def call_human(self):
        return Reply([], alert=self.saved or db.save_message("door", {"wants_human": True, "purpose": "other"}))
