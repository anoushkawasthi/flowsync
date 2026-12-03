"""Reading an answer while it comes in, however it's cut into pieces."""

import pytest

from buildberry.answer.reply import Reply, ToLookUp

KNOWN = {"decision-a": 1, "decision-b": 2}


def read(text: str, size: int) -> tuple[Reply, list[str]]:
    reply = Reply(KNOWN)
    pieces = [piece for at in range(0, len(text), size) for piece in reply.pieces(text[at : at + size])]
    return reply, pieces + reply.rest()


@pytest.mark.parametrize("size", [1, 3, 7, 1000])
def test_the_pieces_are_the_answer(size: int) -> None:
    reply, pieces = read("records: decision-a, decision-b\n\nNext.js rakha, kyunki `user_id` hai. Bas.", size)
    assert pieces == ["Next.js rakha,", " kyunki user_id hai.", " Bas."]
    assert reply.text == "".join(pieces)
    assert reply.records == ("decision-a", "decision-b")


@pytest.mark.parametrize("size", [1, 1000])
def test_two_sentences_at_most(size: int) -> None:
    reply, _ = read("records: none\nEk. Do, pakka! Teen. Chaar.", size)
    assert reply.text == "Ek. Do, pakka!"


def test_hindi_script_becomes_english_letters() -> None:
    reply, _ = read("records: none\n**हाँ**, वो करना ज़रूरी है।", 1000)
    assert reply.text.isascii()
    assert "zaroori" in reply.text


@pytest.mark.parametrize("size", [1, 1000])
@pytest.mark.parametrize(
    ("text", "kind"), [("order", "order"), ("not for me\n", "not_for_me"), ("order\nHaan.", "order")]
)
def test_what_isnt_a_question(text: str, kind: str, size: int) -> None:
    reply, pieces = read(text, size)
    assert (reply.kind, pieces) == (kind, [])


@pytest.mark.parametrize(
    "text", ["", "Haan, Postgres.", "records: card-a\nHaan.", "records: none\n ", "Records\nHaan."]
)
def test_a_reply_that_cant_be_used(text: str) -> None:
    with pytest.raises(ValueError, match="first line"):
        read(text, 1000)


def test_a_record_that_exists_is_enough() -> None:
    reply, _ = read("records: decision-a, decision-x\nHaan.", 1000)
    assert (reply.text, reply.records, reply.named) == ("Haan.", ("decision-a",), ("decision-a", "decision-x"))


@pytest.mark.parametrize("size", [1, 1000])
def test_a_summary_may_have_four_sentences(size: int) -> None:
    reply, _ = read("summary: decision-a\nEk. Do. Teen. Chaar. Paanch.", size)
    assert (reply.kind, reply.text, reply.records) == ("answer", "Ek. Do. Teen. Chaar.", ("decision-a",))


@pytest.mark.parametrize("size", [1, 1000])
@pytest.mark.parametrize(
    ("first", "need"),
    [
        (
            "look up in English: What is the latest version of Vite?",
            ToLookUp("look up", "What is the latest version of Vite?", "English"),
        ),
        ("progress in Hindi-English: 7 days", ToLookUp("progress", "7 days", "Hindi-English")),
        ("jobs in English: me", ToLookUp("jobs", "me", "English")),
    ],
)
def test_something_to_look_up_is_not_spoken(first: str, need: ToLookUp, size: int) -> None:
    reply, pieces = read(f"{first}\nIt's 4.", size)
    assert (reply.kind, pieces) == ("look_up", [])
    assert reply.look_up == need
