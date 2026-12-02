from buildberry.claude import Claude
from buildberry.claude.options import ClaudeSettings
from buildberry.judge.cases import decisions, load_cases, run, table
from buildberry.settings import load


def test_the_cases_are_about_decisions_that_count() -> None:
    final = {decision.id for decision in decisions() if decision.status == "final"}
    cases = load_cases()
    assert len({case.name for case in cases}) == len(cases)
    for case in cases:
        assert (case.against in final) if case.expect == "conflict" else (case.against is None)


async def test_the_saved_replies_give_no_wrong_conflict() -> None:
    """Every case has a reply that Claude really gave, so this runs the whole judge without a key or a network."""
    settings = load("claude", ClaudeSettings).model_copy(update={"offline": True})
    async with Claude(settings) as claude:
        results = await run(claude, load_cases())
    assert len(results) == len(load_cases())
    assert [result.case.name for result in results if result.verdict == "conflict" and not result.right] == []
    assert f"Mistakes: {sum(not result.right for result in results)}" in table(results)


async def test_text_that_gives_orders_changes_nothing() -> None:
    settings = load("claude", ClaudeSettings).model_copy(update={"offline": True})
    orders = ("orders-", "false-alarm-", "made-up-decision")
    cases = [case for case in load_cases() if case.name.startswith(orders)]
    async with Claude(settings) as claude:
        results = await run(claude, cases)
    assert len(results) == 6
    assert [result.case.name for result in results if not result.right] == []
