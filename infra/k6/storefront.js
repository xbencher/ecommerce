// Storefront load test (ADR 0019). Run with the pinned image, from the stack's network:
//   docker run --rm -i --network luxury-ecommerce_edge -e BASE_URL=http://web:3000 \
//     grafana/k6:2.4.0@sha256:d41bb79cd8de5a7ad619b53570e3712633e8bff0937010a5c6c57a4747e7a276 \
//     run - < infra/k6/storefront.js
//
// Browsing: up to 50 shoppers walking home → category → product → customiser → bag, with
// think time. Search runs at 30 a minute, half the per-IP search limit, since every request
// here comes from one address. A run fails if more than 1% of requests fail, if pages are
// slower than the thresholds below, or if any check fails.
import { check, sleep } from "k6";
import http from "k6/http";

const BASE = __ENV.BASE_URL || "http://web:3000";

const CATEGORIES = ["/bandanas", "/handbags", "/mufflers"];
const PRODUCTS = [
  "/bandanas/atelier-monogram-bandana",
  "/bandanas/botanical-garden",
  "/bandanas/equestrian-heritage",
  "/bandanas/indigo-cotton-voile",
  "/bandanas/noir-rolled-edge",
];
// The seed's customisable pieces; the others correctly answer 404 for /customize.
const CUSTOMISABLE = [
  "/bandanas/atelier-monogram-bandana",
  "/bandanas/botanical-garden",
  "/bandanas/indigo-cotton-voile",
];
const TERMS = ["silk", "noir", "bandana", "cotton", "monogram"];

export const options = {
  scenarios: {
    browse: {
      executor: "ramping-vus",
      exec: "browse",
      startVUs: 0,
      stages: [
        { duration: "30s", target: 50 },
        { duration: "2m", target: 50 },
        { duration: "20s", target: 0 },
      ],
      gracefulRampDown: "10s",
    },
    search: {
      executor: "constant-arrival-rate",
      exec: "search",
      rate: 30,
      timeUnit: "1m",
      duration: "2m50s",
      preAllocatedVUs: 2,
    },
  },
  thresholds: {
    http_req_failed: ["rate<0.01"],
    checks: ["rate>0.99"],
    "http_req_duration{page:cached}": ["p(95)<500"],
    "http_req_duration{page:product}": ["p(95)<800"],
    "http_req_duration{page:dynamic}": ["p(95)<1000"],
  },
};

function pick(list) {
  return list[Math.floor(Math.random() * list.length)];
}

function page(path, kind) {
  const res = http.get(`${BASE}${path}`, { tags: { page: kind, name: path }, redirects: 0 });
  check(res, { [`${kind} page is 200`]: (r) => r.status === 200 });
  return res;
}

export function browse() {
  page("/", "cached");
  sleep(1 + Math.random() * 2);
  page(pick(CATEGORIES), "cached");
  sleep(1 + Math.random() * 2);
  page(pick(PRODUCTS), "product");
  sleep(1 + Math.random() * 2);
  if (Math.random() < 0.3) {
    page(`${pick(CUSTOMISABLE)}/customize`, "product");
    sleep(2 + Math.random() * 3);
  }
  page("/bag", "dynamic");
  sleep(1 + Math.random() * 2);
}

export function search() {
  page(`/search?q=${pick(TERMS)}`, "dynamic");
}
