"""Key hints and one status line per visible review in Watch."""

from rich.text import Text

PEACH = "bold #FFB090"
IVORY = "#FFF1D2"


def _hint(key, action):
    return Text(f"[{key}]", PEACH).append(" " + action, IVORY)


def keys(width, *, inspecting, history, filtered, reviews):
    navigation = [
        _hint("↑↓", "scroll" if inspecting else "move"),
        _hint("Enter", "back" if inspecting else "details"),
        _hint("h", "live" if history else "history"),
    ]
    actions = []
    if filtered:
        actions.append(_hint("a", "clear filter"))
    if reviews:
        actions.append(_hint("g", "check PR"))
    actions.append(_hint("q", "quit"))

    left = Text("  ").join(navigation)
    right = Text("  ").join(actions)
    gap = "  " if left.cell_len + right.cell_len + 2 <= width else "\n"
    return left.append(gap).append(right)


def status(width, number, outcome, checking, age, remaining):
    line = Text().append(f"▏ PR #{number}", PEACH)
    if checking:
        line.append("  Checking…", IVORY)
    if outcome:
        line.append("  " + outcome, IVORY)
    if age is not None:
        timing = f"Checked {age}s ago"
        if not checking:
            countdown = f"   Next check in {remaining // 60}:{remaining % 60:02}"
            if line.cell_len + 2 + len(timing + countdown) <= width:
                timing += countdown
        if line.cell_len + 2 + len(timing) > width:
            timing = f"{age}s ago"
        line.append(" " * max(2, width - line.cell_len - len(timing)) + timing, IVORY)
    line.truncate(max(1, width), overflow="ellipsis")
    return line
