from buildberry.claude import Claude
from buildberry.claude.options import ClaudeSettings
from buildberry.conflicts.cases import load_pairs, run, table
from buildberry.judge.cases import decisions
from buildberry.settings import load


def test_each_pair_names_an_older_final_decision() -> None:
    final = {decision.id for decision in decisions() if decision.status == "final"}
    pairs = load_pairs()
    assert len({pair.new for pair in pairs}) == len(pairs) >= 12
    assert {pair.older for pair in pairs} <= final


async def test_the_saved_replies_ask_about_every_clash_and_nothing_else() -> None:
    """Every pair has a reply that Claude really gave, so this compares them without a key or a network."""
    settings = load("claude", ClaudeSettings).model_copy(update={"offline": True})
    async with Claude(settings) as claude:
        results = await run(claude, load_pairs())
    assert [(result.pair.new, result.records) for result in results if not result.right] == []
    assert len(results) == 2 * len(load_pairs())
    assert f"{len(results)} right, 0 wrong" in table(results)
