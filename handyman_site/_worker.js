// Permanently retire legacy FLUXIXO AliExpress URLs, old sitemaps, and feeds with HTTP 410 Gone
// so search engines de-index the previous business cleanly instead of treating redirects as soft 404s.

const RETIRED_EXACT = new Set([
  "/products",
  "/product",
  "/catalog",
  "/categories",
  "/journal",
  "/about",
  "/deals",
  "/en",
  "/ru",
  "/es",
  "/fr",
  "/pt",
  "/he/rss.xml",
  "/sitemap-index.xml",
  "/sitemap_index.xml",
  "/sitemap-ru.xml",
  "/sitemap-en.xml",
  "/sitemap-es.xml",
  "/sitemap-fr.xml",
  "/sitemap-pt.xml",
  "/sitemap-he.xml",
  "/rss.xml",
  "/llms.txt",
  "/drop-status.json",
  "/social-feed.json",
  "/telegram-digest.json",
  "/editor",
  "/editor/",
  "/editor.html",
  "/app.webmanifest",
  "/app-en.webmanifest",
  "/app-es.webmanifest",
  "/app-fr.webmanifest",
  "/app-he.webmanifest",
  "/app-pt.webmanifest",
  "/app-ru.webmanifest",
]);

const RETIRED_PREFIXES = [
  "/products/",
  "/product/",
  "/catalog/",
  "/categories/",
  "/journal/",
  "/about/",
  "/deals/",
  "/en/",
  "/ru/",
  "/es/",
  "/fr/",
  "/pt/",
  "/he/products/",
  "/he/categories/",
  "/he/journal/",
  "/he/about/",
  "/js/",
  "/css/",
  "/assets/featured/",
  "/assets/fonts/",
  "/assets/images/",
  "/assets/img/",
  "/assets/journal/",
  "/assets/originals/",
  "/assets/pinterest/",
  "/assets/thumbs/",
];

function isRetiredPath(pathname) {
  if (RETIRED_EXACT.has(pathname)) return true;
  return RETIRED_PREFIXES.some((prefix) => pathname.startsWith(prefix));
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    if (url.hostname.includes("pages.dev")) {
      return new Response(null, {
        status: 301,
        headers: {
          Location: "https://www.fluxixo.shop/",
          "X-Robots-Tag": "noindex, nofollow",
          "Cache-Control": "public, max-age=3600",
        },
      });
    }

    if (isRetiredPath(url.pathname)) {
      const body =
        request.method === "HEAD"
          ? null
          : "410 Gone — This legacy page has been permanently removed. Visit https://www.fluxixo.shop/ for Bul BaMakom handyman services.\n";
      return new Response(body, {
        status: 410,
        statusText: "Gone",
        headers: {
          "Content-Type": "text/plain; charset=utf-8",
          "Cache-Control": "public, max-age=3600",
          "X-Robots-Tag": "noindex, nofollow",
          "X-Content-Type-Options": "nosniff",
          "X-Frame-Options": "DENY",
          "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
          "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
        },
      });
    }

    return env.ASSETS.fetch(request);
  },
};
