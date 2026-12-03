"""Check that a message built for parse_mode="HTML" is safe to send.

Telegram rejects a message with an unknown tag, an unclosed tag or a bare
"&" or "<". A merchant or person name typed by someone else must never do
that, so tests build messages with "A&B <x>" and run them through here.
"""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from typing import List, Tuple

ALLOWED_TAGS = {"b", "i", "blockquote"}
ALLOWED_ATTRS = {"blockquote": {"expandable"}}
_TAG = re.compile(r"</?[a-z]+(?: [a-z]+)?>")
# Telegram knows these named entities and any numeric one.
_BARE_AMPERSAND = re.compile(r"&(?!(?:amp|lt|gt|quot|#\d+|#x[0-9a-fA-F]+);)")


class _TagChecker(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.stack = []  # type: List[str]
        self.problems = []  # type: List[str]

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, str]]) -> None:
        if tag not in ALLOWED_TAGS:
            self.problems.append("tag <%s> is not allowed" % tag)
        for name, _ in attrs:
            if name not in ALLOWED_ATTRS.get(tag, set()):
                self.problems.append("attribute %s on <%s> is not allowed" % (name, tag))
        self.stack.append(tag)

    def handle_endtag(self, tag: str) -> None:
        if not self.stack or self.stack[-1] != tag:
            self.problems.append("</%s> does not close the open tag" % tag)
            return
        self.stack.pop()


def assert_safe_html(text: str) -> None:
    """Fail unless *text* uses only b, i and blockquote, all properly closed."""
    checker = _TagChecker()
    checker.feed(text)
    checker.close()
    problems = list(checker.problems)
    if checker.stack:
        problems.append("unclosed tags: %s" % checker.stack)
    if _BARE_AMPERSAND.search(text):
        problems.append("bare '&'")
    if re.search(r"[<>]", _TAG.sub("", text)):
        problems.append("bare '<' or '>'")
    assert not problems, "%s in %r" % ("; ".join(problems), text)


def visible(text: str) -> str:
    """The text as Telegram shows it: tags dropped, entities decoded."""
    return html.unescape(re.sub(r"</?(?:b|i|blockquote)(?: expandable)?>", "", text))
