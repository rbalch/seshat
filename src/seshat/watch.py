"""Read-only Textual dashboard. Only the live command imports Textual."""

import sqlite3
import subprocess
from datetime import UTC, datetime

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, VerticalScroll
from textual.geometry import Region
from textual.widgets import Static

from .display import _age, _text, _time
from .orchestration import progress_view
from .timeline import attention, counts, events, summary, timeline

GOLD = "#E7A347"
LIGHT = "#FFDC86"
MUTED = "#C3B5AA"
IVORY = "#FFF1D2"


def _card(console, width, item, now, selected, position):
    """Draw one frame and its segment of the continuous UTC timeline."""
    width = max(8, width - 11)
    waiting = item.status == "Blocked"
    border = "#BC8740" if selected else "#655965" if item.status == "Done" else "#927858"
    edge = "┊" if waiting else "│"
    rule = ("┄" if waiting else "─") * (width - 2)
    lines = [Text(f"╭{rule}╮", border)]
    for n, value in enumerate(item.lines(now)):
        color = LIGHT if n == 0 else IVORY if n == 1 else MUTED
        for line in _text(value, color).wrap(console, width - 4):
            line.pad_right(width - 4 - line.cell_len)
            lines.append(Text(edge + " ", border).append(line).append(" " + edge, border))
    lines.append(Text(f"╰{rule}╯", border))
    time = item.at[11:16] if item.at else "  ?  " if item.task else "     "
    for n, line in enumerate(lines):
        if selected:
            line.stylize("on #362719")
        if n == 1:
            dot = "●" if position == 0 else "◉" if item.at else "○"
            prefix = Text(time, MUTED).append("  " + dot, LIGHT if position == 0 else GOLD)
            prefix.append(" ▶ " if selected else "   ", LIGHT)
        else:
            connected = position < 0 or (position == 0 and n == 0)
            prefix = Text("       ┃   " if connected else "           ", GOLD)
        yield prefix.append(line)


def details(item, data, now):
    if item:
        yield _text(item.title, LIGHT)
        if feature := item.feature:
            yield _text(feature["branch"] + "  " + (feature["pr"] or ""), MUTED)
            if task := item.task:
                yield _text(item.lines(now)[0])
                if task["stage_since"]:
                    yield _text("Stage since " + _time(task["stage_since"], now) + " UTC")
                if update := task["update"]:
                    yield _text(f"Updated {_age(update['at'], now)} ago  {update['message']}")
                for field in ("goal", "scope", "checks", "references", "notes", "commit"):
                    value = task[field]
                    if value:
                        yield _text(field.capitalize(), GOLD)
                        for line in value if isinstance(value, list) else [value]:
                            yield _text(line)
                for key, status in task["dependency_stages"].items():
                    yield _text(f"Needs {key}  {status.replace('_', ' ')}")
            yield _text("Feature checks", GOLD)
            for line in counts(feature, width=40):
                yield Text(line)
            if run := feature["verification"]:
                yield _text(f"{_time(run['at'], now)} UTC  {run['revision']}")
                if "error" in run:
                    yield _text(run["error"])
                else:
                    for key in run["unmet"]:
                        yield _text(f"{run['outcomes'][key]}  {key}")
        else:
            yield _text(item.status + "  " + item.reason)
    if data["attention"]:
        yield _text("Needs you", "#72DECB")
        for request in attention(data):
            yield _text(request)
    if data["events"]:
        yield _text("Recent activity · UTC", GOLD)
        yield from events(data, now)


class TimelineScroll(VerticalScroll):
    def on_resize(self):
        # Let docking finish before measuring frames and scrolling to the selected task.
        self.call_after_refresh(self.app.draw, True)


class Watch(App):
    ENABLE_COMMAND_PALETTE = False
    BINDINGS = (
        Binding("up", "move(-1)", priority=True),
        Binding("down", "move(1)", priority=True),
        ("enter", "details", "Details"),
        ("escape", "back", "Back"),
        ("h", "history", "History"),
        ("a", "clear", "Clear filter"),
        ("q", "quit", "Quit"),
    )
    CSS = """
    Screen { background: #181318; color: #FFF1D2; padding: 0 1; }
    #title, #keys { height: auto; color: #FFDC86; }
    #summary { height: auto; margin: 1 0; text-wrap: nowrap; }
    #warning { color: #FFAE87; max-height: 2; }
    #aside { dock: right; width: 33; height: auto; margin-left: 2; }
    #counts { border: round #927858; padding: 0 1; }
    #requests { border: round #358B83; background: #102A2B; padding: 0 1; margin-top: 1; max-height: 45vh; }
    .narrow #aside { dock: top; width: 100%; margin: 0; }
    .narrow #counts { border: none; padding: 0; }
    .narrow #requests { margin: 0; max-height: 6; }
    .narrow #summary { margin: 0; }
    #list { scrollbar-size-vertical: 1; scrollbar-gutter: stable; }
    #keys { margin-top: 1; }
    """

    def __init__(self, feature=None):
        super().__init__()
        self.feature = feature
        self.history = self.inspecting = False
        self.data = self.selected = None
        self.items = []

    def compose(self) -> ComposeResult:
        yield Static(id="title")
        yield Static(id="warning")
        yield Static(id="summary")
        with Container(id="body"):
            with Container(id="aside"):
                yield Static(id="counts")
                yield Static(id="requests")
            with TimelineScroll(id="list"):
                yield Static(id="content")
        yield Static(id="keys")

    def on_mount(self):
        self.screen.set_class(self.size.width < 92, "narrow")
        self.call_later(self.read)
        self.set_interval(1, self.read)

    def on_resize(self, event):
        self.screen.set_class(event.size.width < 92, "narrow")

    def read(self):
        try:
            data = progress_view(self.feature, with_history=True)
        except (ValueError, OSError, sqlite3.Error, subprocess.TimeoutExpired, RecursionError) as exc:
            self.query_one("#warning").display = True
            self.query_one("#warning", Static).update(_text(f"Cannot read progress · Retrying · {exc}"))
            self.data = None
            self.items = []
            self.query_one("#body").display = False
            self.query_one("#summary").display = False
            self.heading(None)
            return
        self.query_one("#warning").display = "error" in data
        self.query_one("#warning", Static).update(_text(data.get("error", "")))
        self.query_one("#body").display = True
        self.query_one("#summary").display = True
        reveal = data != self.data
        self.data = data
        self.draw(reveal)

    def heading(self, hidden):
        scope = (
            "All features"
            if self.feature is None
            else f"{self.feature}  ·  {hidden if hidden is not None else '?'} hidden"
        )
        self.query_one("#title", Static).update(_text(f"◆ SESHAT   /   {scope}    ·    UTC", LIGHT))
        keys = "↑↓ scroll  Enter back" if self.inspecting else "↑↓ move  Enter details"
        keys += "  h live" if self.history else "  h history"
        self.query_one("#keys", Static).update(_text(keys + "  a clear filter  q quit", LIGHT))

    def draw(self, reveal=False):
        if self.data is None:
            return
        data = self.data
        last, self.items = timeline(data, self.history)
        item = next((i for i in self.items if i.key == self.selected), None)
        if item is None:
            self.inspecting = False
        if item is None and self.items:
            active = [i for i in self.items if i.active]
            item = (
                max(active, key=lambda i: i.at or "")
                if active
                else next((i for i in self.items if i.status not in {"Done", "Canceled"}), self.items[0])
            )
            self.selected = item.key
        self.heading(data["filter"]["hidden"])
        lines = []
        for label, value in (last, *summary(data, self.items, item)):
            line = Text(f"{label:<16}", GOLD).append(_text(value))
            line.truncate(max(1, self.size.width - 2), overflow="ellipsis")
            lines.append(line)
        self.query_one("#summary", Static).update(Text("\n").join(lines))
        feature = item.feature if item else None
        stats = self.query_one("#counts", Static)
        stats.display = bool(feature)
        if feature:
            narrow = self.size.width < 92
            done, checks = counts(feature, self.size.width - 3 if narrow else 29)
            title = _text(feature["name"], LIGHT)
            title.append("   " if narrow else "\n").append(done)
            stats.update(title.append("\n" + checks))
        requests = self.query_one("#requests", Static)
        requests.display = bool(data["attention"])
        if requests.display:
            requests.update(
                Text("NEEDS YOU\n", "bold #72DECB").append(
                    Text("\n").join(_text(s, IVORY) for s in attention(data))
                )
            )
        now = datetime.now(UTC)
        if self.inspecting:
            content = Text("\n").join(details(item, data, now))
        else:
            content = self.cards(now, reveal)
        self.query_one("#content", Static).update(content)

    def cards(self, now, reveal):
        view = self.query_one("#list", VerticalScroll)
        width = view.scrollable_content_region.width
        if not width:
            return Text()
        latest = max((i.at for i in self.items if i.at), default=None)
        marker = next((n for n, i in enumerate(self.items) if latest and i.at == latest), -1)
        lines = []
        previous = None
        for n, item in enumerate(self.items):
            start = len(lines)
            if item.feature and previous != item.name:
                feature = item.feature
                label = item.name
                if feature["pr"]:
                    label += "  ·  PR #" + feature["pr"].rsplit("/", 1)[-1]
                heading = _text(label, LIGHT)
                heading.truncate(max(1, width), overflow="ellipsis")
                lines.append(heading)
            previous = item.name
            selected = item.key == self.selected
            lines.extend(_card(self.console, width, item, now, selected, n - marker))
            if selected and reveal:
                region = Region(0, start, 1, min(len(lines) - start, view.size.height))
                self.call_after_refresh(view.scroll_to_region, region, animate=False)
        if not lines:
            lines.append(Text("No matching work." if self.feature else "No open features."))
        return Text("\n").join(lines)

    def action_move(self, step):
        if self.inspecting:
            self.query_one("#list").scroll_relative(y=step, animate=False)
        elif self.items:
            index = next(n for n, item in enumerate(self.items) if item.key == self.selected)
            self.selected = self.items[max(0, min(len(self.items) - 1, index + step))].key
            self.draw(True)

    def action_details(self):
        if self.items:
            self.inspecting = not self.inspecting
            self.draw(True)
            if self.inspecting:
                self.query_one("#list").scroll_home(animate=False)

    def action_back(self):
        if self.inspecting:
            self.action_details()

    def action_history(self):
        self.inspecting = False
        self.history = not self.history
        self.draw(True)

    def action_clear(self):
        self.feature = None
        self.inspecting = False
        self.read()
