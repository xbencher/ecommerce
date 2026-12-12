import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from commerce_api.catalog.schemas import SeoOut, Slug
from commerce_api.catalog.text import MAX_SOURCE_LENGTH, RichNode
from commerce_api.db.enums import PublishStatus

# One or more lower-case segments: /about, /legal/privacy. Served at /pages<path>.
PagePath = Annotated[
    str,
    StringConstraints(
        pattern=r"^/[a-z0-9]+(-[a-z0-9]+)*(/[a-z0-9]+(-[a-z0-9]+)*)*$", max_length=200
    ),
]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Markdown = Annotated[str, Field(max_length=MAX_SOURCE_LENGTH)]
SitePath = Annotated[str, StringConstraints(pattern=r"^/[^/\s?#][^\s?#]*$", max_length=512)]
# Same-site path or an https URL; never javascript:, data: or protocol-relative.
Target = Annotated[
    str, StringConstraints(pattern=r"^(/[^/\s][^\s]*|/|https://[^\s]+)$", max_length=2048)
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _Out(BaseModel):
    model_config = ConfigDict(frozen=True)


# ---------------------------------------------------------------- pages and journal


class PageIn(_Strict):
    path: PagePath
    title: Title
    excerpt: Annotated[str, Field(max_length=500)] = ""
    body: Markdown = ""
    status: PublishStatus = PublishStatus.DRAFT


class PostIn(_Strict):
    """A journal post lives at /journal/<slug>."""

    slug: Slug
    title: Title
    excerpt: Annotated[str, Field(max_length=500)] = ""
    body: Markdown = ""
    status: PublishStatus = PublishStatus.DRAFT


class PageOut(_Out):
    id: uuid.UUID
    # Where the storefront shows it: /pages/... or /journal/...
    url: str
    path: str
    title: str
    excerpt: str
    body: str
    status: PublishStatus
    published_at: datetime | None
    updated_at: datetime


class PageSummary(_Out):
    id: uuid.UUID
    url: str
    path: str
    title: str
    status: PublishStatus
    published_at: datetime | None
    updated_at: datetime


# ---------------------------------------------------------------- FAQs


class FaqIn(_Strict):
    topic: Slug
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    answer: Annotated[str, Field(min_length=1, max_length=MAX_SOURCE_LENGTH)]
    is_published: bool = False


class FaqOut(_Out):
    id: uuid.UUID
    topic: str
    question: str
    answer: str
    is_published: bool
    position: int
    updated_at: datetime


class FaqOrder(_Strict):
    topic: Slug
    ids: Annotated[list[uuid.UUID], Field(max_length=500)]


# ---------------------------------------------------------------- redirects


class RedirectIn(_Strict):
    from_path: SitePath
    to_path: Target
    status_code: Literal[301, 302, 307, 308] = 301
    is_active: bool = True


class RedirectRule(_Out):
    id: uuid.UUID
    from_path: str
    to_path: str
    status_code: int
    is_active: bool
    hit_count: int
    updated_at: datetime


class RedirectFilters(_Strict):
    q: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None


# ---------------------------------------------------------------- storefront


class PublicPage(_Out):
    url: str
    title: str
    excerpt: str
    body: list[RichNode]
    published_at: datetime
    updated_at: datetime
    seo: SeoOut


class PostCard(_Out):
    url: str
    title: str
    excerpt: str
    published_at: datetime


class JournalPage(_Out):
    posts: list[PostCard]
    page: int
    pages: int


class PublicFaq(_Out):
    question: str
    answer: list[RichNode]


class FaqTopic(_Out):
    topic: str
    questions: list[PublicFaq]


class FaqList(_Out):
    topics: list[FaqTopic]


class SitemapLink(_Out):
    path: str
    updated_at: datetime


class ContentSitemap(_Out):
    links: list[SitemapLink]
