"""Publish clean editorial product & guide cards to Google Blogger via API v3."""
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

import dpapi_store  # noqa: E402
import rss_feeds  # noqa: E402
import tumblr_autopost  # noqa: E402

DEFAULT_BLOG_ID = '8124884377388005929'
CREDENTIAL_FILENAME = 'blogger-oauth.dpapi'
STATE_FILE = TOOLS_DIR / 'blogger-posted.json'
TOKEN_ENDPOINT = 'https://oauth2.googleapis.com/token'
POST_ENDPOINT_TEMPLATE = 'https://www.googleapis.com/blogger/v3/blogs/{blog_id}/posts'
FORBIDDEN_AFFILIATE_HOST = 's.click.aliexpress.com'


def load_credentials() -> dict[str, str] | None:
    """Load Blogger OAuth2 credentials from env vars or Windows DPAPI store."""
    env_creds = {
        'blog_id': os.environ.get('BLOGGER_BLOG_ID', '').strip() or DEFAULT_BLOG_ID,
        'client_id': os.environ.get('BLOGGER_CLIENT_ID', '').strip(),
        'client_secret': os.environ.get('BLOGGER_CLIENT_SECRET', '').strip(),
        'refresh_token': os.environ.get('BLOGGER_REFRESH_TOKEN', '').strip(),
    }
    if all(env_creds[k] for k in ('blog_id', 'client_id', 'client_secret', 'refresh_token')):
        return env_creds

    raw = dpapi_store.load_credential(CREDENTIAL_FILENAME)
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
    except ValueError:
        return None
    creds = {
        'blog_id': str(parsed.get('blog_id', '')).strip() or DEFAULT_BLOG_ID,
        'client_id': str(parsed.get('client_id', '')).strip(),
        'client_secret': str(parsed.get('client_secret', '')).strip(),
        'refresh_token': str(parsed.get('refresh_token', '')).strip(),
    }
    if not all(creds[k] for k in ('blog_id', 'client_id', 'client_secret', 'refresh_token')):
        return None
    return creds


def save_credentials(
    *,
    blog_id: str | int = DEFAULT_BLOG_ID,
    client_id: str,
    client_secret: str,
    refresh_token: str,
) -> Path:
    """Encrypt and save Blogger OAuth2 credentials locally using Windows DPAPI."""
    payload = {
        'blog_id': str(blog_id).strip() or DEFAULT_BLOG_ID,
        'client_id': client_id.strip(),
        'client_secret': client_secret.strip(),
        'refresh_token': refresh_token.strip(),
    }
    return dpapi_store.save_credential(CREDENTIAL_FILENAME, json.dumps(payload, indent=2) + '\n')


def _post_form(url: str, fields: dict[str, str]) -> dict:
    body = urllib.parse.urlencode(fields).encode('utf-8')
    req = urllib.request.Request(
        url,
        data=body,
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
        raise RuntimeError(f'Google OAuth HTTP {exc.code}: {err_body}') from exc


def exchange_oauth_code(
    *,
    client_id: str,
    client_secret: str,
    code: str,
    redirect_uri: str = 'https://www.fluxixo.shop/',
) -> dict:
    """Exchange a Google authorization code for access_token and refresh_token."""
    return _post_form(
        TOKEN_ENDPOINT,
        {
            'client_id': client_id.strip(),
            'client_secret': client_secret.strip(),
            'code': code.strip(),
            'redirect_uri': redirect_uri,
            'grant_type': 'authorization_code',
        },
    )


def mint_access_token(credentials: dict[str, str], *, form_requester=None) -> str:
    """Refresh an OAuth2 access token from a stored Blogger refresh_token."""
    fields = {
        'client_id': credentials['client_id'],
        'client_secret': credentials['client_secret'],
        'refresh_token': credentials['refresh_token'],
        'grant_type': 'refresh_token',
    }
    data = form_requester(TOKEN_ENDPOINT, fields) if form_requester else _post_form(TOKEN_ENDPOINT, fields)
    token = str(data.get('access_token') or '').strip()
    if not token:
        raise RuntimeError('Google OAuth token response missing access_token')
    return token


def build_post_payload(candidate: dict, *, blog_id: str = DEFAULT_BLOG_ID) -> dict:
    """Convert a FLUXIXO candidate into a clean, affiliate-safe Google Blogger v3 payload."""
    clean_base = candidate['source_url'].split('?', 1)[0]
    target_url = f'{clean_base}?utm_source=blogger&utm_medium=organic'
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

    labels = [t.strip() for t in str(candidate.get('tags') or '').split(',') if t.strip()][:8]
    payload = {
        'kind': 'blogger#post',
        'blog': {'id': str(blog_id).strip() or DEFAULT_BLOG_ID},
        'title': candidate['title'],
        'content': '\n'.join(html_parts),
        'labels': labels,
    }
    if FORBIDDEN_AFFILIATE_HOST in json.dumps(payload, ensure_ascii=False):
        raise ValueError(f'Forbidden raw affiliate URL leaked into Blogger payload for {candidate["key"]}')
    return payload


def post_to_blogger(
    payload: dict,
    credentials: dict[str, str],
    *,
    access_token: str | None = None,
    requester=None,
    form_requester=None,
) -> dict:
    """Publish one post via Blogger API v3 using Bearer OAuth2 token."""
    blog_id = (credentials.get('blog_id') or DEFAULT_BLOG_ID).strip()
    token = access_token or mint_access_token(credentials, form_requester=form_requester)
    endpoint = POST_ENDPOINT_TEMPLATE.format(blog_id=urllib.parse.quote(blog_id, safe=''))
    body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    headers = {
        'Authorization': f'Bearer {token}',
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
        raise RuntimeError(f'Blogger API HTTP {exc.code}: {err_body}') from exc


def _load_state(path: Path = STATE_FILE, default_blog_id: str = DEFAULT_BLOG_ID) -> dict:
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            if isinstance(data, dict) and isinstance(data.get('posted'), dict):
                return data
        except (OSError, ValueError):
            pass
    return {'blog_id': default_blog_id, 'posted': {}}


def _save_state(state: dict, path: Path = STATE_FILE) -> None:
    path.write_text(json.dumps(state, indent=2, ensure_ascii=False) + '\n', encoding='utf-8', newline='\n')


def publish_new(
    *,
    max_posts: int = 1,
    dry_run: bool = False,
    dist: Path = DIST_DIR,
    state_file: Path = STATE_FILE,
    blog_id: str | None = None,
) -> int:
    """Publish up to `max_posts` unposted FLUXIXO articles/finds to Google Blogger."""
    creds = None if dry_run else load_credentials()
    target_blog_id = blog_id or (creds.get('blog_id') if creds else DEFAULT_BLOG_ID)
    state = _load_state(state_file, default_blog_id=target_blog_id)
    candidates = tumblr_autopost.collect_candidates(dist, state)
    if not candidates or max_posts <= 0:
        print(f'Blogger: nothing queued to post ({len(candidates)} available).')
        return 0
    if not dry_run and creds is None:
        print('Blogger autopost skipped: no BLOGGER_* env vars or DPAPI credentials found.')
        return 0

    access_token = None if dry_run else mint_access_token(creds)
    published = 0
    for cand in candidates[:max_posts]:
        payload = build_post_payload(cand, blog_id=target_blog_id)
        if dry_run:
            print(f"[Blogger dry-run] {cand['key']} -> {cand['source_url']}")
            published += 1
            continue
        resp = post_to_blogger(payload, creds, access_token=access_token)
        post_id = str(resp.get('id') or '')
        post_url = str(resp.get('url') or '')
        state['posted'][cand['key']] = {
            'post_id': post_id,
            'post_url': post_url,
            'source_url': cand['source_url'],
            'published_at': datetime.now(timezone.utc).isoformat(),
        }
        state['blog_id'] = target_blog_id
        _save_state(state, state_file)
        print(f"Blogger published: {cand['key']} -> {post_url or post_id}")
        published += 1
    return published


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Publish curated FLUXIXO items to Google Blogger.')
    parser.add_argument('--max-posts', type=int, default=1)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--blog-id', default=None)
    parser.add_argument('--dist', default=str(DIST_DIR))
    args = parser.parse_args(argv)
    publish_new(max_posts=args.max_posts, dry_run=args.dry_run, dist=Path(args.dist), blog_id=args.blog_id)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
