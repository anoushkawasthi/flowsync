import json
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from buildberry.brand import brand
from buildberry.claude.pretend import Reply, Server
from buildberry.contracts.decision import DecisionRecord
from buildberry.contracts.steps import AddCard
from buildberry.hub.engine import HubSettings
from buildberry.hub.server import make_app
from buildberry.places import data_folder
from tests.lookups.conftest import save_meeting

from .conftest import BEGAN, LOGIN

ORIGIN = "http://127.0.0.1:8790"
ASK = "/api/project/ask"
QUESTION = {"page": "page-one", "question": "What has Kabir got left?"}


@pytest.fixture
def client(tmp_path: Path, records: dict[str, DecisionRecord]) -> Iterator[TestClient]:
    save_meeting(
        "meeting-login",
        BEGAN,
        AddCard(card="card-test", kind="job", text="Test sign-in on a phone", owner="Kabir", due=date(2026, 12, 4)),
    )
    settings = HubSettings(port=8790, pages="", last_words_seconds=1, busy_load=1000, busy_memory_mb=0)
    app = make_app(settings, site=tmp_path / "site", data=data_folder("hub"))
    with TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}) as client:
        yield client


def test_asking_reads_the_hubs_saved_data_without_changing_it(
    client: TestClient, server: Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BUILDBERRY_DATA", str(tmp_path / "not-the-hubs-folder"))
    paths = ("/api/project/jobs", "/api/decisions", "/api/meetings/meeting-login")
    before = [client.get(path).json() for path in paths]
    answer = "Kabir needs to test college sign-in on a phone by 4 December."
    server.replies = [
        Reply((), stop="tool_use", wants=(("saved_jobs", {"who": "Kabir"}), ("saved_decisions", {}))),
        Reply((json.dumps({"text": answer, "decision_ids": [LOGIN, "decision-unknown"]}),)),
    ]
    response = client.post(ASK, json=QUESTION)
    assert response.status_code == 200
    assert response.json() == {"text": answer, "decision_ids": [LOGIN]}
    job, decision = server.asked[-1]["messages"][-1]["content"]
    assert 'Kabir, due 2026-12-04, open: "Test sign-in on a phone"' in job["content"]
    assert json.loads(decision["content"])[0]["id"] == LOGIN
    after = [client.get(path).json() for path in paths]
    assert after[:2] == before[:2]
    assert after[2]["board"] == before[2]["board"]
    assert after[2]["answers"] == before[2]["answers"] == []
    assert len(client.get("/api/meetings").json()) == 1


def test_other_websites_and_invalid_questions_are_refused(client: TestClient, server: Server) -> None:
    assert client.post(ASK, headers={"Origin": "https://elsewhere.example"}, json=QUESTION).status_code == 403
    assert client.post(ASK, json={**QUESTION, "question": "x" * 501}).status_code == 422
    turn = {"question": "Why?", "answer": "There's no saved reason."}
    assert client.post(ASK, json={**QUESTION, "history": [turn] * 4}).status_code == 422
    assert not server.asked
    server.replies = [Reply(('{"text":"One saved job.","decision_ids":[]}',))]
    assert client.post(ASK, json={**QUESTION, "question": "x" * 500, "history": [turn] * 3}).status_code == 200


def test_unavailable_and_rate_limit_have_plain_messages(client: TestClient, server: Server) -> None:
    server.replies = [503, Reply(('{"text":"One saved job.","decision_ids":[]}',))]
    result = client.post(ASK, json=QUESTION)
    assert result.status_code == 503
    assert result.json() == {"detail": f"{brand().agent.name} can't answer right now. Try again."}
    for i in range(9):
        assert client.post(ASK, json={**QUESTION, "page": f"page-{i}"}).status_code == 200
    result = client.post(ASK, json=QUESTION)
    assert result.status_code == 429
    assert result.json() == {"detail": "Too many questions right now. Try again in a minute."}
