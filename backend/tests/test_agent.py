import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langgraph.checkpoint.memory import InMemorySaver

from app import agent
from app.retrieval import Chunk
from app.shops import KETTLE, thread_id


class FakeModel(GenericFakeChatModel):
    """Replies from a list, and keeps the messages of every call."""

    calls: list = []

    def _generate(self, messages, *args, **kwargs):
        self.calls.append(messages)
        return super()._generate(messages, *args, **kwargs)


def fake_search(shop_id: str, question: str) -> list[Chunk]:
    return [
        Chunk(f"First fact for {question}", "returns.docx", "Returns"),
        Chunk(f"Second fact for {question}", "shipping.pdf", "Prices"),
    ]


@pytest.fixture
def model(monkeypatch):
    monkeypatch.setattr(agent, "search", fake_search)
    return FakeModel(messages=iter(["One [1].", "Two.", "Three."]))


@pytest.fixture
def ask(model):
    graph = agent.build_graph([("Fake", model)], InMemorySaver())

    def ask(session: str, message: str) -> dict:
        return graph.invoke(
            {"messages": [("user", message)]},
            {"configurable": {"thread_id": thread_id(KETTLE, session)}},
        )

    return ask


def test_the_numbered_documents_reach_the_model(model, ask):
    state = ask("a", "returns?")

    system, question = model.calls[0]
    assert system.type == "system"
    assert "[1] returns.docx > Returns\nFirst fact for returns?" in system.text
    assert "[2] shipping.pdf > Prices\nSecond fact for returns?" in system.text
    assert question.text == "returns?"
    # The documents are not saved in the history.
    assert [m.type for m in state["messages"]] == ["human", "ai"]


def test_each_turn_replaces_the_sources(model, ask):
    ask("a", "returns?")
    state = ask("a", "shipping?")

    assert state["sources"] == [
        {
            "text": "First fact for shipping?",
            "file_name": "returns.docx",
            "heading": "Returns",
        },
        {
            "text": "Second fact for shipping?",
            "file_name": "shipping.pdf",
            "heading": "Prices",
        },
    ]
    assert "returns?" not in model.calls[1][0].text


def test_a_session_remembers_only_its_own_turns(model, ask):
    ask("a", "my name is Sam")
    ask("a", "what is my name?")
    ask("b", "what is my name?")

    history = [m.text for m in model.calls[1][1:]]
    assert history == ["my name is Sam", "One [1].", "what is my name?"]
    assert [m.text for m in model.calls[2][1:]] == ["what is my name?"]
