"""What people say to the agent while its hand is up: "Yes, <name>?", "<name>, bolo", "<name>, abhi nahi".

Only words that can't mean anything else count. "<name>, Redis kyun reject kiya tha?" is a question of its own.
"""

import re
from typing import Literal


def _set(words: str) -> frozenset[str]:
    return frozenset(words.split())


_CALL_ON = _set("""
    haan han ha ji yes yeah yep ok okay sure acha accha arre are toh to suno please zara bol bolo boliye bolna bata
    bataiye batana kaho kahiye kehna keh kuch kya kyun kyu hua hui baat hai hain ho tha thi rahi raha rahe chahti chahte
    chahiye tumhe tumhara tumne aapko aapka aap tum hand haath upar uthaya uthayi uthaaya raise raised why what whats
    what's is it up your you did do have something anything say tell us me go ahead speak sunao the a matter batao
""")
_NOT_NOW = _set("""
    abhi nahi nahin no not now baad mein me later rehne do de chhodo chodo haath hand neeche niche kar karo put your
    down lower please thanks thank you ok okay haan theek hai ruko bas zaroorat need
""")
_NO = _set("nahi nahin no not later baad rehne chhodo chodo neeche niche down lower")


def about_the_hand(words: str) -> Literal["call_on", "dismiss"] | None:
    """What these words to the agent, without its name, do to its raised hand. Its name alone calls on it."""
    said = re.findall(r"[^\W_]+(?:'[^\W_]+)?", words.lower().replace("’", "'"))
    if _NO.intersection(said) and _NOT_NOW.issuperset(said):
        return "dismiss"
    return "call_on" if _CALL_ON.issuperset(said) else None
