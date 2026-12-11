# 0006 — ZAP baseline gate exceptions

ZAP rules ZAP rates WARN are escalated to **FAIL** (`.zap/web.conf`, `.zap/admin.conf`).
Explicit exceptions, all reported as INFO so they stay visible:

| Rule                     | App        | Why                                                                                                                                                                                      | Removed when    |
| ------------------------ | ---------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------- |
| 10038 CSP header not set | web, admin | Next.js inline bootstrap scripts need a per-request nonce; a CSP without nonces would need `unsafe-inline`. The nonce CSP (proxy.ts) is scoped to CP-11 with its ISR/caching trade-offs. | CP-11           |
| 90004 COEP               | web        | `Cross-Origin-Embedder-Policy` would block the Razorpay checkout iframe/script (CP-7). CORP and COOP are set.                                                                            | Re-test at CP-7 |
| 10049, 10109             | web, admin | Informational detections (cacheability, SPA detection), not vulnerabilities.                                                                                                             | n/a             |

The admin portal sends `COEP: credentialless`, `CORP: same-origin`, `COOP: same-origin`.
