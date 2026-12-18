"""Sync Google Search Console, Bing Webmaster, IndexNow, and Yandex Webmaster for www.fluxixo.shop (Bul BaMakom)."""
from __future__ import annotations

import argparse
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ORIGIN = "https://www.fluxixo.shop"
SITEMAP_URL = f"{ORIGIN}/sitemap.xml"
INDEXNOW_KEY = "ededa82eb5716fb9ef71632b519559cb"


class ApiError(Exception):
    """HTTP or API error raised by search engine endpoints."""


def http(method: str, url: str, *, headers: dict | None = None, body: dict | None = None, timeout: int = 40) -> dict:
    data = None
    req_headers = {"User-Agent": "bulbamakom-seo-sync/1.0", "Accept": "application/json", **(headers or {})}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        req_headers["Content-Type"] = "application/json; charset=utf-8"
    last = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                text = resp.read().decode("utf-8", "replace")
                return json.loads(text) if text.strip() else {}
        except urllib.error.HTTPError as err:
            detail = err.read().decode("utf-8", "replace")[:400]
            if err.code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(2 * (attempt + 1))
                last = ApiError(f"HTTP {err.code}: {detail}")
                continue
            raise ApiError(f"HTTP {err.code}: {detail}") from None
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as err:
            last = ApiError(f"{type(err).__name__}: {err}")
            time.sleep(2 * (attempt + 1))
    raise last  # type: ignore[misc]


def sync_google_search_console(secret_json: str) -> dict:
    from google.auth.transport.requests import Request
    from google.oauth2 import service_account

    info = json.loads(secret_json)
    creds = service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/webmasters"]
    )
    creds.refresh(Request())
    auth = {"Authorization": f"Bearer {creds.token}"}

    sites = http("GET", "https://www.googleapis.com/webmasters/v3/sites", headers=auth).get("siteEntry", [])
    matching = [
        s["siteUrl"]
        for s in sites
        if s.get("permissionLevel") != "siteUnverifiedUser" and "fluxixo.shop" in (s.get("siteUrl") or "")
    ]
    if not matching:
        return {"ok": False, "error": f"No verified fluxixo.shop properties for {info.get('client_email')}"}

    today = datetime.now(timezone.utc).date()
    end = today - timedelta(days=2)
    start = end - timedelta(days=27)

    results = []
    for prop in matching:
        enc_prop = urllib.parse.quote(prop, safe="")
        before = http("GET", f"https://www.googleapis.com/webmasters/v3/sites/{enc_prop}/sitemaps", headers=auth).get(
            "sitemap", []
        )
        deleted = []
        delete_errors = []
        for sm in before:
            path = sm.get("path") or ""
            if path and path != SITEMAP_URL:
                try:
                    http(
                        "DELETE",
                        f"https://www.googleapis.com/webmasters/v3/sites/{enc_prop}/sitemaps/{urllib.parse.quote(path, safe='')}",
                        headers=auth,
                    )
                    deleted.append(path)
                except ApiError as err:
                    delete_errors.append(f"{path}: {err}")

        submitted = False
        submit_error = None
        try:
            http(
                "PUT",
                f"https://www.googleapis.com/webmasters/v3/sites/{enc_prop}/sitemaps/{urllib.parse.quote(SITEMAP_URL, safe='')}",
                headers=auth,
            )
            submitted = True
        except ApiError as err:
            submit_error = str(err)

        after = http("GET", f"https://www.googleapis.com/webmasters/v3/sites/{enc_prop}/sitemaps", headers=auth).get(
            "sitemap", []
        )

        inspect = {}
        try:
            res = http(
                "POST",
                "https://searchconsole.googleapis.com/v1/urlInspection/index:inspect",
                headers=auth,
                body={"inspectionUrl": f"{ORIGIN}/", "siteUrl": prop},
            ).get("inspectionResult", {})
            idx = res.get("indexStatusResult", {})
            inspect = {
                "verdict": idx.get("verdict"),
                "coverageState": idx.get("coverageState"),
                "indexingState": idx.get("indexingState"),
                "pageFetchState": idx.get("pageFetchState"),
                "robotsTxtState": idx.get("robotsTxtState"),
                "lastCrawlTime": idx.get("lastCrawlTime"),
                "googleCanonical": idx.get("googleCanonical"),
                "userCanonical": idx.get("userCanonical"),
            }
        except ApiError as err:
            inspect = {"error": str(err)}

        top_pages = []
        try:
            rows = http(
                "POST",
                f"https://www.googleapis.com/webmasters/v3/sites/{enc_prop}/searchAnalytics/query",
                headers=auth,
                body={
                    "startDate": start.isoformat(),
                    "endDate": end.isoformat(),
                    "dimensions": ["page"],
                    "rowLimit": 15,
                    "dataState": "all",
                },
            ).get("rows", [])
            top_pages = [
                {
                    "page": r["keys"][0],
                    "clicks": r.get("clicks", 0),
                    "impressions": r.get("impressions", 0),
                    "position": round(r.get("position", 0), 1),
                }
                for r in rows
            ]
        except ApiError:
            pass

        results.append(
            {
                "property": prop,
                "deleted_sitemaps": deleted,
                "delete_errors": delete_errors,
                "sitemap_submitted": submitted,
                "submit_error": submit_error,
                "current_sitemaps": [
                    {
                        "path": s.get("path"),
                        "lastSubmitted": s.get("lastSubmitted"),
                        "lastDownloaded": s.get("lastDownloaded"),
                        "errors": s.get("errors"),
                        "warnings": s.get("warnings"),
                        "isPending": s.get("isPending"),
                    }
                    for s in after
                ],
                "homepage_inspection": inspect,
                "top_pages_28d": top_pages,
            }
        )

    return {"ok": True, "properties": results}


def sync_bing_and_indexnow(api_key: str) -> dict:
    out: dict = {"sitemap_submitted": False, "url_submitted": False, "indexnow": {}}
    if api_key:
        q = urllib.parse.quote
        try:
            http(
                "POST",
                f"https://ssl.bing.com/webmaster/api.svc/json/SubmitFeed?apikey={q(api_key)}",
                body={"siteUrl": ORIGIN, "feedUrl": SITEMAP_URL},
            )
            out["sitemap_submitted"] = True
        except ApiError as err:
            out["sitemap_error"] = str(err)
        try:
            http(
                "POST",
                f"https://ssl.bing.com/webmaster/api.svc/json/SubmitUrlBatch?apikey={q(api_key)}",
                body={"siteUrl": f"{ORIGIN}/", "urlList": [f"{ORIGIN}/"]},
            )
            out["url_submitted"] = True
        except ApiError as err:
            out["url_error"] = str(err)

    payload = {
        "host": "www.fluxixo.shop",
        "key": INDEXNOW_KEY,
        "keyLocation": f"{ORIGIN}/{INDEXNOW_KEY}.txt",
        "urlList": [f"{ORIGIN}/"],
    }
    for name, endpoint in (("indexnow_org", "https://api.indexnow.org/indexnow"), ("bing_indexnow", "https://www.bing.com/indexnow")):
        try:
            http("POST", endpoint, body=payload)
            out["indexnow"][name] = "ok"
        except ApiError as err:
            out["indexnow"][name] = str(err)
    return out


def sync_yandex(token: str) -> dict:
    if not token:
        return {"skipped": "no token"}
    auth = {"Authorization": f"OAuth {token}"}
    api = "https://api.webmaster.yandex.net/v4"
    user = http("GET", f"{api}/user", headers=auth)["user_id"]
    hosts = http("GET", f"{api}/user/{user}/hosts", headers=auth).get("hosts", [])
    host = next((h["host_id"] for h in hosts if "www.fluxixo.shop" in h.get("host_id", "")), None)
    if not host:
        return {"ok": False, "error": "www.fluxixo.shop not found in Yandex Webmaster"}
    base = f"{api}/user/{user}/hosts/{urllib.parse.quote(host, safe='')}"
    res: dict = {"host": host, "added": False, "recrawl": False, "deleted": []}
    try:
        added_list = http("GET", f"{base}/user-added-sitemaps", headers=auth).get("sitemaps", [])
        for sm in added_list:
            sm_url = sm.get("sitemap_url")
            sm_id = sm.get("sitemap_id")
            if sm_url and sm_url != SITEMAP_URL and sm_id:
                try:
                    http("DELETE", f"{base}/user-added-sitemaps/{urllib.parse.quote(str(sm_id), safe='')}", headers=auth)
                    res["deleted"].append(sm_url)
                except ApiError:
                    pass
        if not any(sm.get("sitemap_url") == SITEMAP_URL for sm in added_list):
            http("POST", f"{base}/user-added-sitemaps", headers=auth, body={"url": SITEMAP_URL})
            res["added"] = True
    except ApiError as err:
        res["sitemap_error"] = str(err)
    try:
        http("POST", f"{base}/recrawl/queue", headers=auth, body={"url": f"{ORIGIN}/"})
        res["recrawl"] = True
    except ApiError as err:
        res["recrawl_error"] = str(err)
    return res


def format_summary(gsc: dict, bing: dict, yandex: dict) -> str:
    lines = ["## Search Console & Search Engines Sync (Bul BaMakom)", ""]
    if gsc.get("ok"):
        for prop in gsc["properties"]:
            lines.append(f"### Google Search Console: `{prop['property']}`")
            lines.append(f"- Submitted `sitemap.xml`: **{prop['sitemap_submitted']}** {prop.get('submit_error') or ''}")
            lines.append(f"- Deleted old sitemaps ({len(prop['deleted_sitemaps'])}): {', '.join(prop['deleted_sitemaps']) or 'none'}")
            if prop["delete_errors"]:
                lines.append(f"- Delete warnings: {'; '.join(prop['delete_errors'])}")
            lines.append("- Active sitemaps in GSC:")
            for sm in prop["current_sitemaps"]:
                lines.append(
                    f"  - `{sm['path']}` (errors: {sm['errors']}, warnings: {sm['warnings']}, "
                    f"lastSubmitted: {sm['lastSubmitted']}, lastDownloaded: {sm['lastDownloaded']})"
                )
            insp = prop["homepage_inspection"]
            lines.append(f"- Homepage URL Inspection (`{ORIGIN}/`): `{json.dumps(insp, ensure_ascii=False)}`")
            if prop["top_pages_28d"]:
                lines.append("- Top pages in Google (last 28d):")
                for r in prop["top_pages_28d"][:10]:
                    lines.append(f"  - `{r['page']}` — {r['clicks']} clicks / {r['impressions']} impr (pos {r['position']})")
            lines.append("")
    else:
        lines.append(f"### Google Search Console error: {gsc.get('error')}")
        lines.append("")

    lines.append("### Bing & IndexNow")
    lines.append(f"- `{json.dumps(bing, ensure_ascii=False)}`")
    lines.append("")
    lines.append("### Yandex Webmaster")
    lines.append(f"- `{json.dumps(yandex, ensure_ascii=False)}`")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--summary", help="Path to GITHUB_STEP_SUMMARY")
    args = parser.parse_args()

    gsc_secret = (os.environ.get("GSC_SERVICE_ACCOUNT_JSON") or "").strip()
    bing_key = (os.environ.get("BING_WEBMASTER_API_KEY") or "").strip()
    yandex_token = (os.environ.get("YANDEX_WEBMASTER_TOKEN") or "").strip()

    gsc_res = sync_google_search_console(gsc_secret) if gsc_secret else {"ok": False, "error": "GSC_SERVICE_ACCOUNT_JSON not set"}
    bing_res = sync_bing_and_indexnow(bing_key)
    yandex_res = sync_yandex(yandex_token)

    summary = format_summary(gsc_res, bing_res, yandex_res)
    print(summary)
    if args.summary:
        with open(args.summary, "a", encoding="utf-8") as f:
            f.write(summary)

    if not gsc_res.get("ok"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
