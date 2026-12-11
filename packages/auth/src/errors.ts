/** API error body for handled failures (see commerce_api.errors.ErrorResponse). */
export interface ApiErrorBody {
  readonly code: string;
  readonly detail: string;
}

export function isApiErrorBody(value: unknown): value is ApiErrorBody {
  return (
    typeof value === "object" &&
    value !== null &&
    "code" in value &&
    "detail" in value &&
    typeof value.code === "string" &&
    typeof value.detail === "string"
  );
}

const FALLBACK = "Something went wrong. Please try again.";

/** The API's messages are written for end users; anything else gets a generic message. */
export function errorMessage(error: unknown): string {
  return isApiErrorBody(error) ? error.detail : FALLBACK;
}

export function errorCode(error: unknown): string | undefined {
  return isApiErrorBody(error) ? error.code : undefined;
}
