"""Text areas: the code editor (fast highlighting, completion, auto-indent) and Tab-completable input."""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from textual import events
from textual.widgets import TextArea

WORD = re.compile(r"\w+")
CHUNK = 100  # lines highlighted at a time
NEARBY = 1000  # completion looks at words this many lines around the cursor
OPENERS = (":", "{", "[", "(")


class LazyHighlights(defaultdict):
    """Line → highlights, computed per chunk when a line is first drawn.

    Textual queries the whole file on every key press (~130 ms at 1500 lines); only visible lines are needed.
    """

    def __init__(self, area: TextArea):
        super().__init__(list)
        self.area = area

    def __bool__(self) -> bool:  # Textual skips highlighting when this is falsy, and it starts out empty
        return True

    def __missing__(self, line: int) -> list:
        first = line - line % CHUNK
        last = first + CHUNK - 1
        for n in range(first, last + 1):
            self[n] = []
        if self.area._highlight_query:
            found = self.area.document.query_syntax_tree(self.area._highlight_query, (first, 0), (last + 1, 0))
            for name, nodes in found.items():
                for node in nodes:
                    (r0, c0), (r1, c1) = node.start_point, node.end_point
                    for n in range(max(r0, first), min(r1, last) + 1):
                        self[n].append((c0 if n == r0 else 0, c1 if n == r1 else None, name))
        return self[line]


class CompletingArea(TextArea):
    """Shows the rest of the word as ghost text; Tab or → accepts it."""

    def complete(self, before: str) -> str:
        """The text to suggest after `before` (the current line up to the cursor)."""
        return ""

    def update_suggestion(self) -> None:
        row, col = self.cursor_location
        line = self.document.get_line(row)
        free = self.selection.is_empty and not line[col:col + 1].isalnum()
        self.suggestion = self.complete(line[:col]) if free and not self.read_only else ""

    def on_text_area_selection_changed(self) -> None:
        self.update_suggestion()  # the cursor moved: a suggestion for the old place must not be insertable here

    async def _on_key(self, event: events.Key) -> None:
        if event.key == "tab" and self.suggestion:
            event.stop()
            event.prevent_default()
            self.insert(self.suggestion)
        else:
            await super()._on_key(event)


class CodeArea(CompletingArea):
    def __init__(self, *args, **kw):
        super().__init__(*args, tab_behavior="indent", **kw)

    def _build_highlight_map(self) -> None:  # private Textual hook, called after every edit
        self._line_cache.clear()
        self._highlights = LazyHighlights(self)

    def complete(self, before: str) -> str:
        m = re.search(r"\w{2,}$", before)
        if not m:
            return ""
        prefix, row = m[0], self.cursor_location[0]
        words = Counter(WORD.findall("\n".join(self.document.lines[max(0, row - NEARBY):row + NEARBY])))
        hits = [w for w in words if w.startswith(prefix) and len(w) > len(prefix)]
        return max(hits, key=lambda w: (words[w], -len(w), w))[len(prefix):] if hits else ""

    async def _on_key(self, event: events.Key) -> None:
        if event.key == "enter" and not self.read_only:  # keep the indentation, one level more after an opener
            event.stop()
            event.prevent_default()
            start, end = sorted(self.selection)
            before = self.document.get_line(start[0])[:start[1]]
            indent = before[:len(before) - len(before.lstrip())]
            if before.rstrip().endswith(OPENERS):
                indent += " " * self.indent_width
            self.replace("\n" + indent, start, end, maintain_selection_offset=False)
        else:
            await super()._on_key(event)
