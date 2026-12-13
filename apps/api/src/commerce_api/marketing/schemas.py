import uuid
from datetime import datetime
from typing import Annotated, Final, Literal, Self

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from commerce_api.auth.schemas import Email, TurnstileToken
from commerce_api.catalog.schemas import AltText, Slug
from commerce_api.checkout.coupons import CouponRules
from commerce_api.db.enums import (
    BannerPlacement,
    CampaignStatus,
    DiscountType,
    HomepageSectionKind,
    PublishStatus,
    SubscriberStatus,
    SuppressionReason,
    Theme,
)
from commerce_api.domain.text import Trimmed

Title = Annotated[str, Trimmed(min_length=1, max_length=120)]


def _upper(value: object) -> object:
    return value.strip().upper() if isinstance(value, str) else value


# Shoppers type codes in any case; they are stored and matched upper-case.
CouponCode = Annotated[
    str, BeforeValidator(_upper), StringConstraints(pattern=r"^[A-Z0-9][A-Z0-9_-]{2,39}$")
]
# Percentage coupons are stored in basis points: 10,000 is 100%.
FULL_PERCENT: Final = 10_000
Minor = Annotated[int, Field(ge=0, le=100_000_000)]
# A same-site path or an https URL: never javascript:, data: or protocol-relative.
SafeUrl = Annotated[str, Field(pattern=r"^(/[^/\s][^\s]*|/|https://[^\s]+)$", max_length=2048)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# ---------------------------------------------------------------- coupons


class CouponSpec(_Strict):
    code: CouponCode
    description: Annotated[str, Field(max_length=300)] = ""
    discount_type: DiscountType
    # Percentage in basis points (1 to 10,000), a fixed amount in paise, 0 for free shipping.
    value: Minor
    min_subtotal_minor: Minor | None = None
    max_discount_minor: Annotated[int, Field(gt=0, le=100_000_000)] | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    usage_limit: Annotated[int, Field(gt=0, le=1_000_000)] | None = None
    per_customer_limit: Annotated[int, Field(gt=0, le=1000)] | None = None
    is_active: bool = True
    rules: CouponRules = Field(default_factory=CouponRules)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        match self.discount_type:
            case DiscountType.PERCENTAGE if not 1 <= self.value <= FULL_PERCENT:
                msg = "a percentage is 1 to 10,000 basis points (0.01% to 100%)"
                raise ValueError(msg)
            case DiscountType.FIXED_AMOUNT if self.value == 0:
                msg = "a fixed discount needs an amount"
                raise ValueError(msg)
            case DiscountType.FREE_SHIPPING if self.value != 0:
                msg = "free shipping has no amount"
                raise ValueError(msg)
            case _:
                pass
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            msg = "the coupon must end after it starts"
            raise ValueError(msg)
        return self


class CouponOut(CouponSpec):
    id: uuid.UUID
    redemptions: int
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------- collections


class CollectionIn(_Strict):
    slug: Slug
    title: Title
    description: Annotated[str, Field(max_length=1000)] = ""
    status: PublishStatus = PublishStatus.DRAFT


class CollectionOut(CollectionIn):
    id: uuid.UUID
    product_ids: list[uuid.UUID]
    updated_at: datetime


class CollectionProducts(_Strict):
    product_ids: Annotated[list[uuid.UUID], Field(max_length=200)]


# ---------------------------------------------------------------- banners and homepage


class BannerIn(_Strict):
    placement: BannerPlacement
    title: Annotated[str, Trimmed(min_length=1, max_length=160)]
    subtitle: Annotated[str, Field(max_length=300)] | None = None
    cta_label: Annotated[str, Field(min_length=1, max_length=40)] | None = None
    cta_url: SafeUrl | None = None
    theme: Theme = Theme.IVORY
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    is_active: bool = True

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if (self.cta_label is None) != (self.cta_url is None):
            msg = "a call to action needs both a label and a link"
            raise ValueError(msg)
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            msg = "the banner must end after it starts"
            raise ValueError(msg)
        return self


class BannerOut(BannerIn):
    id: uuid.UUID
    image_url: str | None
    image_alt: str | None
    updated_at: datetime


class SectionIn(_Strict):
    kind: HomepageSectionKind
    heading: Annotated[str, Field(max_length=120)] | None = None
    banner_id: uuid.UUID | None = None
    collection_id: uuid.UUID | None = None
    is_active: bool = True

    @model_validator(mode="after")
    def _references(self) -> Self:
        needs_banner = self.kind in {HomepageSectionKind.HERO, HomepageSectionKind.EDITORIAL}
        needs_collection = self.kind is HomepageSectionKind.FEATURED_COLLECTION
        if needs_banner != (self.banner_id is not None):
            msg = "hero and editorial sections show a banner (and only they do)"
            raise ValueError(msg)
        if needs_collection != (self.collection_id is not None):
            msg = "a featured collection section shows a collection (and only it does)"
            raise ValueError(msg)
        return self


class SectionOut(SectionIn):
    id: uuid.UUID
    position: int


class HomepageLayout(_Strict):
    """The whole homepage at once, in order: saving replaces the arrangement atomically."""

    sections: Annotated[list[SectionIn], Field(max_length=20)]
    version: datetime | None


class HomepageOut(_Strict):
    sections: list[SectionOut]
    version: datetime | None


# ---------------------------------------------------------------- newsletter


class SubscribeRequest(_Strict):
    email: Email
    turnstile_token: TurnstileToken
    # The visitor ticked the consent box; the wording they saw is stored with the address.
    consent: Literal[True]
    source: Literal["footer", "checkout", "account"] = "footer"


class NewsletterToken(_Strict):
    # A signed link: 40 bytes as unpadded base64url (`signed_links.py`).
    token: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{54}$")]


class SubscriberOut(_Strict):
    id: uuid.UUID
    email: str
    status: SubscriberStatus
    source: str
    created_at: datetime
    confirmed_at: datetime | None
    unsubscribed_at: datetime | None


class SubscriberPage(_Strict):
    subscribers: list[SubscriberOut]
    counts: dict[SubscriberStatus, int]
    next_cursor: str | None


class SubscriberFilters(_Strict):
    status: SubscriberStatus | None = None
    q: Annotated[str, Trimmed(max_length=120)] | None = None
    cursor: Annotated[str, Field(max_length=200)] | None = None


class BannerImage(_Strict):
    alt_text: AltText


# ---------------------------------------------------------------- campaigns


class CampaignIn(_Strict):
    subject: Annotated[str, Trimmed(min_length=1, max_length=150)]
    # Plain text: paragraphs separated by a blank line. Never HTML.
    body: Annotated[str, Field(min_length=1, max_length=20_000)]


class CampaignDelivery(_Strict):
    """Where the queued emails stand (sent and failed rows are purged after 30 and 90 days)."""

    queued: int
    pending: int
    sent: int
    failed: int


class CampaignOut(_Strict):
    id: uuid.UUID
    subject: str
    body: str
    status: CampaignStatus
    created_at: datetime
    updated_at: datetime
    sending_started_at: datetime | None
    finished_at: datetime | None
    sent_by: str | None
    # Confirmed subscribers not suppressed: who a send would reach now.
    audience: int
    delivery: CampaignDelivery


class CampaignSummary(_Strict):
    id: uuid.UUID
    subject: str
    status: CampaignStatus
    created_at: datetime
    finished_at: datetime | None
    queued: int


class CampaignSend(_Strict):
    # The `updated_at` the admin reviewed: what is sent is exactly what they read.
    version: datetime


class SuppressionIn(_Strict):
    email: Email
    detail: Annotated[str, Trimmed(max_length=200)] = ""


class SuppressionOut(_Strict):
    id: uuid.UUID
    email: str
    reason: SuppressionReason
    detail: str
    created_at: datetime
