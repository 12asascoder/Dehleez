"""The caller gate: takes a message, and ends the conversation when somebody wants a code or money."""
import re

from .. import db, llm, numbers
from ..engine import Gate, Reply
from ..llm import Reading
from ..understand import _plain, by_rules

GREETING = {"en": "Hello. I am Dehleez, an AI doorkeeper taking messages. Who is calling, please?",
            "hi": "नमस्ते। मैं दहलीज़ हूँ, संदेश लेने वाला एआई दरबान। कौन बोल रहे हैं?"}
ASK = {
    "name": {"en": "May I have your name?", "hi": "आपका नाम?"},
    "reason": {"en": "Thank you. What is it about?", "hi": "धन्यवाद। किस बारे में बात करनी है?"},
    "offer_urgent": {"en": "Is it urgent?", "hi": "क्या यह ज़रूरी है?"},
    "callback": {"en": "Which number can the resident call back? You can also say no number.",
                 "hi": "निवासी किस नंबर पर फ़ोन करें? आप कोई नंबर नहीं भी कह सकते हैं।"},
}
CONFIRM = {"en": "{name}, about: {reason}. Is that right?", "hi": "{name}, विषय: {reason}। क्या यह सही है?"}
CONFIRM_NUMBER = {"en": "{name}, about: {reason}. The number is {spoken}. Is that right?",
                  "hi": "{name}, विषय: {reason}। नंबर है {spoken}। क्या यह सही है?"}
AGAIN = {"en": "Then let us start again.", "hi": "तो फिर से शुरू करते हैं।"}
SAY_DIGITS = {"en": "Please say the number one digit at a time, or say no number.",
              "hi": "कृपया नंबर एक-एक अंक करके बोलिए, या कहिए कोई नंबर नहीं।"}
SAY_YES_NO = {"en": "Please say yes or no.", "hi": "कृपया हाँ या नहीं कहिए।"}
SENT = {"en": "I have sent your message to the resident. Goodbye.", "hi": "मैंने आपका संदेश निवासी को भेज दिया है। नमस्ते।"}
SAVED = {"en": "I have saved your message for the resident. Goodbye.", "hi": "मैंने आपका संदेश निवासी के लिए सहेज लिया है। नमस्ते।"}
FRAUD = {"en": "I do not give codes, passwords or payments to anyone. I have to end this conversation. Goodbye.",
         "hi": "मैं किसी को कोड, पासवर्ड या भुगतान नहीं देता। मुझे यह बातचीत यहीं समाप्त करनी होगी। नमस्ते।"}
LINES = [GREETING, *ASK.values(), AGAIN, SAY_DIGITS, SAY_YES_NO, SENT, SAVED, FRAUD]

# Wider than at the door: here any talk of codes or money ends the conversation
WANTS_MONEY_OR_CODES = re.compile(
    r"\b(pay|payment|payments|transfer|deposit|refund|gift cards?|kyc|(card|account|cvv|aadhaar|pan) (number|details)"
    r"|(verification|security|secret) code|(four|six|4|6) ?-?digits?|code (you|that|i sent|we sent|which)"
    r"|send (me |us )?(the )?(money|cash|rupees))\b"
    r"|भुगतान|पेमेंट|खाता नंबर|खाते का|कार्ड (का )?नंबर|केवाईसी|के वाई सी|(छह|चार) अंक|कोड (बता|दी|भेज|दे)|पैसे|रिफंड")
NO_NUMBER = re.compile(r"\b(no number|no|none|skip|not needed)\b|नहीं|कोई नंबर|मत|रहने")


class Call(Gate):
    saved: int | None = None
    _fraud: bool = False

    def open(self) -> Reply:
        self.expects = "name"
        self.last = Reply([(GREETING, {})], "warm")
        return self.last

    async def hear(self, text):
        reading = by_rules(text, self.expects)
        if WANTS_MONEY_OR_CODES.search(_plain(text)):
            reading = Reading(intent="secret")
        elif self.expects == "reason" or reading.intent == "unclear":
            # The model may notice a disguised request. It can only make him stricter.
            read = await llm.read(self.expects, text)
            if read and (read.intent == "secret" or reading.intent == "unclear"):
                reading = read
        return await self.settle(self.apply(reading, text))

    def _apply(self, reading, text):
        if self._fraud:  # talking over the refusal does not undo it
            return Reply([], alert=self.saved)
        if reading.intent == "secret":
            self._fraud = True
            self.saved = db.save_message("call", self._summary() | {"fraud": True})
            return Reply([], alert=self.saved)
        return super()._apply(reading, text)

    def question(self):
        if self.expects == "confirm":
            number = self.details.get("callback")
            spoken = numbers.slowly(number) if number else ""
            return [(CONFIRM_NUMBER if number else CONFIRM, self.details | {"spoken": spoken})]
        return [(ASK[self.expects], {})]

    def choices(self):
        if self.expects == "callback":
            return [(SAY_DIGITS, {})]
        if self.expects.startswith(("confirm", "offer")):
            return [*self.question(), (SAY_YES_NO, {})]
        return self.question()

    def advance(self, reading, text):
        said = " ".join(text.split()).strip(" .।?!,")[:300]
        match self.expects:
            case "name":
                if not reading.name:
                    return None
                self.details["name"] = reading.name
                return self._ask("reason")
            case "reason":
                self.details["reason"] = said
                return self._ask("offer_urgent")
            case "offer_urgent":
                if reading.intent not in ("yes", "no"):
                    return None
                self.details["urgent"] = reading.intent == "yes"
                return self._ask("callback")
            case "callback":
                number = numbers.phone(text)
                if not number and not NO_NUMBER.search(_plain(text)):
                    return None
                self.details["callback"] = number
                return self._ask("confirm")
            case "confirm" if reading.intent == "yes":
                self.saved = self.saved or db.save_message("call", self._summary())
                return Reply([], alert=self.saved)
            case "confirm" if reading.intent == "no":
                self.details, self.expects = {}, "name"
                return Reply([(AGAIN, {}), *self.question()])
        return None

    def _ask(self, what):
        self.expects = what
        return Reply(self.question())

    def _summary(self):
        return {key: value for key, value in self.details.items() if value is not None}

    def alerted(self, message_id, delivered):
        if self._fraud:
            return Reply([(FRAUD, {})], "refusing", done=True)
        return Reply([(SENT if delivered else SAVED, {})], "warm", done=True)

    def call_human(self):
        if not self.saved:
            self.saved = db.save_message("call", self._summary() | {"wants_human": True})
        return Reply([], alert=self.saved)
