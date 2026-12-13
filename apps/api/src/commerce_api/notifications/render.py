"""Renders an outbox row into subject, plain text and HTML (Jinja2, autoescaped HTML).

Two files per message under `templates/`: `<name>.html.j2` (autoescaped, chosen by extension)
and `<name>.txt.j2` (plain text, never parsed as markup), each over a shared layout.
Templates are part of the code: nothing a user typed is ever compiled as a template, only
passed in as data.
"""

from dataclasses import dataclass
from functools import lru_cache

from jinja2 import Environment, PackageLoader, StrictUndefined, select_autoescape

from commerce_api.domain.money import with_symbol
from commerce_api.notifications.messages import Template, parse, subject


@dataclass(frozen=True, slots=True)
class Links:
    """The store's name and the absolute URLs for this one email, from the sender."""

    brand: str
    storefront: str
    # The order page (through a signed link for guests), when the email is about an order.
    order: str | None = None
    # The single-use account link (verify / reset), or the admin page for staff alerts.
    action: str | None = None
    # Newsletter email: leave the list without signing in.
    unsubscribe: str | None = None
    # Marketing email: the RFC 8058 one-click address mail clients POST to (List-Unsubscribe).
    one_click: str | None = None


@dataclass(frozen=True, slots=True)
class Rendered:
    subject: str
    text: str
    html: str


@lru_cache(maxsize=1)
def _environment() -> Environment:
    # Not Flask: HTML templates are always autoescaped and tested for it (ADR 0015).
    env = Environment(  # nosemgrep: direct-use-of-jinja2
        loader=PackageLoader("commerce_api.notifications", "templates"),
        # Escaping follows the file: HTML templates always, plain-text ones never.
        autoescape=select_autoescape(
            enabled_extensions=("html.j2",),
            disabled_extensions=("txt.j2",),
            default_for_string=True,
            default=True,
        ),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )
    env.filters["money"] = with_symbol
    return env


def _one_line(value: str) -> str:
    """Subjects go into a header: no line breaks, bounded length."""
    return " ".join(value.split())[:200]


def render(template: Template, context: object, links: Links) -> Rendered:
    model = parse(template, context)
    data = {"c": model, "links": links, "store": links.brand}
    title = _one_line(subject(template, model))
    env = _environment()
    text = env.get_template(f"{template.value}.txt.j2").render(title=title, **data)
    html = env.get_template(f"{template.value}.html.j2").render(title=title, **data)
    return Rendered(subject=title, text=text.strip() + "\n", html=html)
