"""Purpose: Normalize formatted titles and extract plain text from JATS.
Inputs: Bibliographic strings with inline markup or entity references.
Outputs: Plain text and case-insensitive comparison keys.
Depends: Python standard library.
"""

import re
from functools import lru_cache
from html.parser import HTMLParser
from unicodedata import normalize


def count_markup(value: str) -> int:
    """Count what may start a tag or an entity. Reading each one is slow."""
    return value.count("<") + value.count("&")


class _PlainText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, text):
        self.parts.append(text)

    def handle_starttag(self, tag, attributes):
        if tag.split(":")[-1] in {"p", "br", "title", "sec", "list-item"}:
            self.parts.append(" ")


# Grouping needs the same text several times in quick succession.
@lru_cache(maxsize=32)
def plain_text(value: str) -> str:
    if not count_markup(value):
        return value.strip()
    parser = _PlainText()
    parser.feed(value)
    parser.close()
    return "".join(parser.parts).strip()


def title_key(value: str) -> str:
    folded = normalize("NFKC", plain_text(value)).casefold()
    return re.sub(r"[\W_]+", "", folded)
