"""Rich text for product descriptions, care instructions and size guides.

Admins write CommonMark. Raw HTML in the source is disabled, so the renderer can only produce
its own tags; nh3 (ammonia) then enforces an allowlist anyway as a second layer. The source is
stored, and the HTML is rendered on read (cached with the catalog).
"""

from typing import Final

import nh3
from markdown_it import MarkdownIt

MAX_SOURCE_LENGTH: Final = 20_000

_markdown: Final = MarkdownIt("commonmark", {"html": False, "linkify": False, "typographer": True})
_markdown.enable("table")

_ALLOWED_TAGS: Final = {
    "p",
    "br",
    "strong",
    "em",
    "ul",
    "ol",
    "li",
    "h2",
    "h3",
    "h4",
    "blockquote",
    "a",
    "hr",
    "table",
    "thead",
    "tbody",
    "tr",
    "th",
    "td",
}
_ALLOWED_ATTRIBUTES: Final = {"a": {"href", "title"}, "th": {"align"}, "td": {"align"}}


def render_markdown(source: str) -> str:
    html = _markdown.render(source)
    return nh3.clean(
        html,
        tags=_ALLOWED_TAGS,
        attributes=_ALLOWED_ATTRIBUTES,
        url_schemes={"https", "mailto"},
        link_rel="noopener noreferrer nofollow",
    )
