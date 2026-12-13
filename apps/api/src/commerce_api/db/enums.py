from enum import StrEnum


class AuthRealm(StrEnum):
    """Which application a session belongs to. Admin sessions always passed TOTP."""

    CUSTOMER = "customer"
    ADMIN = "admin"


class UserKind(StrEnum):
    CUSTOMER = "customer"
    STAFF = "staff"


class AttributeKind(StrEnum):
    SELECT = "select"
    MULTISELECT = "multiselect"
    TEXT = "text"
    NUMBER = "number"
    BOOLEAN = "boolean"
    COLOR = "color"


class ProductStatus(StrEnum):
    DRAFT = "draft"
    SCHEDULED = "scheduled"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class MediaKind(StrEnum):
    IMAGE = "image"
    VIDEO = "video"


class MaterialUnit(StrEnum):
    METER = "meter"
    SQUARE_METER = "square_meter"
    GRAM = "gram"
    PIECE = "piece"


class CustomizationKind(StrEnum):
    COLOR = "color"
    MATERIAL = "material"
    IMAGE = "image"
    TEXT = "text"
    FONT = "font"


class StockMovementReason(StrEnum):
    RECEIPT = "receipt"
    SALE = "sale"
    RETURN = "return"
    ADJUSTMENT = "adjustment"
    RESERVATION = "reservation"
    RELEASE = "release"
    PRODUCTION = "production"
    DAMAGE = "damage"


class CartStatus(StrEnum):
    ACTIVE = "active"
    CONVERTED = "converted"
    ABANDONED = "abandoned"


class DiscountType(StrEnum):
    PERCENTAGE = "percentage"
    FIXED_AMOUNT = "fixed_amount"
    FREE_SHIPPING = "free_shipping"


class OrderStatus(StrEnum):
    PENDING_PAYMENT = "pending_payment"
    PAID = "paid"
    DESIGN_REVIEW = "design_review"
    IN_PRODUCTION = "in_production"
    QUALITY_CHECK = "quality_check"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"
    RETURNED = "returned"
    REFUNDED = "refunded"


class GiftCardStatus(StrEnum):
    ACTIVE = "active"
    DISABLED = "disabled"


class GiftCardEntryKind(StrEnum):
    """Ledger entries: issued (+), redeemed by an order (-), released when that order was
    cancelled unpaid (+), restored by a refund to the card (+)."""

    ISSUED = "issued"
    REDEEMED = "redeemed"
    RELEASED = "released"
    RESTORED = "restored"


class GiftCardRestoreStatus(StrEnum):
    """A refund to a card: asked by one admin, decided by another (four eyes)."""

    REQUESTED = "requested"
    APPROVED = "approved"
    REJECTED = "rejected"


class PaymentProvider(StrEnum):
    RAZORPAY = "razorpay"
    STRIPE = "stripe"


class PaymentStatus(StrEnum):
    CREATED = "created"
    AUTHORIZED = "authorized"
    CAPTURED = "captured"
    FAILED = "failed"
    REFUNDED = "refunded"
    PARTIALLY_REFUNDED = "partially_refunded"


class RefundStatus(StrEnum):
    REQUESTED = "requested"
    APPROVED = "approved"
    REJECTED = "rejected"
    PROCESSING = "processing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class ReviewStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class PublishStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"


class BannerPlacement(StrEnum):
    HOME_HERO = "home_hero"
    ANNOUNCEMENT_BAR = "announcement_bar"
    CATEGORY_HEADER = "category_header"
    EDITORIAL = "editorial"


class Theme(StrEnum):
    IVORY = "ivory"
    NOIR = "noir"


class SeoEntityType(StrEnum):
    HOME = "home"
    PRODUCT = "product"
    CATEGORY = "category"
    CMS_PAGE = "cms_page"


class ActorType(StrEnum):
    USER = "user"
    SYSTEM = "system"


class DesignReviewStatus(StrEnum):
    """One customised piece on its way to production (ADR 0016)."""

    AWAITING_REVIEW = "awaiting_review"
    PROOF_SENT = "proof_sent"
    CHANGES_REQUESTED = "changes_requested"
    APPROVED = "approved"
    REJECTED = "rejected"


class DesignReviewAction(StrEnum):
    PROOF_SENT = "proof_sent"
    APPROVED = "approved"
    CHANGES_REQUESTED = "changes_requested"
    REJECTED = "rejected"
    MESSAGE = "message"


class ReviewParty(StrEnum):
    """Who wrote a design-review entry: the atelier, the customer, or the system."""

    ATELIER = "atelier"
    CUSTOMER = "customer"
    SYSTEM = "system"


class EmailStatus(StrEnum):
    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"


class UserTokenPurpose(StrEnum):
    VERIFY_EMAIL = "verify_email"
    ACCOUNT_RECOVERY = "reset_password"
    # A new admin sets a password and enrols an authenticator from this link (ADR 0017).
    ADMIN_INVITE = "admin_invite"


class HomepageSectionKind(StrEnum):
    """What one homepage block shows, in the order staff arrange them (ADR 0017)."""

    HERO = "hero"
    CATEGORIES = "categories"
    FEATURED_COLLECTION = "featured_collection"
    EDITORIAL = "editorial"
    NEW_ARRIVALS = "new_arrivals"


class SubscriberStatus(StrEnum):
    PENDING = "pending"
    SUBSCRIBED = "subscribed"
    UNSUBSCRIBED = "unsubscribed"


class CampaignStatus(StrEnum):
    """Draft (editable), sending (being queued and delivered), sent, or cancelled mid-send."""

    DRAFT = "draft"
    SENDING = "sending"
    SENT = "sent"
    CANCELLED = "cancelled"


class SuppressionReason(StrEnum):
    """Why marketing email no longer goes to an address."""

    BOUNCE = "bounce"
    COMPLAINT = "complaint"
    MANUAL = "manual"
