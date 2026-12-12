import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("./actions.ts", () => ({
  resetPassword: vi.fn(),
  verifyEmail: vi.fn(),
}));

const { ResetForm } = await import("./reset-password/reset-form.tsx");
const { VerifyEmail } = await import("./verify-email/verify-email.tsx");

// The token lives in the URL fragment, which the server never sees: the first render must not
// tell someone holding a good link that it has expired.
describe("emailed account links before the fragment is read", () => {
  it("shows the confirm step with its button disabled", () => {
    const html = renderToStaticMarkup(<VerifyEmail csrf="c" />);
    expect(html).toContain("Press the button to confirm");
    expect(html).not.toContain("expired");
    expect(html).toMatch(/<button[^>]*disabled/);
  });

  it("shows the reset form with saving disabled", () => {
    const html = renderToStaticMarkup(<ResetForm csrf="c" />);
    expect(html).toContain("New password");
    expect(html).not.toContain("Ask for a new link");
    expect(html).toMatch(/<button[^>]*disabled/);
  });
});
