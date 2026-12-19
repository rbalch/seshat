from argparse import Namespace
from copy import deepcopy

import pytest

from seshat import workflow


def brief(key, *dependencies):
    return {
        "id": key,
        "title": "Container",
        "goal": "Build in a container",
        "scope": "Dev only",
        "checks": ["cargo test"],
        "references": ["spec.md"],
        "depends_on": list(dependencies),
    }


def act(store, action, key="A", **kwargs):
    result = workflow.execute(store, Namespace(group="task", action=action, id=key, **kwargs))
    workflow.validate_store(store)
    return result


@pytest.fixture
def store(monkeypatch):
    monkeypatch.setattr(workflow, "require_branch", lambda _: None)
    features = {}
    workflow.execute(features, Namespace(group="feature", action="create", name="f", branch="epic/f"))
    act(features, "create", feature="f", brief=brief("A"))
    return features


@pytest.mark.parametrize(
    "patch",
    [
        {"stage": "done"},
        {"title": " "},
        {"references": []},
        {"scope": 2},
        {"checks": [""]},
        {"depends_on": ["A", "A"]},
        {"depends_on": ["B"]},
        {"depends_on": [["A"]]},
    ],
)
def test_rejects_bad_brief_without_mutation(store, patch):
    before = deepcopy(store)
    with pytest.raises(ValueError):
        act(store, "create", feature="f", brief=brief("B") | patch)
    assert store == before


def test_all_blockers_visible_and_terminal_tasks_frozen(store):
    act(store, "create", feature="f", brief=brief("B"))
    act(store, "create", feature="f", brief=brief("C", "B", "A"))
    act(store, "cancel", reason="retired")
    act(store, "claim", "B", owner="dev")
    assert act(store, "show", "C")["dependency_stages"] == {"B": "building", "A": "canceled"}
    with pytest.raises(ValueError):
        act(store, "cancel", reason="again")
    with pytest.raises(ValueError):
        act(store, "dependencies", "B", remove="A", replace=None)
    act(store, "dependencies", "C", remove="B", replace=None)
    assert act(store, "show", "C")["stage"] == "blocked"


def test_review_notes_survive_reassignment(store, monkeypatch):
    act(store, "claim", owner="alice")
    act(store, "submit")
    act(store, "reject", reviewer="lee", reason="test missing")
    act(store, "submit")
    act(store, "approve", reviewer="lee")
    act(store, "reassign", owner="bob", reason="offline")
    result = act(store, "show")
    assert result["stage"] == "building"
    assert result["owner"] == "bob"
    for token in ["lee", "test missing", "offline", "alice"]:
        assert token in " ".join(result["notes"])
    with pytest.raises(ValueError):
        act(store, "approve", reviewer="lee")

    def wrong_commit(branch, commit):
        raise ValueError("wrong branch")

    monkeypatch.setattr(workflow, "integrated_commit", wrong_commit)
    act(store, "submit")
    act(store, "approve", reviewer="lee")
    before = deepcopy(store)
    with pytest.raises(ValueError, match="wrong branch"):
        act(store, "integrate", commit="a" * 40)
    assert store == before


@pytest.mark.parametrize(
    "patch",
    [
        {"name": "mismatch"},
        {"closed": True},
        {"tasks": []},
        {"tasks": {"A": {}}},
    ],
)
def test_invalid_feature(store, patch):
    store["f"].update(patch)
    with pytest.raises(ValueError):
        workflow.validate_store(store)


@pytest.mark.parametrize(
    "patch",
    [
        {"stage": "done"},
        {"owner": "orphan"},
        {"stage": ["invalid"]},
        {"depends_on": ["missing"]},
        {"depends_on": ["A"]},
        {"notes": [False]},
    ],
)
def test_invalid_record(store, patch):
    store["f"]["tasks"]["A"].update(patch)
    with pytest.raises(ValueError):
        workflow.validate_store(store)
