"""Vendor screening: compares names with an invented list. A person reviews every possible match."""
import re

from .. import db, screening
from ..engine import Gate, Reply
from ..understand import bare

GREETING = {"en": "Hello. I am Dehleez, an AI doorkeeper. This is a demo with an invented list. What is the company called?",
            "hi": "नमस्ते। मैं दहलीज़ हूँ, एक एआई दरबान। यह काल्पनिक सूची वाला डेमो है। कंपनी का नाम क्या है?"}
ASK = {
    "vendor": {"en": "What is the company called?", "hi": "कंपनी का नाम क्या है?"},
    "country": {"en": "Which country is it in?", "hi": "वह किस देश में है?"},
    "owners": {"en": "Who owns it? Say each name, with and between them.",
               "hi": "उसके मालिक कौन हैं? हर नाम के बीच में और कहिए।"},
    "confirm": {"en": "{company}, in {country}, owned by {names}. Is that right?",
                "hi": "{company}, देश {country}, मालिक {names}। क्या यह सही है?"},
}
AGAIN = {"en": "Then let us start again.", "hi": "तो फिर से शुरू करते हैं।"}
SAY_YES_NO = {"en": "Please say yes or no.", "hi": "कृपया हाँ या नहीं कहिए।"}
NONE = {"en": "No match found on the test list. This is only a demo and proves nothing about the company.",
        "hi": "परीक्षण सूची में कोई मिलान नहीं मिला। यह केवल डेमो है और कंपनी के बारे में कुछ साबित नहीं करता।"}
POSSIBLE = {"en": "Possible match, needs human review. {said} is similar to {name} on the test list, with a score of {score} out of 100. It may well be someone else.",
            "hi": "संभावित मिलान, इंसान की जाँच ज़रूरी है। {said} परीक्षण सूची के {name} से मिलता है, 100 में से {score} अंक। यह कोई और भी हो सकता है।"}
SENT = {"en": "I have sent it to the resident for review.", "hi": "मैंने इसे जाँच के लिए निवासी को भेज दिया है।"}
SAVED = {"en": "It is saved for the resident to review.", "hi": "यह निवासी की जाँच के लिए सहेज लिया गया है।"}
HUMAN = {"en": "I have saved a note that you want to speak with a person. Goodbye.",
         "hi": "मैंने लिख लिया है कि आप किसी इंसान से बात करना चाहते हैं। नमस्ते।"}
LINES = [GREETING, ASK["vendor"], ASK["country"], ASK["owners"], AGAIN, SAY_YES_NO, NONE, SENT, SAVED, HUMAN]
JOINED = {"en": " and ", "hi": " और "}


class Vendor(Gate):
    saved: int | None = None

    def open(self) -> Reply:
        self.expects = "vendor"
        self.last = Reply([(GREETING, {})], "warm")
        return self.last

    def question(self):
        owners = self.details.get("owners", [])
        names = {lang: word.join(owners) for lang, word in JOINED.items()}
        return [(ASK[self.expects], self.details | {"names": names})]

    def choices(self):
        return [*self.question(), (SAY_YES_NO, {})] if self.expects == "confirm" else self.question()

    def advance(self, reading, text):
        said = bare(text)
        match self.expects:
            case "vendor" if said:
                self.details["company"] = said
                return self._ask("country")
            case "country" if said:
                self.details["country"] = said
                return self._ask("owners")
            case "owners":
                owners = [name.strip() for name in re.split(r",|\band\b|(?<=\s)और(?=\s)|(?<=\s)एवं(?=\s)", said) if name.strip()]
                if not owners:
                    return None
                self.details["owners"] = owners[:6]
                return self._ask("confirm")
            case "confirm" if reading.intent == "yes":
                if not self.saved:
                    matches = screening.screen([self.details["company"], *self.details["owners"]])
                    self.saved = db.save_message("vendor", self.details | {"matches": matches})
                return Reply([], alert=self.saved)
            case "confirm" if reading.intent == "no":
                self.details, self.expects = {}, "vendor"
                return Reply([(AGAIN, {}), *self.question()])
        return None

    def _ask(self, what):
        self.expects = what
        return Reply(self.question())

    def alerted(self, message_id, delivered):
        item = db.message(message_id) or {"gate": ""}
        if item["gate"] == "vendor" and not item.get("wants_human"):
            if not item["matches"]:
                return Reply([(NONE, {})], "warm", done=True)
            return Reply([(POSSIBLE, item["matches"][0]), (SENT if delivered else SAVED, {})], "concerned", done=True)
        return Reply([(HUMAN, {})], done=True)

    def call_human(self):
        return Reply([], alert=db.save_message("door", {"wants_human": True, "purpose": "other"}))
