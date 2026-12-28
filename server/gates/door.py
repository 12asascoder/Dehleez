"""The door: who is there, why, and a message for the resident."""
from .. import config, db
from ..engine import Gate, Reply
from ..understand import _plain

GREETING = {"en": "Welcome. I am Dehleez, an AI doorkeeper. May I have your name?",
            "hi": "नमस्ते। मैं दहलीज़ हूँ, एक एआई दरबान। आपका शुभ नाम?"}
ASK = {
    "name": {"en": "May I have your name?", "hi": "आपका शुभ नाम?"},
    "purpose": {"en": "What brings you here?", "hi": "आप किस काम से आए हैं?"},
    "company": {"en": "Which company is it from?", "hi": "यह किस कंपनी से है?"},
    "company_service": {"en": "Which company are you from?", "hi": "आप किस कंपनी से हैं?"},
    "resident": {"en": "Who are you here to see?", "hi": "आप किनसे मिलने आए हैं?"},
    "reason": {"en": "In a few words, what is it about?", "hi": "थोड़े शब्दों में बताइए, क्या काम है?"},
    "offer_message": {"en": "Would you like to add a message?", "hi": "क्या आप कोई संदेश जोड़ना चाहेंगे?"},
    "message": {"en": "Please say your message.", "hi": "कृपया अपना संदेश बोलिए।"},
    "confirm_message": {"en": "Your message: {message}. Shall I save it?", "hi": "आपका संदेश: {message}। क्या इसे सहेज लूँ?"},
}
CONFIRM = {
    "delivery": {"en": "{name}, with a delivery from {company}. Is that right?",
                 "hi": "{name}, {company} की डिलीवरी। क्या यह सही है?"},
    "guest": {"en": "{name}, here to see {resident}. Is that right?",
              "hi": "{name}, {resident} से मिलने के लिए। क्या यह सही है?"},
    "service": {"en": "{name} from {company}, for service work. Is that right?",
                "hi": "{name}, {company} से, सर्विस के काम के लिए। क्या यह सही है?"},
    "other": {"en": "{name}. You said: {reason}. Is that right?",
              "hi": "{name}। आपने कहा: {reason}। क्या यह सही है?"},
}
THANKS = {"en": "Thank you.", "hi": "धन्यवाद।"}
FIX = {"en": "Which part is wrong, the name or {other}?", "hi": "क्या गलत है, नाम या {other}?"}
FIX_WORDS = {
    "company": {"en": "the company", "hi": "कंपनी"},
    "resident": {"en": "the person you are visiting", "hi": "जिनसे आप मिलने आए हैं"},
    "reason": {"en": "the reason", "hi": "काम"},
}
FIELD_WORDS = {
    "name": "name naam नाम",
    "company": "company कंपनी",
    "resident": "person visiting resident who meet जिनसे मिलने किनसे व्यक्ति",
    "reason": "reason work काम वजह कारण",
    "purpose": "purpose delivery guest visit मकसद",
}
SAY_PURPOSE = {"en": "You can say delivery, guest, service, or something else.",
               "hi": "आप कह सकते हैं: डिलीवरी, मेहमान, सर्विस, या कुछ और।"}
SAY_YES_NO = {"en": "Please say yes or no.", "hi": "कृपया हाँ या नहीं कहिए।"}
SAY_NAME = {"en": "Please say only your name, slowly.", "hi": "कृपया केवल अपना नाम धीरे से कहिए।"}

SENT = {"en": "I have sent this to the resident. Please wait for an answer.",
        "hi": "मैंने यह निवासी को भेज दिया है। कृपया जवाब का इंतज़ार कीजिए।"}
NO_ANSWER = {"en": "There is no answer yet. Your visit is saved.", "hi": "अभी जवाब नहीं आया। आपका आना सहेज लिया गया है।"}
# What a resident can answer with one tap. The phone shows its own labels for these.
ANSWERS = {
    "reception": {"en": "Please leave it at the reception. Thank you.", "hi": "कृपया इसे रिसेप्शन पर छोड़ दीजिए। धन्यवाद।"},
    "doorstep": {"en": "Please leave it at the door. Thank you.", "hi": "कृपया इसे दरवाज़े पर रख दीजिए। धन्यवाद।"},
    "neighbour": {"en": "Please leave it with a neighbour. Thank you.", "hi": "कृपया इसे पड़ोसी के पास छोड़ दीजिए। धन्यवाद।"},
    "coming": {"en": "Please wait here. Someone will come to you.", "hi": "कृपया यहीं रुकिए। कोई आपके पास आएगा।"},
    "later": {"en": "Please come back later. Thank you.", "hi": "कृपया बाद में आइए। धन्यवाद।"},
    "decline": {"en": "The resident cannot help with this. Thank you for coming.", "hi": "निवासी इसमें मदद नहीं कर सकते। आने के लिए धन्यवाद।"},
}
SAVED = {"en": "Thank you. I have saved this for the resident.", "hi": "धन्यवाद। मैंने यह निवासी के लिए सहेज लिया है।"}
SAVED_DELIVERY = {"en": "I have saved this for the resident. I have no instructions on where to leave it.",
                  "hi": "मैंने यह निवासी के लिए सहेज लिया है। इसे कहाँ रखना है, यह मुझे नहीं बताया गया।"}
MESSAGE_SAVED = {"en": "Your message is saved. Thank you, and goodbye.", "hi": "आपका संदेश सहेज लिया है। धन्यवाद, नमस्ते।"}
NO_MESSAGE = {"en": "Very well. Thank you, and goodbye.", "hi": "ठीक है। धन्यवाद, नमस्ते।"}
NO_SALES = {"en": "Thank you for coming, but I do not accept sales visits here. Good day to you.",
            "hi": "आने के लिए धन्यवाद, पर यहाँ बिक्री के लिए आना मना है। आपका दिन शुभ हो।"}
HUMAN = {"en": "I cannot connect you to a person right now. I have saved your request. Goodbye.",
         "hi": "मैं अभी आपको किसी इंसान से जोड़ नहीं सकता। मैंने आपका अनुरोध सहेज लिया है। नमस्ते।"}

LINES = [GREETING, THANKS, *ASK.values(), SAY_PURPOSE, SAY_YES_NO, SAY_NAME, SAVED, SAVED_DELIVERY, MESSAGE_SAVED,
         NO_MESSAGE, SENT, NO_ANSWER, *ANSWERS.values(), NO_SALES, HUMAN, {"en": "Is that right?", "hi": "क्या यह सही है?"},
         {"en": "Shall I save it?", "hi": "क्या इसे सहेज लूँ?"}]

ALSO_NEEDED = {"delivery": "company", "guest": "resident", "service": "company", "other": "reason"}


class Door(Gate):
    saved: int | None = None  # the stored message, once there is one

    def open(self) -> Reply:
        self.expects = "name"
        self.last = Reply([(GREETING, {})], "warm")
        return self.last

    def question(self):
        if self.expects == "confirm":
            return [(CONFIRM[self.details["purpose"]], self.details)]
        if self.expects == "fix":
            return [(FIX, {"other": FIX_WORDS[ALSO_NEEDED[self.details["purpose"]]]})]
        if self.expects == "company" and self.details.get("purpose") == "service":
            return [(ASK["company_service"], {})]
        return [(ASK[self.expects], self.details)]

    def choices(self):
        if self.expects == "purpose":
            return [(SAY_PURPOSE, {})]
        if self.expects.startswith(("confirm", "offer")):
            return [*self.question(), (SAY_YES_NO, {})]
        if self.expects == "name":
            return [(SAY_NAME, {})]
        return self.question()

    def advance(self, reading, text) -> Reply | None:
        said = " ".join(text.split()).strip(" .।?!,")[:300]
        intent = reading.intent
        match self.expects:
            case "confirm" if intent == "yes":
                return self._save()
            case "offer_message":
                if intent == "no":
                    return Reply([(NO_MESSAGE, {})], "warm", done=True)
                if intent == "yes":
                    return self._ask("message")
                self.details["message"] = said
                return self._ask("confirm_message")
            case "message":
                self.details["message"] = said
                return self._ask("confirm_message")
            case "confirm_message":
                if intent == "yes":
                    db.add_to_message(self.saved, message=self.details["message"])
                    return Reply([(MESSAGE_SAVED, {})], "warm", done=True)
                return self._ask("message") if intent == "no" else None
            case "reason":
                self.details["reason"] = said
                return self._next()
            case "fix":
                wrong = [f for f, words in FIELD_WORDS.items() if set(words.split()) & set(_plain(text).split())]
                if not wrong:
                    return None
                for part in wrong:
                    self.details.pop(part, None)
                return self._next()

        found = reading.details()
        if self.expects == "purpose" and found.get("purpose") == "other" and len(said.split()) >= 3:
            found["reason"] = said
        if self.expects == "confirm" and not found:
            return self._ask("fix") if intent == "no" else None
        if intent in ("yes", "no") and not found:
            return None
        if self.expects not in ("name", "confirm", "fix"):
            # A later answer does not quietly rename the visitor
            found = {k: v for k, v in found.items() if k != "name" or "name" not in self.details}
        self.details |= found
        return self._next()

    def _next(self) -> Reply:
        """Ask for the first thing that is still missing."""
        purpose = self.details.get("purpose")
        if purpose == "sales":
            return Reply([(NO_SALES, {})], "refusing", done=True)
        for need in ("name", "purpose", ALSO_NEEDED.get(purpose)):
            if need and need not in self.details:
                return self._ask(need)
        return self._ask("confirm")

    def _ask(self, what: str) -> Reply:
        self.expects = what
        thanks = [(THANKS, {})] if what == "purpose" else []  # for the name just given
        return Reply([*thanks, *self.question()])

    def _save(self) -> Reply:
        if not self.saved:
            self.saved = db.save_message("door", self._summary() | {"options": self._options()})
        self.expects = "offer_message"
        self.past.clear()  # it is saved now, so there is no going back
        return Reply([], alert=self.saved)

    def _options(self) -> list[str]:
        if self.details.get("purpose") == "delivery":
            return ["reception", "doorstep", "neighbour", "later"]
        return ["coming", "later", "decline"]

    def alerted(self, message_id, delivered):
        item = db.message(message_id) or {}  # the resident may clear the log at any moment
        if delivered:
            self.expects, self.watching, self.patience = "wait", message_id, config.REPLY_SECONDS
            return Reply([(SENT, {})], "warm")
        if item.get("wants_human"):
            return Reply([(HUMAN, {})], "concerned", done=True)
        self.expects = "offer_message"
        first = SAVED_DELIVERY if self.details["purpose"] == "delivery" else SAVED
        return Reply([(first, {}), *self.question()])

    def resolved(self, item):
        if item and item.get("answer") not in ANSWERS:
            return None
        self.watching = None
        if item:
            return Reply([(ANSWERS[item["answer"]], {})],
                         "concerned" if item["answer"] in ("later", "decline") else "warm", done=True)
        self.expects = "offer_message"
        return Reply([(NO_ANSWER, {}), *self.question()], "concerned")

    def _summary(self) -> dict:
        keep = ("name", "purpose", ALSO_NEEDED.get(self.details.get("purpose")))
        return {key: self.details[key] for key in keep if key in self.details}

    def can_undo(self, step):
        return not (step == "confirm" and self.saved)

    def call_human(self) -> Reply:
        if self.saved:
            db.add_to_message(self.saved, wants_human=True)
        else:
            self.saved = db.save_message(
                "door", self._summary() | {"options": ["coming", "later", "decline"], "wants_human": True})
        return Reply([], alert=self.saved)
