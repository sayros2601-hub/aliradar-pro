"""Publish clean editorial product & guide cards to Tumblr (@fluxixo) via NPF API v2."""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import sys
import time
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
import journal_pages  # noqa: E402
import rss_feeds  # noqa: E402

DEFAULT_BLOG = 'fluxixo.tumblr.com'
CREDENTIAL_FILENAME = 'tumblr-oauth.dpapi'
STATE_FILE = TOOLS_DIR / 'tumblr-posted.json'
API_ENDPOINT_TEMPLATE = 'https://api.tumblr.com/v2/blog/{blog}/posts'
FORBIDDEN_AFFILIATE_HOST = 's.click.aliexpress.com'


def _pct(value: object) -> str:
    return urllib.parse.quote(str(value), safe='')


def load_credentials() -> dict[str, str] | None:
    """Load Tumblr OAuth 1.0a credentials from env vars or Windows DPAPI store."""
    env_creds = {
        'consumer_key': os.environ.get('TUMBLR_CONSUMER_KEY', '').strip(),
        'consumer_secret': os.environ.get('TUMBLR_CONSUMER_SECRET', '').strip(),
        'token': os.environ.get('TUMBLR_TOKEN', '').strip(),
        'token_secret': os.environ.get('TUMBLR_TOKEN_SECRET', '').strip(),
        'blog': os.environ.get('TUMBLR_BLOG', '').strip() or DEFAULT_BLOG,
    }
    if all(env_creds[k] for k in ('consumer_key', 'consumer_secret', 'token', 'token_secret')):
        return env_creds

    raw = dpapi_store.load_credential(CREDENTIAL_FILENAME)
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
    except ValueError:
        return None
    creds = {
        'consumer_key': str(parsed.get('consumer_key', '')).strip(),
        'consumer_secret': str(parsed.get('consumer_secret', '')).strip(),
        'token': str(parsed.get('token', '')).strip(),
        'token_secret': str(parsed.get('token_secret', '')).strip(),
        'blog': str(parsed.get('blog', '')).strip() or DEFAULT_BLOG,
    }
    if not all(creds[k] for k in ('consumer_key', 'consumer_secret', 'token', 'token_secret')):
        return None
    return creds


def save_credentials(
    *,
    consumer_key: str,
    consumer_secret: str,
    token: str,
    token_secret: str,
    blog: str = DEFAULT_BLOG,
) -> Path:
    """Encrypt and save Tumblr OAuth 1.0a credentials locally using Windows DPAPI."""
    payload = {
        'consumer_key': consumer_key.strip(),
        'consumer_secret': consumer_secret.strip(),
        'token': token.strip(),
        'token_secret': token_secret.strip(),
        'blog': (blog or DEFAULT_BLOG).strip(),
    }
    return dpapi_store.save_credential(CREDENTIAL_FILENAME, json.dumps(payload, indent=2) + '\n')


def build_oauth1_header(
    method: str,
    url: str,
    credentials: dict[str, str],
    *,
    timestamp: str | None = None,
    nonce: str | None = None,
) -> str:
    """Build an RFC 5849 OAuth 1.0a HMAC-SHA1 Authorization header for JSON API calls."""
    split = urllib.parse.urlsplit(url)
    base_url = urllib.parse.urlunsplit((split.scheme.lower(), split.netloc.lower(), split.path, '', ''))
    query_pairs = urllib.parse.parse_qsl(split.query, keep_blank_values=True)

    oauth_params = {
        'oauth_consumer_key': credentials['consumer_key'],
        'oauth_nonce': nonce or secrets.token_hex(16),
        'oauth_signature_method': 'HMAC-SHA1',
        'oauth_timestamp': timestamp or str(int(time.time())),
        'oauth_token': credentials['token'],
        'oauth_version': '1.0',
    }

    encoded_pairs = sorted((_pct(k), _pct(v)) for k, v in [*query_pairs, *oauth_params.items()])
    param_string = '&'.join(f'{k}={v}' for k, v in encoded_pairs)
    base_string = '&'.join((_pct(method.upper()), _pct(base_url), _pct(param_string)))
    signing_key = f"{_pct(credentials['consumer_secret'])}&{_pct(credentials['token_secret'])}"

    digest = hmac.new(signing_key.encode('ascii'), base_string.encode('ascii'), hashlib.sha1).digest()
    oauth_params['oauth_signature'] = base64.b64encode(digest).decode('ascii')

    header_parts = [f'{_pct(k)}="{_pct(v)}"' for k, v in sorted(oauth_params.items())]
    return 'OAuth ' + ', '.join(header_parts)


def _load_state(path: Path = STATE_FILE) -> dict:
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            if isinstance(data, dict) and isinstance(data.get('posted'), dict):
                return data
        except (OSError, ValueError):
            pass
    return {'blog': DEFAULT_BLOG, 'posted': {}}


def _save_state(state: dict, path: Path = STATE_FILE) -> None:
    path.write_text(json.dumps(state, indent=2, ensure_ascii=False) + '\n', encoding='utf-8', newline='\n')


def _strip_urls(text: str) -> str:
    lines = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if FORBIDDEN_AFFILIATE_HOST in line or 'fluxixo.shop' in line or line.startswith('Affiliate disclosure:'):
            continue
        lines.append(line)
    return ' '.join(lines).strip()


def _clean_tags(*groups: list[str] | str) -> str:
    seen: set[str] = set()
    ordered: list[str] = []
    for group in groups:
        items = group.split(',') if isinstance(group, str) else group
        for tag in items:
            cleaned = str(tag).replace('#', '').strip()
            low = cleaned.lower()
            if not cleaned or low in seen or FORBIDDEN_AFFILIATE_HOST in low:
                continue
            seen.add(low)
            ordered.append(cleaned)
            if len(ordered) >= 8:
                return ', '.join(ordered)
    return ', '.join(ordered)


def _guide_candidates(dist: Path, products_by_id: dict[str, dict]) -> list[dict]:
    guides: list[dict] = []
    for art in journal_pages.all_articles():
        tr = (art.get('translations') or {}).get('en')
        if not tr:
            continue
        _, meta_desc, h1, sections = tr
        slug = art['slug']
        clean_url = f"{rss_feeds.ORIGIN}{journal_pages.article_path('en', slug)}"
        media_url, mime, _, width, height = rss_feeds._resolve_media(dist, article=art, products_by_id=products_by_id)
        highlights = []
        for subheading, body in sections[:2]:
            snippet = body.split('.')[0].strip()
            if snippet:
                highlights.append(f'{subheading}: {snippet}.')
        guides.append({
            'key': f'guide:{slug}',
            'kind': 'guide',
            'title': h1,
            'summary': meta_desc.strip(),
            'detail': ' '.join(highlights).strip(),
            'url': f'{clean_url}?utm_source=tumblr&utm_medium=organic',
            'source_url': clean_url,
            'cta': rss_feeds.CTA_READ_GUIDE['en'],
            'image_url': media_url,
            'image_mime': mime or 'image/jpeg',
            'image_width': width or 1000,
            'image_height': height or 1500,
            'tags': _clean_tags(['buying guide', 'gear checklist', 'smart finds', 'fluxixo', 'workshop', 'everyday tech']),
        })
    return guides


def _product_candidates(dist: Path, social_items: list[dict], editorial_map: dict) -> list[dict]:
    out: list[dict] = []
    for item in social_items:
        pid = item.get('id', '').strip()
        en_url = (item.get('en_page_url') or '').strip()
        en_title = (item.get('en_title') or '').strip()
        if not pid or not en_url or not en_title:
            continue
        en_cat = (item.get('en_category') or 'Everyday Finds').strip()
        ed = ((editorial_map.get(pid) or {}).get('en') or {})
        detail_parts: list[str] = []
        who = (ed.get('who') or '').strip()
        if who:
            detail_parts.append(f'Best fit: {who.split(".")[0].strip()}.')
        checks = ed.get('check') or []
        if checks:
            detail_parts.append(f'Pre-order check: {str(checks[0]).strip()}')

        image_url = (item.get('image_url') or '').strip()
        width, height = 1000, 1500
        if image_url.startswith(f'{rss_feeds.ORIGIN}/'):
            rel = image_url[len(rss_feeds.ORIGIN) + 1:]
            if not (dist / rel).is_file():
                image_url = ''
        if not image_url:
            continue

        body_summary = _strip_urls(str(item.get('en_text') or ''))
        prefix = f'{en_title} ({en_cat})'
        if body_summary.startswith(prefix):
            body_summary = body_summary[len(prefix):].strip()

        out.append({
            'key': f'product:{pid}',
            'kind': 'product',
            'title': f'{en_title} — {en_cat}',
            'summary': body_summary,
            'detail': ' '.join(detail_parts).strip(),
            'url': f'{en_url}?utm_source=tumblr&utm_medium=organic',
            'source_url': en_url,
            'cta': rss_feeds.CTA_READ_REVIEW['en'],
            'image_url': image_url,
            'image_mime': 'image/jpeg',
            'image_width': width,
            'image_height': height,
            'tags': _clean_tags(item.get('tags') or [], ['buying guide', 'useful hardware', 'fluxixo']),
        })
    return out


def collect_candidates(dist: Path = DIST_DIR, state: dict | None = None) -> list[dict]:
    """Return unposted guide and product candidates interleaved so the feed stays balanced."""
    dist = Path(dist).resolve()
    posted = (state or {}).get('posted') or {}

    cat_file = dist / 'js' / 'catalog.js'
    products = []
    if cat_file.is_file():
        raw_cat = cat_file.read_text(encoding='utf-8')
        products = json.loads(raw_cat.split('=', 1)[1].strip().rstrip(';')).get('products', [])
    products_by_id = {p['id']: p for p in products if not p.get('demo')}

    social_file = dist / 'social-feed.json'
    social_items = json.loads(social_file.read_text(encoding='utf-8')) if social_file.is_file() else []
    editorial_map = rss_feeds._load_json(TOOLS_DIR / 'product_editorial.json', {})

    guides = [g for g in _guide_candidates(dist, products_by_id) if g['key'] not in posted]
    prods = [p for p in _product_candidates(dist, social_items, editorial_map) if p['key'] not in posted]

    mixed: list[dict] = []
    gi, pi = 0, 0
    while gi < len(guides) or pi < len(prods):
        if gi < len(guides):
            mixed.append(guides[gi])
            gi += 1
        if pi < len(prods):
            mixed.append(prods[pi])
            pi += 1
    return mixed


def build_npf_payload(candidate: dict) -> dict:
    """Convert a FLUXIXO candidate into a strict, affiliate-safe Tumblr NPF payload."""
    blocks: list[dict] = [
        {
            'type': 'text',
            'subtype': 'heading1',
            'text': candidate['title'],
        }
    ]
    if candidate.get('image_url'):
        blocks.append({
            'type': 'image',
            'media': [{
                'url': candidate['image_url'],
                'type': candidate.get('image_mime', 'image/jpeg'),
                'width': int(candidate.get('image_width') or 1000),
                'height': int(candidate.get('image_height') or 1500),
            }],
            'alt_text': candidate['title'],
        })
    if candidate.get('summary'):
        blocks.append({'type': 'text', 'text': candidate['summary']})
    if candidate.get('detail'):
        blocks.append({'type': 'text', 'text': candidate['detail']})

    cta = candidate['cta']
    url = candidate['url']
    blocks.append({
        'type': 'text',
        'text': cta,
        'formatting': [{
            'start': 0,
            'end': len(cta),
            'type': 'link',
            'url': url,
        }],
    })
    blocks.append({
        'type': 'text',
        'subtype': 'quirky',
        'text': rss_feeds.AFFILIATE_NOTICE['en'],
    })

    payload = {
        'state': 'published',
        'tags': candidate['tags'],
        'source_url': candidate['source_url'],
        'content': blocks,
    }
    serialized = json.dumps(payload, ensure_ascii=False)
    if FORBIDDEN_AFFILIATE_HOST in serialized:
        raise ValueError(f'Forbidden raw affiliate URL leaked into Tumblr payload for {candidate["key"]}')
    return payload


def post_to_tumblr(payload: dict, credentials: dict[str, str], *, blog: str | None = None, requester=None) -> dict:
    """Publish one NPF payload via Tumblr API v2 OAuth 1.0a."""
    target_blog = (blog or credentials.get('blog') or DEFAULT_BLOG).strip()
    endpoint = API_ENDPOINT_TEMPLATE.format(blog=urllib.parse.quote(target_blog, safe=''))
    body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    auth_header = build_oauth1_header('POST', endpoint, credentials)
    headers = {
        'Authorization': auth_header,
        'Content-Type': 'application/json; charset=utf-8',
        'Accept': 'application/json',
        'User-Agent': 'FLUXIXO-Editorial-Publisher/1.0',
    }
    if requester is not None:
        return requester(endpoint, body, headers)

    req = urllib.request.Request(endpoint, data=body, headers=headers, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            return json.loads(resp.read().decode('utf-8'))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode('utf-8', errors='replace')[:400]
        raise RuntimeError(f'Tumblr API HTTP {exc.code}: {err_body}') from exc


def publish_new(*, max_posts: int = 1, dry_run: bool = False, dist: Path = DIST_DIR, state_file: Path = STATE_FILE, blog: str | None = None) -> int:
    """Publish up to `max_posts` unposted FLUXIXO articles/finds to Tumblr."""
    state = _load_state(state_file)
    candidates = collect_candidates(dist, state)
    if not candidates or max_posts <= 0:
        print(f'Tumblr: nothing queued to post ({len(candidates)} available).')
        return 0

    creds = None if dry_run else load_credentials()
    if not dry_run and creds is None:
        print('Tumblr autopost skipped: no TUMBLR_* env vars or DPAPI credentials found.')
        return 0

    published = 0
    for cand in candidates[:max_posts]:
        payload = build_npf_payload(cand)
        if dry_run:
            print(f"[Tumblr dry-run] {cand['key']} -> {cand['source_url']} (tags: {payload['tags']})")
            published += 1
            continue

        resp = post_to_tumblr(payload, creds, blog=blog)
        r_data = resp.get('response') or {}
        post_id = str(r_data.get('id_string') or r_data.get('id') or '')
        post_url = r_data.get('post_url') or ''
        state['posted'][cand['key']] = {
            'post_id': post_id,
            'post_url': post_url,
            'source_url': cand['source_url'],
            'published_at': datetime.now(timezone.utc).isoformat(),
        }
        if blog:
            state['blog'] = blog
        _save_state(state, state_file)
        print(f"Tumblr published: {cand['key']} -> {post_url or post_id}")
        published += 1
    return published


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Publish curated FLUXIXO items to Tumblr (@fluxixo).')
    parser.add_argument('--max-posts', type=int, default=1, help='Maximum posts to publish in this run.')
    parser.add_argument('--dry-run', action='store_true', help='Build payloads without calling Tumblr API.')
    parser.add_argument('--blog', default=None, help='Override target Tumblr blog identifier.')
    parser.add_argument('--dist', default=str(DIST_DIR), help='Built storefront dist directory.')
    args = parser.parse_args(argv)
    publish_new(max_posts=args.max_posts, dry_run=args.dry_run, dist=Path(args.dist), blog=args.blog)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
