/**
 * Orders from this amount (after discounts) ship free. It mirrors the API's
 * `shipping.domestic.free_over_minor` setting, which is what checkout actually charges by:
 * change both together.
 */
export const FREE_DELIVERY_OVER_MINOR = 49_900;
