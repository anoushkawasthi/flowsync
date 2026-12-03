"""Hindi script becomes the English letters that people type."""

import re

import pytest

from buildberry.hearing.dialogue import dialogue
from buildberry.hearing.letters import SPELLING, EnglishLetters

# What Soniox returned for the test dialogue in computer voices, and for other talk of the same kind.
HEARD = [
    (
        "चल स्टार्ट करते हैं। आज लॉगिन और डेटाबेस फाइनल करना है।",
        "Chal start karte hain. Aaj login aur database final karna hai.",
    ),
    (
        "क्योंकि टोकन एक्सपायर होने तक वैलिड रहता है, maybe sessions use करें।",
        "Kyunki token expire hone tak valid rehta hai, maybe sessions use karein.",
    ),
    ("सेशन्स Postgres में, Redis नहीं।", "Sessions Postgres mein, Redis nahi."),
    ("हाँ, वो करना ज़रूरी है।", "Haan, woh karna zaroori hai."),
    (
        "Vite का बिल्ड वेरी फास्ट है, but अभी शिफ्ट करना रिस्की है।",
        "Vite ka build very fast hai, but abhi shift karna risky hai.",
    ),
    ("एंडपॉइंट्स की डॉक्यूमेंटेशन कौन लिखेगा?", "Endpoints ki documentation kaun likhega?"),
    ("रोहन लिख देगा, फ्राइडे तक।", "Rohan likh dega, Friday tak."),
    ("रोहन, ये नोट कर लो: CI पाइपलाइन मीरा देखेगी।", "Rohan, yeh note kar lo: CI pipeline Meera dekhegi."),
    ("एपीआई का सेटअप और बैकअप", "API ka setup aur backup"),
    ("कस्टमर का फीडबैक आया है कि चेकआउट पेज स्लो है", "Customer ka feedback aaya hai ki checkout page slow hai"),
    ("१०० रिक्वेस्ट", "100 request"),
    ("हमने इस बारे में बात करी थी, मैं क्या बोलूँ?", "Humne is baare mein baat kari thi, main kya bolun?"),
    ("क्रैश रुके तो बटन लगाऊं या पेज डालिए?", "Crash ruke toh button lagaun ya page daaliye?"),
]


@pytest.fixture(scope="module")
def letters() -> EnglishLetters:
    known = dialogue("corrected")
    return EnglishLetters([*known.people, *known.words, "Redis", "Postgres", "JWT"])


@pytest.mark.parametrize(("heard", "shown"), HEARD)
def test_it_reads_the_way_people_type(letters: EnglishLetters, heard: str, shown: str) -> None:
    shown = shown if shown[-1] in ".?" else shown[0].upper() + shown[1:]
    assert letters(heard) == shown


@pytest.mark.parametrize(
    ("heard", "special"),
    [
        ("पोस्टग्रेस", "Postgres"),
        ("रेडिस", "Redis"),
        ("जेडब्ल्यूटी", "JWT"),
        ("रौहन", "Rohan"),
        ("Rauhan", "Rohan"),
        ("मीरा", "Meera"),
        ("postgres", "Postgres"),
        ("docker compose", "Docker Compose"),
        ("गिटहब actions", "GitHub Actions"),
    ],
)
def test_special_words_get_their_own_spelling(letters: EnglishLetters, heard: str, special: str) -> None:
    assert letters(heard).removesuffix(".") == special


def test_everyday_words_are_not_taken_for_special_ones(letters: EnglishLetters) -> None:
    assert letters("मेरा तेरा नया रेडी") == "Mera tera naya ready"
    assert letters("the rest of it, never mind") == "the rest of it, never mind"


def test_english_letters_stay_as_they_are() -> None:
    text = "Okay, sessions Postgres mein. Next.js ka v2.1, user_id pe index!"
    assert EnglishLetters()(text) == text


def test_no_hindi_script_is_left() -> None:
    every_sign = "".join(chr(sign) for sign in range(0x0900, 0x0980))
    assert not re.search(r"[ऀ-ॿ]", EnglishLetters()(f"{every_sign} क्ष ज्ञ ऋषि दुःख कॢ ॐ ५।"))


def test_every_word_list_can_be_read(letters: EnglishLetters) -> None:
    by_hand = (SPELLING / "by_hand.txt").read_text().splitlines()
    words = [line.split()[0] for line in by_hand if line and not line.startswith("#")]
    assert len(words) == len(set(words))
    assert re.fullmatch(r"[A-Za-z ]+", letters(" ".join(words)))


def test_per_is_told_from_on(letters: EnglishLetters) -> None:
    assert letters("100 requests पर मिनट, page पर") == "100 requests per minute, page par"
