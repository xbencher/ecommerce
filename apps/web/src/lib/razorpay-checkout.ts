/**
 * Razorpay Checkout (the payment sheet), loaded only when a shopper pays, never with the page.
 * It takes card, UPI and netbanking details in Razorpay's own frame, so they never reach us;
 * what it hands back is checked by the API with Razorpay before an order is marked paid.
 */

const SCRIPT = "https://checkout.razorpay.com/v1/checkout.js";

export interface RazorpayOptions {
  readonly key: string;
  readonly amount: number;
  readonly currency: string;
  readonly name: string;
  readonly description: string;
  readonly order_id: string;
  readonly prefill: { readonly name: string; readonly email: string; readonly contact: string };
  readonly theme: { readonly color: string };
  /** The browser's word only: passed on unread for the API to verify. */
  readonly handler: (response: unknown) => void;
  readonly modal: { readonly ondismiss: () => void; readonly confirm_close: boolean };
}

interface RazorpayInstance {
  open(): void;
}

type RazorpayConstructor = new (options: RazorpayOptions) => RazorpayInstance;

declare global {
  interface Window {
    Razorpay?: RazorpayConstructor;
  }
}

let loading: Promise<RazorpayConstructor> | null = null;

export function loadRazorpay(): Promise<RazorpayConstructor> {
  const ready = window.Razorpay;
  if (ready !== undefined) return Promise.resolve(ready);
  loading ??= new Promise<RazorpayConstructor>((resolve, reject) => {
    const script = document.createElement("script");
    script.src = SCRIPT;
    script.async = true;
    script.onload = () => {
      const loaded = window.Razorpay;
      if (loaded === undefined) reject(new Error("Razorpay Checkout did not load"));
      else resolve(loaded);
    };
    script.onerror = () => {
      loading = null;
      script.remove();
      reject(new Error("Razorpay Checkout could not be reached"));
    };
    document.head.append(script);
  });
  return loading;
}

export interface PaymentSheet {
  readonly key_id: string;
  readonly amount_minor: number;
  readonly currency: string;
  readonly name: string;
  readonly description: string;
  readonly provider_order_id: string;
  readonly prefill_name: string;
  readonly prefill_email: string;
  readonly prefill_contact: string;
}

/**
 * Opens the payment sheet for an order's payment session. False when Checkout could not be
 * loaded (offline, or blocked by an extension).
 */
export async function openPaymentSheet(
  payment: PaymentSheet,
  on: { readonly paid: (response: unknown) => void; readonly dismissed: () => void },
): Promise<boolean> {
  const Razorpay = await loadRazorpay().catch(() => null);
  if (Razorpay === null) return false;
  new Razorpay({
    key: payment.key_id,
    amount: payment.amount_minor,
    currency: payment.currency,
    name: payment.name,
    description: payment.description,
    order_id: payment.provider_order_id,
    prefill: {
      name: payment.prefill_name,
      email: payment.prefill_email,
      contact: payment.prefill_contact,
    },
    theme: { color: "#1A1A1A" },
    modal: { confirm_close: true, ondismiss: on.dismissed },
    handler: on.paid,
  }).open();
  return true;
}
