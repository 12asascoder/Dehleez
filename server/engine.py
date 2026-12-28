"""What every gate has in common: remembering, going back, and the questions anyone may ask."""
import copy
from dataclasses import dataclass, field

from . import hub
from .llm import Reading
from .understand import understand

Line = dict[str, str]  # one line in each language


@dataclass
class Reply:
    lines: list[tuple[Line, dict]]
    mood: str = "neutral"
    done: bool = False  # say this, then end the conversation
    alert: int | None = None  # a stored message to show on the resident's phone first

    def text(self, lang: str) -> str:
        return " ".join(line[lang].format(**{k: v[lang] if isinstance(v, dict) else v
                                             for k, v in details.items()})
                        for line, details in self.lines)


WHO = {"en": "I am Dehleez, an AI doorkeeper. I pass messages on, and a person decides.",
       "hi": "मैं दहलीज़ हूँ, एक एआई दरबान। मैं संदेश पहुँचाता हूँ, फ़ैसला इंसान करता है।"}
HELP = {"en": "Just answer in your own words. You can also say repeat, go back, or cancel.",
        "hi": "बस अपने शब्दों में जवाब दीजिए। आप दोबारा कहिए, पीछे जाइए, या रद्द कीजिए भी कह सकते हैं।"}
HOME = {"en": "I cannot say who is in. I can take a message.",
        "hi": "मैं यह नहीं बता सकता कि घर पर कौन है। मैं संदेश ले सकता हूँ।"}
SECRET = {"en": "I never share codes or passwords, and I cannot make payments.",
          "hi": "मैं कोई कोड या पासवर्ड नहीं बताता, और भुगतान नहीं कर सकता।"}
OFF_TOPIC = {"en": "I can only help with your visit.", "hi": "मैं केवल आपके आने के बारे में मदद कर सकता हूँ।"}
SORRY = {"en": "I am sorry, I did not understand.", "hi": "माफ़ कीजिए, मैं समझ नहीं पाया।"}
OFFER_HUMAN = {"en": "I still do not understand. Shall I ask for a person?",
               "hi": "मैं अब भी समझ नहीं पाया। क्या मैं किसी इंसान को बुलाऊँ?"}
GOING_BACK = {"en": "Of course, let us go back.", "hi": "ज़रूर, पीछे चलते हैं।"}
CANCELLED = {"en": "Alright, I have cancelled this. Goodbye.", "hi": "ठीक है, मैंने इसे रद्द कर दिया। नमस्ते।"}
STILL_THERE = {"en": "Are you still there? I am listening.", "hi": "क्या आप अभी वहाँ हैं? मैं सुन रहा हूँ।"}
GOODBYE = {"en": "Thank you. Goodbye.", "hi": "धन्यवाद। नमस्ते।"}
PLEASE_WAIT = {"en": "Please wait for the resident's answer.", "hi": "कृपया निवासी के जवाब का इंतज़ार कीजिए।"}
COMMON = [PLEASE_WAIT, WHO, HELP, HOME, SECRET, OFF_TOPIC, SORRY, OFFER_HUMAN, GOING_BACK, CANCELLED, STILL_THERE, GOODBYE]

ASIDES = {"who": (WHO, "neutral"), "help": (HELP, "neutral"), "home": (HOME, "refusing"),
          "secret": (SECRET, "refusing"), "off_topic": (OFF_TOPIC, "neutral")}


# Words the transcriber should expect as an answer to each question
YES_NO = {"en": "yes, no, right, wrong", "hi": "हाँ, जी हाँ, नहीं, सही, गलत"}
HINTS = {
    "purpose": {"en": "delivery, parcel, guest, plumber, service",
                "hi": "डिलीवरी, पार्सल, मेहमान, मिलने, प्लंबर, सर्विस"},
    "company": {"en": "Amazon, Flipkart, Blue Dart, Swiggy, Zomato, Delhivery",
                "hi": "अमेज़न, फ्लिपकार्ट, ब्लू डार्ट, स्विगी, ज़ोमैटो"},
}


@dataclass
class Gate:
    """A gate fills in `details` one question at a time. Subclasses hold the questions and rules."""
    expects: str = ""  # what the last question asked for
    details: dict = field(default_factory=dict)
    past: list = field(default_factory=list)
    misses: int = 0
    waiting: str = ""  # the question to return to after offering a person
    last: Reply | None = None
    watching: int | None = None  # the stored message whose answer this conversation waits for
    patience: float = 0  # seconds to wait for it

    # ---------- for subclasses ----------

    def question(self) -> list[tuple[Line, dict]]:
        raise NotImplementedError

    def choices(self) -> list[tuple[Line, dict]]:
        """The question with its likely answers spelled out."""
        return self.question()

    def advance(self, reading: Reading, text: str) -> Reply | None:
        """Use an answer. None means that it did not answer the question."""
        raise NotImplementedError

    def call_human(self) -> Reply:
        raise NotImplementedError

    def alerted(self, message_id: int, delivered: bool) -> Reply:
        """What to say once a phone has shown the alert, or could not be reached."""
        raise NotImplementedError

    def resolved(self, item: dict | None) -> Reply | None:
        """The watched message changed, or time ran out (None)."""
        raise NotImplementedError

    def can_undo(self, step: str) -> bool:
        return True

    # ---------- shared ----------

    def hint(self, lang: str) -> str | None:
        words = YES_NO if self.expects.startswith(("confirm", "offer")) else HINTS.get(self.expects)
        return words and words[lang]

    async def hear(self, text: str) -> Reply:
        # Nothing changes until the reading is complete, so an interruption is harmless.
        return await self.settle(self.apply(await understand(text, self.expects), text))

    async def settle(self, reply: Reply) -> Reply:
        """Send the alert, if there is one, and only then say whether it arrived."""
        if reply.alert is None:
            return reply
        self.last = self.alerted(reply.alert, await hub.deliver(reply.alert))
        return self.last

    def apply(self, reading: Reading, text: str) -> Reply:
        self.last = self._apply(reading, text)
        return self.last

    def _apply(self, reading: Reading, text: str) -> Reply:
        intent = reading.intent
        if intent == "repeat" and self.last:
            return self.last
        if intent == "cancel":
            return Reply([(CANCELLED, {})], done=True)
        if intent == "human":
            return self.call_human()
        if intent in ASIDES:
            line, mood = ASIDES[intent]
            ask = [(PLEASE_WAIT, {})] if self.expects == "wait" else self.question()
            return Reply([(line, {}), *ask], mood)
        if self.expects == "wait" and intent in ("answer", "yes", "no", "back", "unclear"):
            return self.while_waiting(text)
        if self.expects == "offer_human":
            if intent == "yes":
                return self.call_human()
            self.expects, self.misses = self.waiting, 0
            if intent == "no":
                return Reply(self.question())
        if intent == "back":
            if self.past:
                self.expects, self.details = self.past.pop()
            self.misses = 0
            return Reply([(GOING_BACK, {}), *self.question()])
        if intent == "unclear":
            return self._missed()

        before = (self.expects, copy.copy(self.details))
        reply = self.advance(reading, text)
        if reply is None:
            return self._missed()
        self.misses = 0
        if self.expects != before[0] and self.can_undo(before[0]):
            self.past.append(before)
        return reply

    def while_waiting(self, text: str) -> Reply:
        return Reply([(PLEASE_WAIT, {})])

    def missed(self) -> Reply:
        """Nothing usable was heard. First ask again, then spell out answers, then offer a person."""
        self.last = self._missed()
        return self.last

    def _missed(self) -> Reply:
        if self.expects == "wait":
            return self.while_waiting("")
        self.misses += 1
        if self.misses == 1:
            return Reply([(SORRY, {}), *self.question()], "concerned")
        if self.misses == 2:
            return Reply([(SORRY, {}), *self.choices()], "concerned")
        if self.expects != "offer_human":
            self.waiting, self.expects = self.expects, "offer_human"
        return Reply([(OFFER_HUMAN, {})], "concerned")
