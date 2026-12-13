import uuid
from enum import Enum
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status

from commerce_api.auth.deps import Db, Meta, Res, admin_ip_allowed
from commerce_api.auth.routes_common import ERROR, Responses
from commerce_api.backoffice import (
    CSV_RESPONSE,
    ERRORS,
    BannersManage,
    CollectionsManage,
    CouponsManage,
    Edit,
    HomepageManage,
    NewsletterExport,
    NewsletterManage,
    csv_download,
)
from commerce_api.catalog.deps import public_read
from commerce_api.catalog.problems import IMAGE_TOO_LARGE
from commerce_api.catalog.routes_admin import IMAGE_BODY, UPLOAD_ERRORS
from commerce_api.catalog.schemas import AltText, Slug
from commerce_api.marketing import campaigns, newsletter, public, service
from commerce_api.marketing.public import CollectionPage, StorefrontContent
from commerce_api.marketing.schemas import (
    BannerIn,
    BannerOut,
    CampaignIn,
    CampaignOut,
    CampaignSend,
    CampaignSummary,
    CollectionIn,
    CollectionOut,
    CollectionProducts,
    CouponOut,
    CouponSpec,
    HomepageLayout,
    HomepageOut,
    NewsletterToken,
    SubscribeRequest,
    SubscriberFilters,
    SubscriberPage,
    SuppressionIn,
    SuppressionOut,
)
from commerce_api.media.body import read_capped
from commerce_api.media.images import MAX_UPLOAD_BYTES

admin = APIRouter(prefix="/admin/marketing", dependencies=[Depends(admin_ip_allowed)])
storefront = APIRouter(prefix="/content", dependencies=[Depends(public_read)])
newsletter_router = APIRouter(prefix="/newsletter")

_COUPONS: Final[list[str | Enum]] = ["admin-marketing-coupons"]
_COLLECTIONS: Final[list[str | Enum]] = ["admin-marketing-collections"]
_BANNERS: Final[list[str | Enum]] = ["admin-marketing-banners"]
_HOMEPAGE: Final[list[str | Enum]] = ["admin-marketing-homepage"]
_NEWSLETTER: Final[list[str | Enum]] = ["admin-marketing-newsletter"]
_CAMPAIGNS: Final[list[str | Enum]] = ["admin-marketing-campaigns"]
_PUBLIC: Final[list[str | Enum]] = ["content"]
_PUBLIC_ERRORS: Final[Responses] = {
    status.HTTP_400_BAD_REQUEST: ERROR,
    status.HTTP_404_NOT_FOUND: ERROR,
    status.HTTP_422_UNPROCESSABLE_CONTENT: ERROR,
    status.HTTP_429_TOO_MANY_REQUESTS: ERROR,
}
_NO_CONTENT: Final = status.HTTP_204_NO_CONTENT


# ---------------------------------------------------------------- coupons


@admin.get("/coupons", tags=_COUPONS, responses=ERRORS, summary="Coupons, newest first")
async def list_coupons(ctx: CouponsManage) -> list[CouponOut]:
    return await service.list_coupons(ctx.db)


@admin.post(
    "/coupons",
    tags=_COUPONS,
    responses=ERRORS,
    status_code=status.HTTP_201_CREATED,
    summary="Create a coupon",
)
async def create_coupon(body: CouponSpec, ctx: CouponsManage) -> CouponOut:
    return await service.create_coupon(ctx, body)


@admin.put("/coupons/{coupon_id}", tags=_COUPONS, responses=ERRORS, summary="Save a coupon")
async def update_coupon(
    coupon_id: uuid.UUID, body: Edit[CouponSpec], ctx: CouponsManage
) -> CouponOut:
    return await service.update_coupon(ctx, coupon_id, body)


@admin.delete(
    "/coupons/{coupon_id}",
    tags=_COUPONS,
    responses=ERRORS,
    status_code=_NO_CONTENT,
    summary="Delete a coupon (orders that used it keep their record)",
)
async def delete_coupon(coupon_id: uuid.UUID, ctx: CouponsManage) -> Response:
    await service.delete_coupon(ctx, coupon_id)
    return Response(status_code=_NO_CONTENT)


# ---------------------------------------------------------------- collections


@admin.get("/collections", tags=_COLLECTIONS, responses=ERRORS, summary="All collections")
async def list_collections(ctx: CollectionsManage) -> list[CollectionOut]:
    return await service.list_collections(ctx.db)


@admin.post(
    "/collections",
    tags=_COLLECTIONS,
    responses=ERRORS,
    status_code=status.HTTP_201_CREATED,
    summary="Create a collection",
)
async def create_collection(body: CollectionIn, ctx: CollectionsManage) -> CollectionOut:
    return await service.create_collection(ctx, body)


@admin.put(
    "/collections/{collection_id}",
    tags=_COLLECTIONS,
    responses=ERRORS,
    summary="Save a collection's details",
)
async def update_collection(
    collection_id: uuid.UUID, body: Edit[CollectionIn], ctx: CollectionsManage
) -> CollectionOut:
    return await service.update_collection(ctx, collection_id, body)


@admin.put(
    "/collections/{collection_id}/products",
    tags=_COLLECTIONS,
    responses=ERRORS,
    summary="Set a collection's products, in order",
)
async def set_collection_products(
    collection_id: uuid.UUID, body: CollectionProducts, ctx: CollectionsManage
) -> CollectionOut:
    return await service.set_collection_products(ctx, collection_id, body.product_ids)


@admin.delete(
    "/collections/{collection_id}",
    tags=_COLLECTIONS,
    responses=ERRORS,
    status_code=_NO_CONTENT,
    summary="Delete a collection",
)
async def delete_collection(collection_id: uuid.UUID, ctx: CollectionsManage) -> Response:
    await service.delete_collection(ctx, collection_id)
    return Response(status_code=_NO_CONTENT)


# ---------------------------------------------------------------- banners


@admin.get("/banners", tags=_BANNERS, responses=ERRORS, summary="All banners")
async def list_banners(ctx: BannersManage) -> list[BannerOut]:
    return await service.list_banners(ctx.db, ctx.resources.storage)


@admin.post(
    "/banners",
    tags=_BANNERS,
    responses=ERRORS,
    status_code=status.HTTP_201_CREATED,
    summary="Create a banner",
)
async def create_banner(body: BannerIn, ctx: BannersManage) -> BannerOut:
    return await service.create_banner(ctx, body)


@admin.put("/banners/{banner_id}", tags=_BANNERS, responses=ERRORS, summary="Save a banner")
async def update_banner(
    banner_id: uuid.UUID, body: Edit[BannerIn], ctx: BannersManage
) -> BannerOut:
    return await service.update_banner(ctx, banner_id, body)


@admin.delete(
    "/banners/{banner_id}",
    tags=_BANNERS,
    responses=ERRORS,
    status_code=_NO_CONTENT,
    summary="Delete a banner",
)
async def delete_banner(banner_id: uuid.UUID, ctx: BannersManage) -> Response:
    await service.delete_banner(ctx, banner_id)
    return Response(status_code=_NO_CONTENT)


@admin.put(
    "/banners/{banner_id}/image",
    tags=_BANNERS,
    responses=UPLOAD_ERRORS,
    openapi_extra=IMAGE_BODY,
    summary="Set the banner image: the raw JPEG, PNG or WebP bytes as the request body",
)
async def set_banner_image(
    banner_id: uuid.UUID,
    request: Request,
    ctx: BannersManage,
    alt_text: Annotated[AltText, Query()],
) -> BannerOut:
    data = await read_capped(request, MAX_UPLOAD_BYTES, IMAGE_TOO_LARGE.error())
    upload = service.BannerUpload(data=data, alt_text=alt_text)
    return await service.set_banner_image(ctx, banner_id, upload)


@admin.delete(
    "/banners/{banner_id}/image", tags=_BANNERS, responses=ERRORS, summary="Remove the image"
)
async def remove_banner_image(banner_id: uuid.UUID, ctx: BannersManage) -> BannerOut:
    return await service.remove_banner_image(ctx, banner_id)


# ---------------------------------------------------------------- homepage


@admin.get("/homepage", tags=_HOMEPAGE, responses=ERRORS, summary="The homepage arrangement")
async def get_homepage(ctx: HomepageManage) -> HomepageOut:
    return await service.homepage(ctx.db)


@admin.put(
    "/homepage",
    tags=_HOMEPAGE,
    responses=ERRORS,
    summary="Replace the homepage arrangement (all sections, in order)",
)
async def save_homepage(body: HomepageLayout, ctx: HomepageManage) -> HomepageOut:
    return await service.save_homepage(ctx, body)


# ---------------------------------------------------------------- newsletter admin


@admin.get("/newsletter", tags=_NEWSLETTER, responses=ERRORS, summary="Subscribers, newest first")
async def list_subscribers(
    filters: Annotated[SubscriberFilters, Query()], ctx: NewsletterManage
) -> SubscriberPage:
    return await newsletter.list_subscribers(ctx.db, filters)


@admin.get(
    "/newsletter/export",
    tags=_NEWSLETTER,
    responses={**CSV_RESPONSE, **ERRORS},
    summary=f"Export matching subscribers as CSV (newest {newsletter.EXPORT_LIMIT:,} at most)",
)
async def export_subscribers(
    filters: Annotated[SubscriberFilters, Query()], ctx: NewsletterExport
) -> Response:
    body, count = await newsletter.export_csv(ctx, filters)
    return csv_download(body, count, "newsletter")


# ---------------------------------------------------------------- campaigns

CampaignId = Annotated[uuid.UUID, Path()]


@admin.get("/campaigns", tags=_CAMPAIGNS, responses=ERRORS, summary="Campaigns, newest first")
async def list_campaigns(ctx: NewsletterManage) -> list[CampaignSummary]:
    return await campaigns.list_campaigns(ctx.db)


@admin.post(
    "/campaigns",
    tags=_CAMPAIGNS,
    responses=ERRORS,
    status_code=status.HTTP_201_CREATED,
    summary="Write a campaign (a draft until it is sent)",
)
async def create_campaign(body: CampaignIn, ctx: NewsletterManage) -> CampaignOut:
    return await campaigns.create(ctx, body)


@admin.get(
    "/campaigns/{campaign_id}",
    tags=_CAMPAIGNS,
    responses=ERRORS,
    summary="A campaign, who it would reach, and how its emails stand",
)
async def get_campaign(campaign_id: CampaignId, ctx: NewsletterManage) -> CampaignOut:
    return await campaigns.detail(ctx.db, campaign_id)


@admin.put("/campaigns/{campaign_id}", tags=_CAMPAIGNS, responses=ERRORS, summary="Edit a draft")
async def update_campaign(
    campaign_id: CampaignId, body: Edit[CampaignIn], ctx: NewsletterManage
) -> CampaignOut:
    return await campaigns.update(ctx, campaign_id, body.value, body.version)


@admin.delete(
    "/campaigns/{campaign_id}",
    tags=_CAMPAIGNS,
    responses=ERRORS,
    status_code=_NO_CONTENT,
    response_class=Response,
    summary="Delete a draft",
)
async def delete_campaign(campaign_id: CampaignId, ctx: NewsletterManage) -> Response:
    await campaigns.delete_draft(ctx, campaign_id)
    return Response(status_code=_NO_CONTENT)


@admin.post(
    "/campaigns/{campaign_id}/test",
    tags=_CAMPAIGNS,
    responses=ERRORS,
    summary="Email one copy to yourself",
)
async def test_campaign(campaign_id: CampaignId, ctx: NewsletterManage) -> CampaignOut:
    return await campaigns.send_test(ctx, campaign_id)


@admin.post(
    "/campaigns/{campaign_id}/send",
    tags=_CAMPAIGNS,
    responses=ERRORS,
    summary="Send the version you reviewed to every confirmed subscriber",
)
async def send_campaign(
    campaign_id: CampaignId, body: CampaignSend, ctx: NewsletterManage
) -> CampaignOut:
    return await campaigns.send(ctx, campaign_id, body.version)


@admin.post(
    "/campaigns/{campaign_id}/cancel",
    tags=_CAMPAIGNS,
    responses=ERRORS,
    summary="Stop a send in progress; emails not yet sent are dropped",
)
async def cancel_campaign(campaign_id: CampaignId, ctx: NewsletterManage) -> CampaignOut:
    return await campaigns.cancel(ctx, campaign_id)


@admin.get(
    "/suppressions",
    tags=_CAMPAIGNS,
    responses=ERRORS,
    summary="Addresses marketing email no longer goes to, newest first",
)
async def list_suppressions(
    ctx: NewsletterManage,
    q: Annotated[str | None, Query(max_length=254)] = None,
) -> list[SuppressionOut]:
    return await campaigns.list_suppressions(ctx.db, q)


@admin.post(
    "/suppressions",
    tags=_CAMPAIGNS,
    responses=ERRORS,
    status_code=status.HTTP_201_CREATED,
    summary="Stop marketing email to an address",
)
async def add_suppression(body: SuppressionIn, ctx: NewsletterManage) -> list[SuppressionOut]:
    return await campaigns.add_suppression(ctx, body)


@admin.delete(
    "/suppressions/{suppression_id}",
    tags=_CAMPAIGNS,
    responses=ERRORS,
    status_code=_NO_CONTENT,
    response_class=Response,
    summary="Allow marketing email to an address again",
)
async def remove_suppression(
    suppression_id: Annotated[uuid.UUID, Path()], ctx: NewsletterManage
) -> Response:
    await campaigns.remove_suppression(ctx, suppression_id)
    return Response(status_code=_NO_CONTENT)


# ---------------------------------------------------------------- storefront


@storefront.get(
    "/storefront",
    tags=_PUBLIC,
    responses=_PUBLIC_ERRORS,
    summary="Announcement bar and homepage sections",
)
async def storefront_content(db: Db, resources: Res) -> StorefrontContent:
    return await public.storefront_content(db, resources)


@storefront.get(
    "/collections/{slug}",
    tags=_PUBLIC,
    responses=_PUBLIC_ERRORS,
    summary="A published collection and its visible products",
)
async def collection_page(slug: Annotated[Slug, Path()], db: Db, resources: Res) -> CollectionPage:
    return await public.collection_page(db, resources, slug)


@newsletter_router.post(
    "/subscribe",
    tags=_PUBLIC,
    responses=_PUBLIC_ERRORS,
    status_code=status.HTTP_202_ACCEPTED,
    response_class=Response,
    summary="Ask for a confirmation email (the same answer whatever the address's state)",
)
async def subscribe(body: SubscribeRequest, db: Db, resources: Res, meta: Meta) -> Response:
    await newsletter.subscribe(db, resources, meta, body)
    return Response(status_code=status.HTTP_202_ACCEPTED)


@newsletter_router.post(
    "/confirm",
    tags=_PUBLIC,
    responses=_PUBLIC_ERRORS,
    status_code=_NO_CONTENT,
    summary="Confirm a subscription with the emailed link's token",
)
async def confirm(body: NewsletterToken, db: Db, resources: Res, meta: Meta) -> Response:
    await newsletter.confirm(db, resources, meta, body.token)
    return Response(status_code=_NO_CONTENT)


@newsletter_router.post(
    "/unsubscribe",
    tags=_PUBLIC,
    responses=_PUBLIC_ERRORS,
    status_code=_NO_CONTENT,
    summary="Unsubscribe with the emailed link's token",
)
async def unsubscribe(body: NewsletterToken, db: Db, resources: Res, meta: Meta) -> Response:
    await newsletter.unsubscribe(db, resources, meta, body.token)
    return Response(status_code=_NO_CONTENT)
