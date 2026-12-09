"""Publish clean editorial product & guide cards to Meta Threads API."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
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

import dpapi_store  # noqa: E402
import tumblr_autopost  # noqa: E402

CREDENTIAL_FILENAME = 'threads-oauth.dpapi'
STATE_FILE = TOOLS_DIR / 'threads-posted.json'
GRAPH_BASE = 'https://graph.threads.net'
FORBIDDEN_AFFILIATE_HOST = 's.click.aliexpress.com'
SHORT_AFFILIATE_NOTICE = 'Affiliate disclosure: FLUXIXO may earn a commission.'


def load_credentials() -> dict[str, str] | None:
    """Load Threads credentials from env vars or Windows DPAPI store."""
    uid = os.environ.get('THREADS_USER_ID', '').strip()
    tok = os.environ.get('THREADS_ACCESS_TOKEN', '').strip()
    if uid and tok:
        return {
            'user_id': uid,
            'access_token': tok,
            'handle': os.environ.get('THREADS_HANDLE', '').strip() or 'anot_kirpick',
            'app_secret': os.environ.get('THREADS_APP_SECRET', '').strip(),
        }

    raw = dpapi_store.load_credential(CREDENTIAL_FILENAME)
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
    except ValueError:
        return None
    creds = {
        'user_id': str(parsed.get('user_id', '')).strip(),
        'access_token': str(parsed.get('access_token', '')).strip(),
        'handle': str(parsed.get('handle', '')).strip() or 'anot_kirpick',
        'app_secret': str(parsed.get('app_secret', '')).strip(),
    }
    if not creds['user_id'] or not creds['access_token']:
        return None
    return creds


def save_credentials(
    *,
    user_id: str | int,
    access_token: str,
    handle: str = 'anot_kirpick',
    app_secret: str = '',
) -> Path:
    """Encrypt and save Threads credentials locally using Windows DPAPI."""
    payload = {
        'user_id': str(user_id).strip(),
        'access_token': access_token.strip(),
        'handle': handle.strip().lstrip('@') or 'anot_kirpick',
        'app_secret': app_secret.strip(),
    }
    return dpapi_store.save_credential(CREDENTIAL_FILENAME, json.dumps(payload, indent=2) + '\n')


def exchange_long_lived_token(*, client_secret: str, short_lived_token: str) -> dict:
    """Exchange a 1-hour Threads token for a 60-day long-lived token."""
    query = urllib.parse.urlencode({
        'grant_type': 'th_exchange_token',
        'client_secret': client_secret.strip(),
        'access_token': short_lived_token.strip(),
    })
    req = urllib.request.Request(
        f'{GRAPH_BASE}/access_token?{query}',
        headers={'Accept': 'application/json', 'User-Agent': 'FLUXIXO-Editorial-Publisher/1.0'},
        method='GET',
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.loads(resp.read().decode('utf-8'))


def refresh_long_lived_token(access_token: str) -> dict:
    """Extend a Threads long-lived token by another 60 days."""
    query = urllib.parse.urlencode({
        'grant_type': 'th_refresh_token',
        'access_token': access_token.strip(),
    })
    req = urllib.request.Request(
        f'{GRAPH_BASE}/refresh_access_token?{query}',
        headers={'Accept': 'application/json', 'User-Agent': 'FLUXIXO-Editorial-Publisher/1.0'},
        method='GET',
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.loads(resp.read().decode('utf-8'))


def build_post_text(candidate: dict) -> str:
    """Format a <=500-character Threads post with clean editorial URL and disclosure."""
    clean_base = candidate['source_url'].split('?', 1)[0]
    target_url = f'{clean_base}?utm_source=threads&utm_medium=organic'
    title = str(candidate.get('title') or '').strip()
    suffix = f'\n\n{target_url}\n{SHORT_AFFILIATE_NOTICE}'
    max_body = 495 - len(title) - len(suffix) - 2
    summary = str(candidate.get('summary') or '').strip()
    if max_body <= 20:
        summary = ''
    elif len(summary) > max_body:
        cut = summary[: max_body - 1]
        space_idx = cut.rfind(' ')
        summary = (cut[:space_idx] if space_idx > 20 else cut).strip() + '…'
    text = f'{title}\n\n{summary}{suffix}' if summary else f'{title}{suffix}'
    if FORBIDDEN_AFFILIATE_HOST in text:
        raise ValueError(f'Forbidden raw affiliate URL leaked into Threads text for {candidate["key"]}')
    return text[:500]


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
        raise RuntimeError(f'Threads API HTTP {exc.code}: {err_body}') from exc


def post_to_threads(
    candidate: dict,
    credentials: dict[str, str],
    *,
    delay_seconds: float = 4.0,
    requester=None,
) -> dict:
    """Create and publish one Threads media post via two-step container API."""
    uid = urllib.parse.quote(credentials['user_id'].strip(), safe='')
    token = credentials['access_token'].strip()
    text_body = build_post_text(candidate)
    create_fields = {'text': text_body, 'access_token': token}
    if candidate.get('image_url'):
        create_fields['media_type'] = 'IMAGE'
        create_fields['image_url'] = candidate['image_url']
    else:
        create_fields['media_type'] = 'TEXT'

    call = requester or _post_form
    create_resp = call(f'{GRAPH_BASE}/v1.0/{uid}/threads', create_fields)
    creation_id = str(create_resp.get('id') or '').strip()
    if not creation_id:
        raise RuntimeError(f'Threads create missing id: {create_resp}')

    if requester is None and delay_seconds > 0:
        time.sleep(delay_seconds)

    pub_fields = {'creation_id': creation_id, 'access_token': token}
    try:
        return call(f'{GRAPH_BASE}/v1.0/{uid}/threads_publish', pub_fields)
    except RuntimeError:
        if requester is None and delay_seconds > 0:
            time.sleep(delay_seconds)
            return call(f'{GRAPH_BASE}/v1.0/{uid}/threads_publish', pub_fields)
        raise


def _load_state(path: Path = STATE_FILE, handle: str = 'anot_kirpick') -> dict:
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            if isinstance(data, dict) and isinstance(data.get('posted'), dict):
                return data
        except (OSError, ValueError):
            pass
    return {'handle': handle, 'posted': {}}


def _save_state(state: dict, path: Path = STATE_FILE) -> None:
    path.write_text(json.dumps(state, indent=2, ensure_ascii=False) + '\n', encoding='utf-8', newline='\n')


def publish_new(
    *,
    max_posts: int = 1,
    dry_run: bool = False,
    dist: Path = DIST_DIR,
    state_file: Path = STATE_FILE,
) -> int:
    """Publish up to `max_posts` unposted FLUXIXO items to Threads."""
    creds = None if dry_run else load_credentials()
    handle = (creds.get('handle') if creds else '') or 'anot_kirpick'
    state = _load_state(state_file, handle=handle)
    candidates = tumblr_autopost.collect_candidates(dist, state)
    if not candidates or max_posts <= 0:
        print(f'Threads: nothing queued to post ({len(candidates)} available).')
        return 0
    if not dry_run and creds is None:
        print('Threads autopost skipped: no THREADS_* env vars or DPAPI credentials found.')
        return 0

    published = 0
    for cand in candidates[:max_posts]:
        if dry_run:
            preview = build_post_text(cand)
            print(f"[Threads dry-run] {cand['key']} ({len(preview)} chars) -> {cand['source_url']}")
            published += 1
            continue
        resp = post_to_threads(cand, creds)
        post_id = str(resp.get('id') or '')
        post_url = f'https://www.threads.com/@{handle.lstrip("@")}'
        state['posted'][cand['key']] = {
            'post_id': post_id,
            'post_url': post_url,
            'source_url': cand['source_url'],
            'published_at': datetime.now(timezone.utc).isoformat(),
        }
        state['handle'] = handle
        _save_state(state, state_file)
        print(f"Threads published: {cand['key']} -> {post_id}")
        published += 1
    return published


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Publish curated FLUXIXO items to Threads.')
    parser.add_argument('--max-posts', type=int, default=1)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--dist', default=str(DIST_DIR))
    args = parser.parse_args(argv)
    publish_new(max_posts=args.max_posts, dry_run=args.dry_run, dist=Path(args.dist))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
