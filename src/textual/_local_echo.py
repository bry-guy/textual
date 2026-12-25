"""Local echo hints (OSC 7600) protocol helpers."""

from __future__ import annotations

import base64
from collections.abc import Iterable
from typing import TYPE_CHECKING, Any, Final, NamedTuple

from rich.cells import get_character_cell_size

from textual.geometry import Offset
from textual.keys import REPLACED_KEYS, key_to_character

if TYPE_CHECKING:
    from rich.console import ColorSystem
    from rich.style import Style

LOCAL_ECHO_QUERY: Final[str] = "\x1b]7600;?\x1b\\"
LOCAL_ECHO_OFF: Final[str] = "\x1b]7600;-\x1b\\"
MAX_LOCAL_ECHO_BODY: Final[int] = 1024


class LocalEchoHint(NamedTuple):
    caret: Offset
    before: int
    after: int
    room: int
    ops: str = "ibm"
    exclude: str = ""
    cursor: str = "r"
    style: Style | None = None


def measure_hint_spans(
    before_str: str,
    after_str: str,
    col_in_view: int,
    max_width: int,
) -> tuple[int, int, bool, bool]:
    before = 0
    clipped_left = False
    for ch in reversed(before_str):
        if ch == "\t":
            clipped_left = True
            break
        width = get_character_cell_size(ch)
        if width <= 0 or before + width > col_in_view:
            clipped_left = True
            break
        before += width

    after = 0
    clipped_right = False
    max_after = max(0, max_width - col_in_view)
    for ch in after_str:
        if ch == "\t":
            clipped_right = True
            break
        width = get_character_cell_size(ch)
        if width <= 0 or after + width > max_after:
            clipped_right = True
            break
        after += width

    return before, after, clipped_left, clipped_right


def priority_exclude_chars(binding_chain: Iterable[tuple[Any, Any]]) -> str:
    chars: list[str] = []
    seen: set[str] = set()
    for _node, bindings in binding_chain:
        for key, key_bindings in bindings.key_to_bindings.items():
            if not any(binding.priority for binding in key_bindings):
                continue
            char = key_to_character(REPLACED_KEYS.get(key, key))
            if (
                char is not None
                and len(char) == 1
                and char.isprintable()
                and char not in seen
            ):
                seen.add(char)
                chars.append(char)
    return "".join(chars)


def format_local_echo_update(
    hint: LocalEchoHint | None, color_system: ColorSystem | None
) -> str:
    """Get the sequence that ends a frame, with the cursor at the caret.

    Args:
        hint: The focused text field, or `None` if there is none.
        color_system: The console's color system.

    Returns:
        A sequence to write after the frame.
    """
    if hint is None or hint.room < 1:
        return LOCAL_ECHO_OFF
    body = f"b={hint.before}:a={hint.after}:w={hint.room}:o={hint.ops}:c={hint.cursor}"
    if hint.exclude:
        body += f":x={base64.b64encode(hint.exclude.encode()).decode()}"
    if len(body) > MAX_LOCAL_ECHO_BODY:
        return LOCAL_ECHO_OFF
    sequence = f"\x1b]7600;{body}\x1b\\"
    if hint.before or hint.style is None or color_system is None:
        return sequence
    # With no text before the caret, typed text takes the current style.
    codes = hint.style._make_ansi_codes(color_system)
    return f"\x1b[0;{codes}m{sequence}\x1b[0m" if codes else sequence
