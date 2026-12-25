from __future__ import annotations

from typing import Callable

import pytest

from textual import events, messages
from textual._local_echo import (
    LOCAL_ECHO_OFF,
    LocalEchoHint,
    format_local_echo_update,
)
from textual._xterm_parser import XTermParser
from textual.app import App, ComposeResult
from textual.geometry import Offset
from textual.widget import Widget
from textual.widgets import Button, Input, MaskedInput, TextArea


@pytest.mark.parametrize("end", ["\x07", "\x1b\\"])
def test_reply(end: str) -> None:
    tokens = list(XTermParser().feed(f"a\x1b]7600;v=1{end}b"))
    assert [type(token) for token in tokens] == [
        events.Key,
        messages.TerminalSupportsLocalEchoHints,
        events.Key,
    ]


def test_reply_to_another_version_is_ignored() -> None:
    assert list(XTermParser().feed("\x1b]7600;v=2\x1b\\")) == []


def test_format() -> None:
    hint = LocalEchoHint(Offset(3, 0), before=2, after=1, room=9)
    assert (
        format_local_echo_update(hint, None) == "\x1b]7600;b=2:a=1:w=9:o=ibm:c=r\x1b\\"
    )
    assert format_local_echo_update(None, None) == LOCAL_ECHO_OFF
    assert format_local_echo_update(hint._replace(room=0), None) == LOCAL_ECHO_OFF
    assert (
        format_local_echo_update(hint._replace(exclude="é" * 600), None)
        == LOCAL_ECHO_OFF
    )
    assert ":x=KA==\x1b" in format_local_echo_update(hint._replace(exclude="("), None)


class FieldApp(App[None]):
    BINDINGS = [("question_mark", "help", "Help")]

    def __init__(self, make_widget: Callable[[], Widget]) -> None:
        self.make_widget = make_widget
        super().__init__()

    def compose(self) -> ComposeResult:
        yield self.make_widget()


@pytest.mark.parametrize("widget_type", [Input, TextArea])
async def test_field(widget_type: type[Input | TextArea]) -> None:
    app = FieldApp(widget_type)
    async with app.run_test() as pilot:
        await pilot.press(*"hello", "left", "left")
        hint = app._get_local_echo_hint()
        assert hint is not None
        assert (hint.before, hint.after) == (3, 2)
        assert hint.caret == app.cursor_position
        assert hint.ops == "ibdme"

        await pilot.press("shift+left")
        assert app._get_local_echo_hint() is None, "typing replaces a selection"


@pytest.mark.parametrize(
    "widget",
    [
        lambda: Input("secret", password=True),
        lambda: Input("12", type="integer"),
        lambda: Input("ab", restrict="[a-z]*"),
        lambda: MaskedInput("99-99", value="12"),
        lambda: TextArea("text", read_only=True),
        lambda: Button("OK"),
    ],
)
async def test_no_hint(widget: Callable[[], Widget]) -> None:
    app = FieldApp(widget)
    async with app.run_test():
        assert app.focused is not None
        assert app._get_local_echo_hint() is None


async def test_wide_characters() -> None:
    app = FieldApp(lambda: Input("日本", select_on_focus=False))
    async with app.run_test() as pilot:
        await pilot.press("end", "left")
        hint = app._get_local_echo_hint()
        assert hint is not None
        assert (hint.before, hint.after) == (2, 2)


async def test_scrolled() -> None:
    """Erasing in a scrolled input moves all of its text."""
    app = FieldApp(lambda: Input("a" * 40, select_on_focus=False))
    async with app.run_test(size=(20, 5)) as pilot:
        await pilot.press("end", "left")
        await pilot.pause()
        hint = app._get_local_echo_hint()
        assert hint is not None
        assert not set("bde") & set(hint.ops)


async def test_max_length() -> None:
    app = FieldApp(lambda: Input("abc", max_length=3, select_on_focus=False))
    async with app.run_test():
        hint = app._get_local_echo_hint()
        assert hint is not None
        assert "i" not in hint.ops


async def test_word_wrap() -> None:
    """Keys that move words between the rows of a line are left to the app."""
    app = FieldApp(lambda: TextArea("aaaa bbbb cccc dd", soft_wrap=True))
    async with app.run_test(size=(18, 10)) as pilot:
        text_area = app.query_one(TextArea)
        sections = text_area.wrapped_document.get_sections(0)
        assert len(sections) > 1
        row = len(sections[0])

        text_area.move_cursor((0, row + 1))
        await pilot.pause()
        hint = app._get_local_echo_hint()
        assert hint is not None
        assert " " in hint.exclude
        assert "b" not in hint.ops and "d" not in hint.ops

    app = FieldApp(lambda: TextArea("a" * 40, soft_wrap=True))
    async with app.run_test(size=(18, 10)) as pilot:
        text_area = app.query_one(TextArea)
        row = len(text_area.wrapped_document.get_sections(0)[0])
        text_area.move_cursor((0, row))
        await pilot.pause()
        assert app._get_local_echo_hint() is None
