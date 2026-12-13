# Cloudflare: tunnel, WAF, cache, Access

How production sits behind Cloudflare. The hostnames below are examples: replace
`shop.example.com`, `admin.example.com` and `media.example.com` with yours, and keep `SITE_URL`,
`ADMIN_URL` and `MEDIA_PUBLIC_BASE_URL` in the env file in step with them. Decisions are in
ADR 0004 (topology), ADR 0010 (client IP, Turnstile) and ADR 0019 (CSP, tunnel, budget).

## 1. Topology

```
shopper ──TLS──▶ Cloudflare edge ──Tunnel (outbound from the host)──▶ cloudflared ─▶ web:3000
staff   ──TLS──▶ Cloudflare Access ─▶ edge ──Tunnel──────────────────▶ cloudflared ─▶ admin:3001
                                                       web, admin ──▶ api:8000 (internal network only)
```

- The host publishes **no ports**. `cloudflared` (in `infra/docker-compose.prod.yml`) dials
  out to Cloudflare. It shares the `tunnel` network with web and admin only, so it can't reach
  the API, the database or Redis.
- The API, Postgres, Redis and ClamAV are never routed to the internet.
- Product images are served from R2 on `media.example.com`, not through the tunnel.

## 2. Create the tunnel

1. Zero Trust → Networks → Tunnels → **Create a tunnel** → Cloudflared. Name it after the
   environment, for example `prod`.
2. Copy the token into the host env file as `CLOUDFLARE_TUNNEL_TOKEN`. It's a credential: it
   lives only in the host secret store, never in the repository.
3. Under **Public hostnames**, add, in this order:

   | Hostname            | Service             |
   | ------------------- | ------------------- |
   | `shop.example.com`  | `http://web:3000`   |
   | `admin.example.com` | `http://admin:3001` |

   Leave the catch-all rule as `http_status:404`. Don't add a hostname for the API.

4. Start it with the stack:
   `docker compose -f infra/docker-compose.yml -f infra/docker-compose.prod.yml --env-file /etc/<brand>/env up -d`.
   Healthy means `docker compose ps cloudflared` shows `healthy` and the tunnel shows
   **Healthy** in the dashboard.

**Authenticated Origin Pulls are not needed with a tunnel.** They prove to a public origin that
a request came from Cloudflare. Here the origin has no public listener at all, and only the
tunnel, authenticated by its token, can reach web and admin. If you ever expose an origin
directly instead (not recommended), you must:

- turn on per-hostname Authenticated Origin Pulls with your own certificate;
- make the origin's TLS terminator require that client certificate;
- set SSL/TLS mode to **Full (strict)**.

## 3. SSL/TLS and edge settings (zone level)

- SSL/TLS mode: **Full (strict)**. With a tunnel it is unused, but it stops a weaker setting
  being picked if a DNS record is ever pointed elsewhere.
- **Always Use HTTPS**: on.
- **Minimum TLS version**: 1.2. **TLS 1.3**: on.
- **HSTS** at the edge: leave off. The apps already send
  `Strict-Transport-Security: max-age=63072000; includeSubDomains; preload` in production.
  Submit the apex domain to the HSTS preload list only once every subdomain serves HTTPS.
- **Automatic HTTPS Rewrites**: on. **Rocket Loader**, **Mirage** and **Email Obfuscation**:
  **off**. They rewrite or inject scripts, which the CSP and subresource integrity (SRI) checks
  refuse, and that breaks pages.
- **Browser Integrity Check**: on. **Bot Fight Mode**: off, because it challenges Razorpay's
  webhook calls. Use the WAF rules below instead.

## 4. WAF

Turn on the **Cloudflare Managed Ruleset** and the **OWASP Core Ruleset** (paranoia level 1,
action Block, anomaly threshold Medium). Skip both rulesets for the webhook path only, using
rule 1 below. The webhook body is signed and the API verifies the signature, so a false
positive there would lose payments.

Custom rules, in order:

| #   | Name                    | Expression                                                                                                                | Action                                    |
| --- | ----------------------- | ------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------- |
| 1   | Razorpay webhook        | `http.host eq "shop.example.com" and http.request.uri.path eq "/api/webhooks/razorpay" and http.request.method eq "POST"` | Skip: managed rules, Super Bot Fight Mode |
| 2   | Webhook: POST only      | `http.request.uri.path eq "/api/webhooks/razorpay" and http.request.method ne "POST"`                                     | Block                                     |
| 3   | Internal endpoints      | `http.request.uri.path in {"/api/health" "/api/revalidate"}`                                                              | Block                                     |
| 4   | Admin only via its host | `http.host ne "admin.example.com" and starts_with(http.request.uri.path, "/admin")`                                       | Block                                     |
| 5   | Methods                 | `not http.request.method in {"GET" "HEAD" "POST" "PUT" "PATCH" "DELETE" "OPTIONS"}`                                       | Block                                     |
| 6   | Countries (optional)    | `not ip.src.country in {"IN"} and http.host eq "admin.example.com"`                                                       | Block                                     |

- Rule 3: health checks run inside the stack, and revalidation is called by the API over the
  internal network. Neither has any reason to arrive from the internet.
- Rule 6 is optional: keep it only if all staff work from India. Access (section 6) is the real
  gate for the admin.

Rate limiting rules sit in front of the API's own per-IP limits. They take the load off the
origin; the API still enforces its limits.

| Name       | Match                                                                                                                                 | Rate               | Action            |
| ---------- | ------------------------------------------------------------------------------------------------------------------------------------- | ------------------ | ----------------- |
| Sign-in    | `http.host eq "shop.example.com" and http.request.uri.path in {"/account/login" "/account/signup"} and http.request.method eq "POST"` | 20 / 1 min per IP  | Block 10 min      |
| Checkout   | `http.request.uri.path eq "/checkout" and http.request.method eq "POST"`                                                              | 20 / 1 min per IP  | Block 10 min      |
| Search     | `http.request.uri.path eq "/search"`                                                                                                  | 60 / 1 min per IP  | Managed Challenge |
| Uploads    | `starts_with(http.request.uri.path, "/api/customization/uploads")`                                                                    | 30 / 10 min per IP | Block 10 min      |
| Everything | `http.host eq "shop.example.com"`                                                                                                     | 600 / 1 min per IP | Managed Challenge |

Server actions post to the page's own path, which is why sign-in and checkout match on
`POST` to those paths.

## 5. Cache rules

HTML is never cached at the edge. Every storefront page carries per-shopper parts (the bag
count, the signed-in state), so Next sends `Cache-Control: private, no-store`. The fast part,
the prerendered shell and cached catalog data, is cached inside the web app itself (ADR 0012).
Cache only what is the same for everyone:

| #   | Name              | Expression                                                                                    | Setting                                                                    |
| --- | ----------------- | --------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------- |
| 1   | Build assets      | `starts_with(http.request.uri.path, "/_next/static/")`                                        | Eligible for cache; respect origin (`public, max-age=31536000, immutable`) |
| 2   | Sitemaps          | `http.request.uri.path eq "/sitemap.xml" or starts_with(http.request.uri.path, "/sitemaps/")` | Eligible for cache; respect origin (`s-maxage=3600`)                       |
| 3   | Media (R2 domain) | `http.host eq "media.example.com"`                                                            | Eligible for cache; edge TTL 30 days; browser TTL 1 day                    |
| 4   | Admin             | `http.host eq "admin.example.com"`                                                            | Bypass cache                                                               |
| 5   | Everything else   | `http.host eq "shop.example.com"`                                                             | Bypass cache                                                               |

- Every upload gets a new unique key (UUIDv7) and objects are never overwritten, so a long
  edge TTL is safe: a replaced image has a new URL.
- With `IMAGE_CDN=cloudflare`, resized images come from Cloudflare Images transformations on
  the media domain. Enable **Transformations** for the zone and allow only the media domain as
  a source.
- Never set "Cache Everything" on the storefront host. It would serve one shopper's bag count
  and sign-in state to the next.

## 6. Cloudflare Access for the admin

1. Zero Trust → Access → Applications → **Add an application** → Self-hosted, domain
   `admin.example.com`, path empty (the whole host).
2. Policy **Staff**: Allow; Include: the email addresses of current staff, or an identity
   provider group. Require: a hardware-key or TOTP login at the identity provider.
3. Session duration: **8 hours**. Turn on **Binding cookie** and **HTTP-only**. Same-site:
   Lax.
4. The admin still asks for its own password and authenticator code (ADR 0010). Access is the
   outer door, not a replacement.
5. Optional: put the office's egress range in `ADMIN_IP_ALLOWLIST`. The API then refuses admin
   calls from other addresses, even with a valid Access session.

When staff leave, remove them from the Access policy **and** deactivate their admin account.
Doing only one of the two leaves a way in.

## 7. Client IP and headers

- Cloudflare sets `CF-Connecting-IP` on every request through the tunnel. The web and admin
  apps forward it to the API as `X-Forwarded-For`. The API trusts that header only from the
  web and admin container addresses (`FORWARDED_ALLOW_IPS`, ADR 0010).
- Nothing reaches web or admin except through the tunnel, so a client can't forge
  `CF-Connecting-IP`: Cloudflare overwrites it at the edge.
- The CSP allows `challenges.cloudflare.com` (Turnstile) on every page, and Razorpay's origins
  only on `/checkout` and `/orders/*` (ADR 0019). If you add a Cloudflare feature that injects
  a script (Web Analytics auto-injection, Zaraz, Rocket Loader), the CSP will block it. Add its
  origin in `packages/auth/src/csp.ts` deliberately, with a test, rather than loosening the
  policy.

## 8. Checks after any change

```sh
curl -sI https://shop.example.com/ | grep -iE 'cf-cache-status|cache-control|content-security'
curl -sI https://shop.example.com/_next/static/chunks/<any>.js | grep -i cf-cache-status  # HIT after the second request
curl -s -o /dev/null -w '%{http_code}\n' https://shop.example.com/api/health              # 403 (WAF rule 3)
curl -s -o /dev/null -w '%{http_code}\n' https://admin.example.com/                       # 302 to the Access login
```

The HTML response must show `cf-cache-status: DYNAMIC` (or `BYPASS`), never `HIT`.
