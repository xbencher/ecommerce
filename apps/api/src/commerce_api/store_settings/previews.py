"""Sample data to preview every transactional email from the admin. The templates themselves
are code: reviewed, escaped and tested, never edited at runtime (ADR 0017)."""

import uuid
from typing import Final

from commerce_api.notifications.messages import Template
from commerce_api.notifications.render import Links, render
from commerce_api.store_settings.schemas import TemplatePreview

_ORDER: Final = uuid.UUID("00000000-0000-7000-8000-000000000001")
_USER: Final = uuid.UUID("00000000-0000-7000-8000-000000000002")
_REF: Final[dict[str, object]] = {
    "order_id": str(_ORDER),
    "number": 100123,
    "customer_name": "Asha Kapoor",
}
_ACCOUNT: Final[dict[str, object]] = {"user_id": str(_USER), "customer_name": "Asha Kapoor"}

SAMPLES: Final[dict[Template, dict[str, object]]] = {
    Template.ORDER_CONFIRMED: {
        **_REF,
        "lines": [
            {
                "name": "Silk monogram bandana",
                "detail": "Ivory · monogram “AK”",
                "quantity": 1,
                "total_minor": 450000,
            }
        ],
        "currency": "INR",
        "total_minor": 450000,
        "tax_minor": 48214,
        "customised": True,
    },
    Template.PROOF_READY: {**_REF, "piece": "Silk monogram bandana", "revision": 1},
    Template.DESIGN_REJECTED: {
        **_REF,
        "piece": "Silk monogram bandana",
        "message": "The artwork is too small to print sharply at this size.",
    },
    Template.PRODUCTION_STARTED: _REF,
    Template.ORDER_SHIPPED: {
        **_REF,
        "carrier": "Blue Dart",
        "tracking_number": "BD123456789IN",
        "tracking_url": None,
    },
    Template.ORDER_DELIVERED: _REF,
    Template.ORDER_CANCELLED: {**_REF, "reason": "Cancelled at your request.", "refund_due": True},
    Template.REFUND_PROCESSED: {**_REF, "amount_minor": 450000, "currency": "INR"},
    Template.VERIFY_EMAIL: _ACCOUNT,
    Template.ACCOUNT_RECOVERY: _ACCOUNT,
    Template.ACCOUNT_EXISTS: _ACCOUNT,
    Template.CREDENTIALS_CHANGED: _ACCOUNT,
    Template.STAFF_CREDENTIALS_CHANGED: _ACCOUNT,
    Template.ADMIN_INVITE: _ACCOUNT,
    Template.NEWSLETTER_CONFIRM: {"subscriber_id": str(_USER)},
    Template.GIFT_CARD: {
        "gift_card_id": str(_USER),
        "recipient_name": "Asha",
        "amount_minor": 500000,
        "currency": "INR",
        "code": "7K3M-Q9PX-2HDR-W4NT",
        "expires_on": "2027-12-31",
        "message": "Happy birthday, with love from all of us.",
    },
    Template.NEWSLETTER_CAMPAIGN: {
        "campaign_id": str(_USER),
        "subscriber_id": str(_USER),
        "subject": "The winter edit is here",
        "paragraphs": [
            "Hand-loomed pashmina in five new colours, finished in our atelier.",
            "Every piece can carry your monogram, embroidered by hand.",
        ],
    },
    Template.LOW_STOCK: {
        "lines": [{"name": "Ivory silk (metre)", "available": 3, "threshold": 5, "unit": "meter"}]
    },
}


# A reserved example domain (RFC 2606): preview links lead nowhere and carry no tokens.
_INERT: Final = "https://store.example"


def preview(template: Template, brand: str) -> TemplatePreview:
    store = _INERT
    links = Links(
        brand,
        store,
        order=f"{store}/orders/preview",
        action=f"{store}/#preview",
        unsubscribe=f"{store}/#unsubscribe",
    )
    rendered = render(template, SAMPLES[template], links)
    return TemplatePreview(
        template=template.value, subject=rendered.subject, text=rendered.text, html=rendered.html
    )
