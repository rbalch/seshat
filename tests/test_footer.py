from rich.console import Console
from rich.style import Style

from seshat.footer import keys, status
from seshat.timeline import timeline


def test_hints_wrap_between_actions_and_match_the_view():
    hints = keys(58, inspecting=True, history=True, filtered=True, reviews=True)
    assert hints.plain.splitlines() == [
        "[↑↓] scroll  [Enter] back  [h] live",
        "[a] clear filter  [g] check PR  [q] quit",
    ]
    live = keys(110, inspecting=False, history=False, filtered=False, reviews=False)
    assert live.plain == "[↑↓] move  [Enter] details  [h] history  [q] quit"


def test_pr_label_and_hints_use_peach_and_ivory():
    console = Console()
    hints = keys(110, inspecting=False, history=False, filtered=False, reviews=True)
    line = status(110, "43", "Open", False, 15, 105)
    for text, label in ((hints, "[g]"), (line, "PR #43")):
        start = text.plain.index(label)
        assert text.get_style_at_offset(console, start) == Style.parse("bold #FFB090")
        assert text.get_style_at_offset(console, start + len(label) + 1).color == Style.parse("#FFF1D2").color
    assert "Checked 15s ago   Next check in 1:45" in line.plain


def test_narrow_strip_keeps_previous_result_during_retry():
    first = status(58, "42", None, True, None, 120)
    assert first.plain == "▏ PR #42  Checking…"
    retry = status(58, "12345", "Closed unmerged", True, 120, 0)
    assert "PR #12345  Checking…  Closed unmerged" in retry.plain
    assert retry.plain.endswith("120s ago")
    assert retry.cell_len <= 58
    assert "Next check" not in retry.plain


def test_review_card_names_the_pr():
    feature = {
        "name": "orders",
        "pr": "https://github.com/example/store/pull/43",
        "awaiting_review": True,
        "tasks": [],
    }
    data = {"features": [feature], "history": [], "completed": [], "events": [], "filter": {"feature": None}}
    _, items = timeline(data, False)
    assert items[0].status == "Needs you  PR #43"
