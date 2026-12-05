"""Persist and restore internal retry/quota/review state in Cloudflare R2 (or git fallback).

When FLUXIXO_DURABLE_CHECKPOINT=r2, state files (`data/fluxixo_*.sqlite3`,
`data/r2_media_manifest.json`, `data/seo/*.enc`, and `fluxixo_site/reserve/reviewed-media/**`)
are stored directly in Cloudflare R2 bucket `fluxixo` (`state/...`) via the Autopilot Worker
or Cloudflare R2 REST API — eliminating binary git push storms and size limits.
Legacy FLUXIXO_DURABLE_CHECKPOINT=git remains supported for unit tests.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_AUTOPILOT_URL = 'https://fluxixo-autopilot.sayros2601.workers.dev'
DEFAULT_ACCOUNT_ID = 'a4be28e05f73ad2b3939d364ea8b2817'
DEFAULT_BUCKET = 'fluxixo'
_LAST_CHECKPOINT_AT = 0.0
_UPLOADED_DIGESTS: dict[str, str] = {}
_REMOTE_R2_SIZES: dict[str, int] = {}
_IMMUTABLE_KEY_RE = re.compile(
    r'^fluxixo_site/reserve/reviewed-media/[^/]+/(?:reference|(?:hero|application|result))-([0-9a-f]{64})\.(?:png|webp)$'
)

STATE_FILE_ALLOWLIST = (
    'data/fluxixo_pending.sqlite3',
    'data/fluxixo_gemini_usage.sqlite3',
    'data/fluxixo_free_search.sqlite3',
    'data/fluxixo_cf_image_usage.sqlite3',
    'data/fluxixo_ai.sqlite3',
    'data/r2_media_manifest.json',
    'data/seo/state.enc',
    'data/seo/report.enc',
)


class CheckpointUnavailable(RuntimeError):
    pass


def _collect_state_paths(root: Path, *, git_compat: bool = False) -> list[str]:
    paths: list[str] = []
    allowlist = STATE_FILE_ALLOWLIST[:4] if git_compat else STATE_FILE_ALLOWLIST
    for relative in allowlist:
        file = root / relative
        if file.is_file() and not file.is_symlink():
            paths.append(relative)
    folder = root / 'fluxixo_site/reserve/reviewed-media'
    if folder.is_dir() and not folder.is_symlink():
        for file in folder.rglob('*'):
            if (
                file.is_file()
                and not file.is_symlink()
                and file.resolve().is_relative_to(folder.resolve())
                and (file.name == 'state.json' or file.suffix in ('.png', '.webp'))
            ):
                paths.append(file.relative_to(root).as_posix())
    return sorted(paths)


def _r2_put(relative: str, raw: bytes, *, autopilot_url: str, sync_token: str, account_id: str, cf_token: str) -> None:
    last_err = None
    for attempt in range(3):
        if attempt:
            time.sleep(0.5 * attempt)
        if autopilot_url and sync_token:
            req = urllib.request.Request(
                f'{autopilot_url}/api/r2-state/{relative}',
                data=raw,
                headers={
                    'Authorization': f'Bearer {sync_token}',
                    'Content-Type': 'application/octet-stream',
                    'User-Agent': 'FLUXIXO-R2-Checkpoint/1.0',
                },
                method='PUT',
            )
            try:
                with urllib.request.urlopen(req, timeout=40) as resp:
                    if 200 <= resp.status < 300:
                        return
            except Exception as exc:
                last_err = exc
        if cf_token and account_id:
            req = urllib.request.Request(
                f'https://api.cloudflare.com/client/v4/accounts/{account_id}/r2/buckets/{DEFAULT_BUCKET}/objects/state/{relative}',
                data=raw,
                headers={
                    'Authorization': f'Bearer {cf_token}',
                    'Content-Type': 'application/octet-stream',
                    'User-Agent': 'FLUXIXO-R2-Checkpoint/1.0',
                },
                method='PUT',
            )
            try:
                with urllib.request.urlopen(req, timeout=40) as resp:
                    if 200 <= resp.status < 300:
                        return
            except Exception as exc:
                last_err = exc
    raise CheckpointUnavailable('r2_checkpoint_unavailable') from last_err


def _immutable_digest_from_key(relative: str) -> str | None:
    match = _IMMUTABLE_KEY_RE.match(relative)
    return match.group(1) if match else None


def _fetch_r2_listing(autopilot_url: str, sync_token: str) -> dict[str, dict] | None:
    if not (autopilot_url and sync_token):
        return None
    list_req = urllib.request.Request(
        f'{autopilot_url}/api/r2-state',
        headers={'Authorization': f'Bearer {sync_token}', 'User-Agent': 'FLUXIXO-R2-Checkpoint/1.0'},
        method='GET',
    )
    try:
        with urllib.request.urlopen(list_req, timeout=30) as resp:
            listing = json.loads(resp.read(5_000_000).decode('utf-8'))
    except Exception:
        return None
    out: dict[str, dict] = {}
    for obj in listing.get('objects') or ():
        key = str(obj.get('key') or '').strip().lstrip('/')
        if key:
            out[key] = obj
            sz = obj.get('size') if isinstance(obj.get('size'), int) else obj.get('bytes')
            if isinstance(sz, int):
                _REMOTE_R2_SIZES[key] = sz
    return out


def _parse_iso_epoch(raw_ts: object) -> float | None:
    if not isinstance(raw_ts, str) or not raw_ts.strip():
        return None
    try:
        parsed = datetime.fromisoformat(raw_ts.strip().replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.timestamp()
    except ValueError:
        return None


def _git_last_commit_epoch(root: Path, rel: str) -> float | None:
    if not (root / '.git').exists():
        return None
    try:
        proc = subprocess.run(
            ['git', '-C', str(root), 'log', '-1', '--format=%ct', '--', rel],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        out = (proc.stdout or '').strip()
        if proc.returncode == 0 and out.isdigit():
            return float(out)
    except Exception:
        pass
    return None


def sync_state_to_r2(*, root=ROOT, force: bool = False) -> dict:
    """Upload changed pipeline state files directly to Cloudflare R2 `fluxixo` bucket (`state/...`)."""
    root = Path(root).resolve()
    autopilot_url = (os.environ.get('CLOUDFLARE_AUTOPILOT_URL') or DEFAULT_AUTOPILOT_URL).strip().rstrip('/')
    sync_token = os.environ.get('AUTOPILOT_SYNC_TOKEN', '').strip()
    cf_token = os.environ.get('CLOUDFLARE_API_TOKEN', '').strip()
    account_id = (os.environ.get('CLOUDFLARE_ACCOUNT_ID') or DEFAULT_ACCOUNT_ID).strip()
    if not ((autopilot_url and sync_token) or (cf_token and account_id)):
        raise CheckpointUnavailable('r2_credentials_missing')

    paths = _collect_state_paths(root, git_compat=False)
    remote_index = _fetch_r2_listing(autopilot_url, sync_token) if (force and autopilot_url and sync_token) else None
    pending_uploads: list[tuple[str, bytes, str]] = []
    for rel in paths:
        raw = (root / rel).read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if not force and _UPLOADED_DIGESTS.get(rel) == digest:
            continue
        imm_digest = _immutable_digest_from_key(rel)
        if imm_digest and imm_digest == digest:
            remote_entry = remote_index.get(rel) or {} if remote_index else {}
            raw_size = remote_entry.get('size')
            remote_size = raw_size if isinstance(raw_size, int) else remote_entry.get('bytes')
            if remote_size is None:
                remote_size = _REMOTE_R2_SIZES.get(rel)
            if remote_size is not None and int(remote_size) == len(raw):
                _UPLOADED_DIGESTS[rel] = digest
                continue
        pending_uploads.append((rel, raw, digest))

    uploaded = 0
    if pending_uploads:
        workers = min(8, len(pending_uploads))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = {
                pool.submit(
                    _r2_put,
                    rel,
                    raw,
                    autopilot_url=autopilot_url,
                    sync_token=sync_token,
                    account_id=account_id,
                    cf_token=cf_token,
                ): (rel, len(raw), digest)
                for rel, raw, digest in pending_uploads
            }
            for fut in as_completed(futs):
                rel, size_val, digest = futs[fut]
                fut.result()
                _UPLOADED_DIGESTS[rel] = digest
                _REMOTE_R2_SIZES[rel] = size_val
                uploaded += 1
    return {'checked': len(paths), 'uploaded': uploaded}


def restore_state_from_r2(*, root=ROOT, overwrite: bool = True) -> dict:
    """Restore durable SQLite, reviewed-media, and SEO state files from Cloudflare R2 `fluxixo` (`state/...`)."""
    root = Path(root).resolve()
    autopilot_url = (os.environ.get('CLOUDFLARE_AUTOPILOT_URL') or DEFAULT_AUTOPILOT_URL).strip().rstrip('/')
    sync_token = os.environ.get('AUTOPILOT_SYNC_TOKEN', '').strip()
    if not (autopilot_url and sync_token):
        return {'restored': 0, 'skipped': True}

    remote_index = _fetch_r2_listing(autopilot_url, sync_token)
    if remote_index is None:
        return {'restored': 0, 'skipped': True}

    allowed_exact = set(STATE_FILE_ALLOWLIST)
    prunable_ids = _prunable_published_ids(root)
    to_download: list[tuple[str, Path, str | None]] = []
    for rel in remote_index:
        if not rel or '..' in rel:
            continue
        is_reviewed = rel.startswith('fluxixo_site/reserve/reviewed-media/') and (
            rel.endswith('/state.json') or rel.endswith('.png') or rel.endswith('.webp')
        )
        if rel not in allowed_exact and not is_reviewed:
            continue
        if is_reviewed and prunable_ids:
            parts = rel.split('/')
            if len(parts) >= 5 and parts[3] in prunable_ids:
                continue
        target = (root / rel).resolve()
        if not target.is_relative_to(root):
            continue
        if target.exists() and not overwrite:
            continue
        imm_digest = _immutable_digest_from_key(rel)
        if imm_digest and target.is_file():
            try:
                local_digest = hashlib.sha256(target.read_bytes()).hexdigest()
                if local_digest == imm_digest:
                    _UPLOADED_DIGESTS[rel] = imm_digest
                    continue
            except OSError:
                pass
        if target.is_file():
            r2_uploaded = _parse_iso_epoch((remote_index.get(rel) or {}).get('uploaded'))
            if r2_uploaded is not None:
                git_epoch = _git_last_commit_epoch(root, rel)
                if git_epoch is not None and git_epoch > r2_uploaded + 2.0:
                    # Preserve newer commits (e.g. manual state resets pushed to git) over older R2 snapshots.
                    continue
        to_download.append((rel, target, imm_digest))

    def _download_one(item: tuple[str, Path, str | None]) -> bool:
        rel, target, _imm = item
        get_req = urllib.request.Request(
            f'{autopilot_url}/api/r2-state/{rel}',
            headers={'Authorization': f'Bearer {sync_token}', 'User-Agent': 'FLUXIXO-R2-Checkpoint/1.0'},
            method='GET',
        )
        try:
            with urllib.request.urlopen(get_req, timeout=40) as resp:
                if resp.status != 200:
                    return False
                body = resp.read()
            if not body:
                return False
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(f'{target.name}.{uuid.uuid4().hex[:8]}.r2tmp')
            tmp.write_bytes(body)
            os.replace(tmp, target)
            _UPLOADED_DIGESTS[rel] = hashlib.sha256(body).hexdigest()
            _REMOTE_R2_SIZES[rel] = len(body)
            return True
        except Exception:
            return False

    restored = 0
    if to_download:
        with ThreadPoolExecutor(max_workers=min(8, len(to_download))) as pool:
            for ok in pool.map(_download_one, to_download):
                if ok:
                    restored += 1
    return {'restored': restored, 'skipped': False}


def _published_catalog_ids(root: Path) -> set[str]:
    cat_path = root / 'fluxixo_site/dist/js/catalog.js'
    if not cat_path.is_file():
        return set()
    try:
        text = cat_path.read_text(encoding='utf-8')
        start = text.find('[')
        end = text.rfind(']')
        if start < 0 or end <= start:
            return set()
        rows = json.loads(text[start:end + 1])
    except Exception:
        return set()
    out: set[str] = set()
    if isinstance(rows, list):
        for item in rows:
            if not isinstance(item, dict):
                continue
            pid = item.get('id')
            if isinstance(pid, str) and pid and '/' not in pid and '\\' not in pid and '..' not in pid:
                out.add(pid)
    return out


def _prunable_published_ids(root: Path) -> set[str]:
    images_dir = root / 'fluxixo_site/dist/assets/images'
    if not images_dir.is_dir():
        return set()
    return {pid for pid in _published_catalog_ids(root) if (images_dir / f'{pid}.webp').is_file()}


def _r2_delete(relative: str, *, autopilot_url: str, sync_token: str) -> bool:
    if not (autopilot_url and sync_token and relative) or '..' in relative:
        return False
    req = urllib.request.Request(
        f'{autopilot_url}/api/r2-state/{relative}',
        headers={'Authorization': f'Bearer {sync_token}', 'User-Agent': 'FLUXIXO-R2-Checkpoint/1.0'},
        method='DELETE',
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            ok = 200 <= resp.status < 300 or resp.status == 404
    except urllib.error.HTTPError as exc:
        ok = exc.code == 404
    except Exception:
        ok = False
    if ok:
        _UPLOADED_DIGESTS.pop(relative, None)
        _REMOTE_R2_SIZES.pop(relative, None)
    return ok


def prune_published_reviewed_media(*, root=ROOT, sync_r2: bool = True) -> dict:
    """Remove local & R2 scratch `reviewed-media/<id>` folders once product assets are live in dist/catalog."""
    root = Path(root).resolve()
    prunable_ids = _prunable_published_ids(root)
    pruned_local_dirs = 0
    pruned_local_files = 0
    freed_bytes = 0
    rev_root = root / 'fluxixo_site/reserve/reviewed-media'
    if rev_root.is_dir() and prunable_ids:
        rev_resolved = rev_root.resolve()
        for pid in sorted(prunable_ids):
            folder = (rev_root / pid).resolve()
            if not folder.is_relative_to(rev_resolved) or folder == rev_resolved or not folder.is_dir():
                continue
            files = [f for f in folder.rglob('*') if f.is_file()]
            fbytes = sum(f.stat().st_size for f in files)
            shutil.rmtree(folder)
            pruned_local_dirs += 1
            pruned_local_files += len(files)
            freed_bytes += fbytes

    pruned_r2_objects = 0
    if sync_r2 and prunable_ids:
        autopilot_url = (os.environ.get('CLOUDFLARE_AUTOPILOT_URL') or DEFAULT_AUTOPILOT_URL).strip().rstrip('/')
        sync_token = os.environ.get('AUTOPILOT_SYNC_TOKEN', '').strip()
        if autopilot_url and sync_token:
            remote_index = _fetch_r2_listing(autopilot_url, sync_token) or {}
            to_delete: list[str] = []
            for rel in remote_index:
                if not rel.startswith('fluxixo_site/reserve/reviewed-media/') or '..' in rel:
                    continue
                parts = rel.split('/')
                if len(parts) >= 5 and parts[3] in prunable_ids:
                    to_delete.append(rel)
            if to_delete:
                workers = min(8, len(to_delete))
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    for ok in pool.map(
                        lambda r: _r2_delete(r, autopilot_url=autopilot_url, sync_token=sync_token),
                        to_delete,
                    ):
                        if ok:
                            pruned_r2_objects += 1

    return {
        'pruned_local_dirs': pruned_local_dirs,
        'pruned_local_files': pruned_local_files,
        'freed_bytes': freed_bytes,
        'pruned_r2_objects': pruned_r2_objects,
    }


def checkpoint(*, root=ROOT, force=False):
    global _LAST_CHECKPOINT_AT
    mode = os.environ.get('FLUXIXO_DURABLE_CHECKPOINT', '').strip().lower()
    if mode not in ('git', 'r2'):
        return
    try:
        min_interval = float(os.environ.get('FLUXIXO_CHECKPOINT_MIN_INTERVAL', '0') or '0')
    except ValueError:
        min_interval = 0.0
    now_mono = time.monotonic()
    if not force and min_interval > 0 and _LAST_CHECKPOINT_AT and (now_mono - _LAST_CHECKPOINT_AT) < min_interval:
        return

    if mode == 'r2':
        sync_state_to_r2(root=root, force=force)
        _LAST_CHECKPOINT_AT = time.monotonic()
        return

    if os.environ.get('GITHUB_ACTIONS') != 'true' or os.environ.get('GITHUB_REF') != 'refs/heads/main':
        raise CheckpointUnavailable('checkpoint_requires_trusted_main_job')
    root = Path(root).resolve()
    paths = _collect_state_paths(root, git_compat=True)
    if not paths:
        return
    payload = b'\0'.join(p.encode('utf-8') for p in paths) + b'\0'

    def git(*args, data=None, allowed=(0,)):
        try:
            result = subprocess.run(
                ['git', *args], cwd=root, input=data,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120,
            )
        except (OSError, subprocess.SubprocessError):
            raise CheckpointUnavailable('checkpoint_unavailable') from None
        if result.returncode not in allowed:
            raise CheckpointUnavailable('checkpoint_unavailable')
        return result.returncode

    git('add', '-f', '--pathspec-from-file=-', '--pathspec-file-nul', data=payload)
    changed = git(
        'diff', '--cached', '--quiet', '--',
        'data/fluxixo_pending.sqlite3',
        'data/fluxixo_gemini_usage.sqlite3',
        'data/fluxixo_free_search.sqlite3',
        'data/fluxixo_cf_image_usage.sqlite3',
        'fluxixo_site/reserve/reviewed-media',
        allowed=(0, 1),
    )
    if changed:
        git(
            'commit', '--only', '-m', 'chore(fluxixo): checkpoint AI retry state [skip ci]',
            '--pathspec-from-file=-', '--pathspec-file-nul', data=payload,
        )
    for attempt in range(3):
        try:
            git('push', 'origin', 'HEAD:main')
            _LAST_CHECKPOINT_AT = time.monotonic()
            return
        except CheckpointUnavailable:
            if attempt == 2:
                raise
            time.sleep(1.5 * (attempt + 1))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--restore-r2', action='store_true', help='Restore durable state files from Cloudflare R2')
    parser.add_argument('--sync-r2', action='store_true', help='Upload durable state files to Cloudflare R2')
    parser.add_argument('--prune-published', action='store_true', help='Remove reviewed-media scratch folders for already-published catalog items')
    parser.add_argument('--no-r2', action='store_true', help='Skip remote R2 deletes during --prune-published')
    args = parser.parse_args()
    if args.prune_published:
        print(json.dumps(prune_published_reviewed_media(sync_r2=not args.no_r2)))
        return 0
    if args.restore_r2:
        print(json.dumps(restore_state_from_r2(overwrite=True)))
        return 0
    if args.sync_r2:
        print(json.dumps(sync_state_to_r2(force=True)))
        return 0
    checkpoint(force=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
