"""Publish clean editorial product & guide cards to WordPress.com via REST API v1.1."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from html import escape as _html_escape
import json
import os
from pathlib import Path
import sys
import urllib.error
import urllib.parse
import urllib.request

TOOLS_DIR = Path(__file__).resolve().parent
SITE_DIR = TOOLS_DIR.parent
DIST_DIR = SITE_DIR / 'dist'
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))
if str(SITE_DIR / 'redesign') not in sys.path:
    sys.path.insert(0, str(SITE_DIR / 'redesign'))

import dpapi_store  # noqa: E402
import rss_feeds  # noqa: E402
import tumblr_autopost  # noqa: E402

CREDENTIAL_FILENAME = 'wpcom-oauth.dpapi'
STATE_FILE = TOOLS_DIR / 'wpcom-posted.json'
TOKEN_ENDPOINT = 'https://public-api.wordpress.com/oauth2/token'
POST_ENDPOINT_TEMPLATE = 'https://public-api.wordpress.com/rest/v1.1/sites/{site}/posts/new'
MEDIA_ENDPOINT_TEMPLATE = 'https://public-api.wordpress.com/rest/v1.1/sites/{site}/media/new'
FORBIDDEN_AFFILIATE_HOST = 's.click.aliexpress.com'


def load_credentials() -> dict[str, str] | None:
    """Load WordPress.com credentials from env vars or Windows DPAPI store."""
    env_site = os.environ.get('WPCOM_SITE', '').strip()
    env_token = os.environ.get('WPCOM_ACCESS_TOKEN', '').strip()
    if env_site and env_token:
        return {
            'site': env_site,
            'access_token': env_token,
            'blog_id': os.environ.get('WPCOM_BLOG_ID', '').strip(),
            'client_id': os.environ.get('WPCOM_CLIENT_ID', '').strip(),
        }

    raw = dpapi_store.load_credential(CREDENTIAL_FILENAME)
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
    except ValueError:
        return None
    creds = {
        'site': str(parsed.get('site', '')).strip(),
        'access_token': str(parsed.get('access_token', '')).strip(),
        'blog_id': str(parsed.get('blog_id', '')).strip(),
        'client_id': str(parsed.get('client_id', '')).strip(),
    }
    if not creds['site'] or not creds['access_token']:
        return None
    return creds


def save_credentials(
    *,
    site: str,
    access_token: str,
    blog_id: str | int = '',
    client_id: str | int = '',
) -> Path:
    """Encrypt and save WordPress.com OAuth2 credentials locally using Windows DPAPI."""
    payload = {
        'site': str(site).strip(),
        'access_token': str(access_token).strip(),
        'blog_id': str(blog_id).strip(),
        'client_id': str(client_id).strip(),
    }
    return dpapi_store.save_credential(CREDENTIAL_FILENAME, json.dumps(payload, indent=2) + '\n')


def exchange_oauth_code(
    *,
    client_id: str | int,
    client_secret: str,
    code: str,
    redirect_uri: str = 'https://www.fluxixo.shop/',
) -> dict:
    """Exchange a WordPress.com OAuth2 authorization code for an access token."""
    form = urllib.parse.urlencode({
        'client_id': str(client_id).strip(),
        'client_secret': client_secret.strip(),
        'code': code.strip(),
        'grant_type': 'authorization_code',
        'redirect_uri': redirect_uri,
    }).encode('utf-8')
    req = urllib.request.Request(
        TOKEN_ENDPOINT,
        data=form,
        headers={
            'Content-Type': 'application/x-www-form-urlencoded',
            'Accept': 'application/json',
            'User-Agent': 'FLUXIXO-Editorial-Publisher/1.0',
        },
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            return json.loads(resp.read().decode('utf-8'))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode('utf-8', errors='replace')[:400]
        raise RuntimeError(f'WordPress.com OAuth token HTTP {exc.code}: {err_body}') from exc


def _load_state(path: Path = STATE_FILE, default_site: str = '') -> dict:
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            if isinstance(data, dict) and isinstance(data.get('posted'), dict):
                return data
        except (OSError, ValueError):
            pass
    return {'site': default_site, 'posted': {}}


def _save_state(state: dict, path: Path = STATE_FILE) -> None:
    path.write_text(json.dumps(state, indent=2, ensure_ascii=False) + '\n', encoding='utf-8', newline='\n')


def build_post_payload(candidate: dict, *, featured_media_id: str | int | None = None) -> dict:
    """Convert a FLUXIXO candidate into a clean, affiliate-safe WordPress.com v1.1 post payload."""
    clean_base = candidate['source_url'].split('?', 1)[0]
    target_url = f'{clean_base}?utm_source=wordpress&utm_medium=organic'
    html_parts: list[str] = []
    if candidate.get('image_url'):
        html_parts.append(
            f'<figure><img src="{_html_escape(candidate["image_url"])}" alt="{_html_escape(candidate["title"])}" /></figure>'
        )
    if candidate.get('summary'):
        html_parts.append(f'<p>{_html_escape(candidate["summary"])}</p>')
    if candidate.get('detail'):
        html_parts.append(f'<p>{_html_escape(candidate["detail"])}</p>')
    html_parts.append(
        f'<p><a href="{_html_escape(target_url)}" rel="noopener">{_html_escape(candidate["cta"])}</a></p>'
    )
    html_parts.append(f'<p><em>{_html_escape(rss_feeds.AFFILIATE_NOTICE["en"])}</em></p>')

    category = 'Buying Guides' if candidate.get('kind') == 'guide' else 'Everyday Finds'
    payload: dict[str, object] = {
        'title': candidate['title'],
        'content': '\n'.join(html_parts),
        'status': 'publish',
        'categories': [category],
        'tags': candidate['tags'],
    }
    if featured_media_id is not None and str(featured_media_id).strip():
        payload['featured_image'] = str(featured_media_id).strip()

    serialized = json.dumps(payload, ensure_ascii=False)
    if FORBIDDEN_AFFILIATE_HOST in serialized:
        raise ValueError(f'Forbidden raw affiliate URL leaked into WordPress.com payload for {candidate["key"]}')
    return payload


def _bearer_headers(access_token: str) -> dict[str, str]:
    return {
        'Authorization': f'Bearer {access_token}',
        'Content-Type': 'application/json; charset=utf-8',
        'Accept': 'application/json',
        'User-Agent': 'FLUXIXO-Editorial-Publisher/1.0',
    }


def upload_featured_media(image_url: str, credentials: dict[str, str], *, requester=None) -> str | None:
    """Best-effort remote media import to attach a native WordPress featured image."""
    if not image_url:
        return None
    site = urllib.parse.quote(credentials['site'].strip(), safe='')
    endpoint = MEDIA_ENDPOINT_TEMPLATE.format(site=site)
    body = json.dumps({'media_urls': [image_url]}, ensure_ascii=False).encode('utf-8')
    headers = _bearer_headers(credentials['access_token'])
    try:
        if requester is not None:
            resp = requester(endpoint, body, headers)
        else:
            req = urllib.request.Request(endpoint, data=body, headers=headers, method='POST')
            with urllib.request.urlopen(req, timeout=25) as r:
                resp = json.loads(r.read().decode('utf-8'))
        media_list = resp.get('media') or []
        if media_list and isinstance(media_list[0], dict) and media_list[0].get('ID') is not None:
            return str(media_list[0]['ID'])
    except Exception:
        return None
    return None


def post_to_wpcom(payload: dict, credentials: dict[str, str], *, site: str | None = None, requester=None) -> dict:
    """Publish one post via WordPress.com REST API v1.1 Bearer authentication."""
    target_site = (site or credentials.get('site') or '').strip()
    if not target_site:
        raise ValueError('Missing WordPress.com target site domain or blog ID.')
    endpoint = POST_ENDPOINT_TEMPLATE.format(site=urllib.parse.quote(target_site, safe=''))
    body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    headers = _bearer_headers(credentials['access_token'])
    if requester is not None:
        return requester(endpoint, body, headers)

    req = urllib.request.Request(endpoint, data=body, headers=headers, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            return json.loads(resp.read().decode('utf-8'))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode('utf-8', errors='replace')[:400]
        raise RuntimeError(f'WordPress.com API HTTP {exc.code}: {err_body}') from exc


def publish_new(
    *,
    max_posts: int = 1,
    dry_run: bool = False,
    dist: Path = DIST_DIR,
    state_file: Path = STATE_FILE,
    site: str | None = None,
) -> int:
    """Publish up to `max_posts` unposted FLUXIXO articles/finds to WordPress.com."""
    creds = None if dry_run else load_credentials()
    default_site = site or (creds.get('site') if creds else '') or ''
    state = _load_state(state_file, default_site=default_site)
    candidates = tumblr_autopost.collect_candidates(dist, state)
    if not candidates or max_posts <= 0:
        print(f'WordPress.com: nothing queued to post ({len(candidates)} available).')
        return 0

    if not dry_run and creds is None:
        print('WordPress.com autopost skipped: no WPCOM_* env vars or DPAPI credentials found.')
        return 0

    published = 0
    for cand in candidates[:max_posts]:
        if dry_run:
            payload = build_post_payload(cand)
            print(f"[WordPress.com dry-run] {cand['key']} -> {cand['source_url']} (tags: {payload['tags']})")
            published += 1
            continue

        media_id = upload_featured_media(cand.get('image_url') or '', creds)
        payload = build_post_payload(cand, featured_media_id=media_id)
        resp = post_to_wpcom(payload, creds, site=site)
        post_id = str(resp.get('ID') or '')
        post_url = str(resp.get('URL') or resp.get('short_URL') or '')
        state['posted'][cand['key']] = {
            'post_id': post_id,
            'post_url': post_url,
            'source_url': cand['source_url'],
            'published_at': datetime.now(timezone.utc).isoformat(),
        }
        if site or creds.get('site'):
            state['site'] = (site or creds['site']).strip()
        _save_state(state, state_file)
        print(f"WordPress.com published: {cand['key']} -> {post_url or post_id}")
        published += 1
    return published


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Publish curated FLUXIXO items to WordPress.com.')
    parser.add_argument('--max-posts', type=int, default=1, help='Maximum posts to publish in this run.')
    parser.add_argument('--dry-run', action='store_true', help='Build payloads without calling WordPress.com API.')
    parser.add_argument('--site', default=None, help='Override target WordPress.com site domain or blog ID.')
    parser.add_argument('--dist', default=str(DIST_DIR), help='Built storefront dist directory.')
    args = parser.parse_args(argv)
    publish_new(max_posts=args.max_posts, dry_run=args.dry_run, dist=Path(args.dist), site=args.site)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
