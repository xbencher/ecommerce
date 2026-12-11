"""Rich text for product descriptions, care instructions and size guides.

Admins write CommonMark (with tables). The storefront never receives HTML: the source is
parsed with raw HTML disabled and converted into a small tree of typed nodes, which the
storefront renders as React elements. Anything outside the node set is reduced to its text, so
there is no markup to sanitise and nothing a browser could execute.
"""

from collections.abc import Callable
from typing import Final, Literal

from markdown_it import MarkdownIt
from markdown_it.tree import SyntaxTreeNode
from pydantic import BaseModel, ConfigDict

MAX_SOURCE_LENGTH: Final = 20_000

_markdown: Final = MarkdownIt("commonmark", {"html": False, "linkify": False, "typographer": True})
_markdown.enable("table")

NodeType = Literal[
    # blocks
    "paragraph",
    "heading",
    "bullet_list",
    "ordered_list",
    "list_item",
    "blockquote",
    "rule",
    "table",
    "table_head",
    "table_body",
    "table_row",
    "table_header",
    "table_cell",
    # inline
    "text",
    "strong",
    "emphasis",
    "link",
    "line_break",
]
Align = Literal["left", "center", "right"]


class RichNode(BaseModel):
    """One node of rich text. `text` only on text nodes, `href` only on links, `level` (2-4)
    only on headings, `align` only on table cells."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    type: NodeType
    text: str | None = None
    href: str | None = None
    level: int | None = None
    align: Align | None = None
    children: list["RichNode"] = []


_BLOCKS: Final[dict[str, NodeType]] = {
    "bullet_list": "bullet_list",
    "ordered_list": "ordered_list",
    "list_item": "list_item",
    "blockquote": "blockquote",
    "table": "table",
    "thead": "table_head",
    "tbody": "table_body",
    "tr": "table_row",
    "th": "table_header",
    "td": "table_cell",
}
_INLINE: Final[dict[str, NodeType]] = {"strong": "strong", "em": "emphasis"}
_ALIGN: Final[dict[str, Align]] = {
    "text-align:left": "left",
    "text-align:center": "center",
    "text-align:right": "right",
}


def safe_href(href: str) -> str | None:
    """Links may go to https pages, email addresses or paths on this site; nothing else
    (no javascript:, data:, protocol-relative or plain-http URLs)."""
    if href.startswith(("https://", "mailto:")):
        return href
    if href.startswith("/") and not href.startswith("//") and "\\" not in href:
        return href
    return None


def _text(value: str) -> RichNode:
    return RichNode(type="text", text=value)


def _children(node: SyntaxTreeNode) -> list[RichNode]:
    return [
        converted
        for child in node.children
        for converted in _convert(child)
        if not (converted.type == "text" and not converted.text)
    ]


def _link(node: SyntaxTreeNode) -> list[RichNode]:
    href = node.attrs.get("href")
    target = safe_href(href) if isinstance(href, str) else None
    if target is None:
        return _children(node)
    return [RichNode(type="link", href=target, children=_children(node))]


def _heading(node: SyntaxTreeNode) -> list[RichNode]:
    # The page title is the only h1; Markdown headings become h2-h4.
    level = min(max(int(node.tag[1]), 2), 4)
    return [RichNode(type="heading", level=level, children=_children(node))]


def _paragraph(node: SyntaxTreeNode) -> list[RichNode]:
    if node.hidden:
        # Tight list items: their paragraph is not a block of its own.
        return _children(node)
    return [RichNode(type="paragraph", children=_children(node))]


def _block(node: SyntaxTreeNode) -> list[RichNode]:
    style = node.attrs.get("style")
    align = _ALIGN.get(style) if isinstance(style, str) else None
    return [RichNode(type=_BLOCKS[node.type], align=align, children=_children(node))]


def _inline(node: SyntaxTreeNode) -> list[RichNode]:
    return [RichNode(type=_INLINE[node.type], children=_children(node))]


def _code(node: SyntaxTreeNode) -> list[RichNode]:
    return [RichNode(type="paragraph", children=[_text(node.content.rstrip("\n"))])]


_HANDLERS: Final[dict[str, Callable[[SyntaxTreeNode], list[RichNode]]]] = {
    "text": lambda node: [_text(node.content)],
    "code_inline": lambda node: [_text(node.content)],
    "softbreak": lambda _: [_text(" ")],
    "hardbreak": lambda _: [RichNode(type="line_break")],
    "hr": lambda _: [RichNode(type="rule")],
    "link": _link,
    "heading": _heading,
    "paragraph": _paragraph,
    "fence": _code,
    "code_block": _code,
    **dict.fromkeys(_INLINE, _inline),
    **dict.fromkeys(_BLOCKS, _block),
}


def _convert(node: SyntaxTreeNode) -> list[RichNode]:
    """Known nodes by their handler; anything else (inline wrappers, images: product media has
    its own gallery) is reduced to its children, so only text survives."""
    handler = _HANDLERS.get(node.type)
    return handler(node) if handler is not None else _children(node)


def rich_text(source: str) -> list[RichNode]:
    """Markdown source -> rich text nodes. Empty source gives an empty list."""
    return _children(SyntaxTreeNode(_markdown.parse(source)))
