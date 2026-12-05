"""Unit tests for the 4-stage AI visual cutout brain, SEO pipeline hardening, and parallel R2 state sync."""
from __future__ import annotations

from io import BytesIO
import json
import os
from pathlib import Path
import random
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'fluxixo_site' / 'tools'
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import ai_seo  # noqa: E402
import check_texts  # noqa: E402
from fluxixo_ai import autonomous, cf_image_budget, discovery_curator, image_studio, pending_products, reviewed_media, state_checkpoint  # noqa: E402


def _png_bytes(img: Image.Image) -> bytes:
    buf = BytesIO()
    img.save(buf, format='PNG')
    return buf.getvalue()


def _solid_studio_photo(seed_idx: int, *, dirty_bg: bool = False) -> bytes:
    bg = (70, 120, 165, 255) if dirty_bg else (255, 255, 255, 255)
    im = Image.new('RGBA', (720, 720), bg)
    d = ImageDraw.Draw(im)
    if dirty_bg:
        for x in range(0, 720, 80):
            d.line((x, 0, x + 40, 720), fill=(95, 148, 195, 255), width=6)
    rng = random.Random(200 + seed_idx * 19)
    d.rounded_rectangle((140, 140, 580, 580), radius=36, fill=(35 + seed_idx * 35, 65, 130, 255), outline=(25, 28, 34, 255), width=14)
    for _ in range(320):
        px = rng.randrange(160, 540)
        py = rng.randrange(160, 540)
        d.rectangle((px, py, px + 26, py + 26), fill=(rng.randrange(60, 235), rng.randrange(50, 220), rng.randrange(40, 210), 255))
    return _png_bytes(im)


def _good_cutout(seed_idx: int) -> Image.Image:
    im = Image.new('RGBA', (1254, 1254), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    rng = random.Random(700 + seed_idx * 23)
    d.rounded_rectangle((220, 220, 1034, 1034), radius=48, fill=(45 + seed_idx * 40, 80, 150, 255))
    for _ in range(750):
        x = rng.randrange(240, 990)
        y = rng.randrange(240, 990)
        d.rectangle((x, y, x + 38, y + 38), fill=(rng.randrange(50, 230), rng.randrange(45, 215), rng.randrange(40, 220), 255))
    return im


def _approved_review() -> dict:
    return {
        'accepted': True, 'identity': True, 'shape': True, 'completeness': True,
        'color': True, 'markings': True, 'role': True, 'quality': True, 'distinct': True,
        'material_defects': [], 'reasons': [],
    }


class VisualBrainAndCutoutTests(unittest.TestCase):
    def test_clear_white_studio_holes_clears_dark_cable_pocket_and_preserves_white_body(self):
        # Dark frame with an enclosed white pocket inside -> pocket must become transparent.
        dark_loop = Image.new('RGBA', (240, 240), (0, 0, 0, 0))
        d = ImageDraw.Draw(dark_loop)
        d.rectangle((40, 40, 200, 200), fill=(25, 25, 28, 255))
        d.rectangle((80, 80, 160, 160), fill=(254, 254, 254, 255))
        cleaned_dark = image_studio.clean_white_holes_and_shadows(dark_loop, has_white_body=False)
        self.assertEqual(0, cleaned_dark.getpixel((120, 120))[3])
        self.assertEqual(255, cleaned_dark.getpixel((55, 55))[3])

        # Light grey-bordered white appliance -> enclosed panel must stay opaque when has_white_body=True.
        white_unit = Image.new('RGBA', (240, 240), (0, 0, 0, 0))
        dw = ImageDraw.Draw(white_unit)
        dw.rectangle((40, 40, 200, 200), fill=(215, 218, 222, 255))
        dw.rectangle((80, 80, 160, 160), fill=(252, 252, 252, 255))
        cleaned_white = image_studio.clean_white_holes_and_shadows(white_unit, has_white_body=True)
        self.assertEqual(255, cleaned_white.getpixel((120, 120))[3])

    def test_decontaminate_alpha_edges_removes_white_bleed_halo(self):
        im = Image.new('RGBA', (20, 20), (0, 0, 0, 0))
        # Simulate a 50% black edge pixel blended with pure white studio background -> rgb=(128,128,128), alpha=128
        im.putpixel((10, 10), (128, 128, 128, 128))
        out = image_studio.decontaminate_alpha_edges(im, bg_rgb=(255, 255, 255))
        r, g, b, a = out.getpixel((10, 10))
        self.assertEqual(128, a)
        self.assertLessEqual(max(r, g, b), 10)

    def test_local_first_hybrid_succeeds_without_cloudflare_deadlock(self):
        assets = {
            f'https://ae01.alicdn.com/kf/item{i}.png': _solid_studio_photo(i, dirty_bg=True)
            for i in range(4)
        }
        cand = {
            'product_id': '999001', 'title': 'Articulated inspection scope',
            'image_url': next(iter(assets)), 'image_urls': list(assets),
        }

        def exhausted_budget(*_a):
            raise cf_image_budget.BudgetExhausted('cf_image_daily_budget', 99999.0)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idx = {'n': 0}

            def fake_comp(_raw, **_kw):
                idx['n'] += 1
                return _good_cutout(idx['n'])

            prep = reviewed_media.ReviewedMediaPreparer(
                root / 'cache',
                source_loader=assets.__getitem__,
                reviewer=lambda *a, **k: _approved_review(),
                compositor=fake_comp,
                generator=lambda **_kw: self.fail('local_first must succeed without calling FLUX.2'),
                generation_budget=exhausted_budget,
                hybrid_mode=True,
                local_first=True,
            )
            stage = root / 'stage'
            stage.mkdir()
            media = prep.prepare(cand, 'auto-999001', stage)
            self.assertTrue(reviewed_media.verify_review_bindings(media))
            self.assertEqual(3, idx['n'])

    def test_vision_gallery_planner_ranks_roles_and_rejects_broken_galleries(self):
        assets = {
            f'https://ae01.alicdn.com/kf/g{i}.png': _solid_studio_photo(i + 10)
            for i in range(4)
        }
        cand = {
            'product_id': '999002', 'title': 'Smart coffee grinder',
            'image_url': next(iter(assets)), 'image_urls': list(assets),
        }

        # Case 1: Planner marks photos cleanly -> picks index 3 for hero, 2 for application, 1 for result, skipping index 0 collage.
        chosen_urls = []

        def fake_plan(_title, _photos):
            return {
                'has_white_or_light_body': False,
                'usable_count': 3,
                'photos': [
                    {'index': 0, 'score': 1.5, 'background_type': 'collage_or_promo', 'has_text_overlay': True,
                     'is_cropped': False, 'same_variant': True, 'best_role': 'reject', 'reason': 'promo collage'},
                    {'index': 1, 'score': 8.2, 'background_type': 'lifestyle', 'has_text_overlay': False,
                     'is_cropped': False, 'same_variant': True, 'best_role': 'result', 'reason': 'clean result'},
                    {'index': 2, 'score': 8.5, 'background_type': 'lifestyle', 'has_text_overlay': False,
                     'is_cropped': False, 'same_variant': True, 'best_role': 'application', 'reason': 'clean action'},
                    {'index': 3, 'score': 9.4, 'background_type': 'white_studio', 'has_text_overlay': False,
                     'is_cropped': False, 'same_variant': True, 'best_role': 'hero', 'reason': 'clean hero'},
                ],
            }

        def record_reviewer(_src, _out, **ctx):
            chosen_urls.append((ctx['role'], len(chosen_urls)))
            return _approved_review()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idx = {'n': 0}

            def next_cutout(_raw, **_kw):
                idx['n'] += 1
                return _good_cutout(idx['n'] + 20)

            prep = reviewed_media.ReviewedMediaPreparer(
                root / 'cache1',
                source_loader=assets.__getitem__,
                reviewer=record_reviewer,
                planner=fake_plan,
                compositor=next_cutout,
            )
            stage = root / 'stage1'
            stage.mkdir()
            media = prep.prepare(cand, 'auto-999002', stage)
            urls = [f['source_url'] for f in media['media_review']['frames']]
            self.assertEqual([
                'https://ae01.alicdn.com/kf/g3.png',
                'https://ae01.alicdn.com/kf/g2.png',
                'https://ae01.alicdn.com/kf/g1.png',
            ], urls)

        # Case 2: Fewer than 3 usable photos fast-fails cleanly with MediaStopped('insufficient_clean_gallery').
        def bad_plan(_title, _photos):
            return {
                'has_white_or_light_body': False,
                'usable_count': 1,
                'photos': [
                    {'index': 0, 'score': 8.0, 'background_type': 'white_studio', 'same_variant': True, 'best_role': 'hero'},
                    {'index': 1, 'score': 1.0, 'background_type': 'collage_or_promo', 'same_variant': True, 'best_role': 'reject'},
                    {'index': 2, 'score': 2.0, 'background_type': 'collage_or_promo', 'same_variant': True, 'best_role': 'reject'},
                    {'index': 3, 'score': 1.5, 'background_type': 'white_studio', 'same_variant': False, 'best_role': 'reject'},
                ],
            }

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prep2 = reviewed_media.ReviewedMediaPreparer(
                root / 'cache2',
                source_loader=assets.__getitem__,
                reviewer=lambda *a, **k: self.fail('must stop before per-slot review'),
                planner=bad_plan,
                compositor=lambda _raw, **_kw: self.fail('must stop before compositing'),
            )
            stage2 = root / 'stage2'
            stage2.mkdir()
            with self.assertRaises(reviewed_media.MediaStopped) as err:
                prep2.prepare(cand, 'auto-999002', stage2)
            self.assertEqual('insufficient_clean_gallery', err.exception.code)


class SeoAndStateHardeningTests(unittest.TestCase):
    def test_check_texts_accepts_technical_units_and_rejects_english_words(self):
        probs_ok = []
        check_texts.check_string('Сканер 400-1000 nm с LiFePO4, BLE и CNC-корпусом до 12000 rpm.', 'ru', 'ru.description', probs_ok)
        self.assertEqual([], probs_ok)
        probs_he_ok = []
        check_texts.check_string('בדיקת שדות בעזרת חיישן CNC עד 20 kPa ותאורת LED.', 'he', 'he.description', probs_he_ok)
        self.assertEqual([], probs_he_ok)
        probs_bad = []
        check_texts.check_string('Удобный wireless фонарь для работы.', 'ru', 'ru.description', probs_bad)
        self.assertTrue(probs_bad)

    def test_numeric_units_glued_and_pre_lint_normalizer(self):
        units = ai_seo._numeric_units('Automatic220V Mini Welder MMA120A 1200W 220VAC')
        self.assertTrue({'220v', '120a', '1200w'} <= units)

        self.assertEqual(
            "Appareil compact\u00a0: vérifiez la prise d'alimentation\u00a0!",
            ai_seo._pre_lint_normalize_text('Appareil compact: vérifiez la prise de alimentation!', 'fr', is_sentence=True),
        )
        self.assertEqual(
            'Revisa el ajuste. ¿Cómo se calibra?',
            ai_seo._pre_lint_normalize_text('Revisa el ajuste . Cómo se calibra?', 'es', is_sentence=True),
        )

    def test_parallel_r2_sync_skips_matching_immutables(self):
        img_bytes = b'immutable-cutout-bytes'
        import hashlib
        digest = hashlib.sha256(img_bytes).hexdigest()
        rel_img = f'fluxixo_site/reserve/reviewed-media/auto-1/hero-{digest}.webp'
        rel_db = 'data/fluxixo_pending.sqlite3'

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / rel_img).parent.mkdir(parents=True, exist_ok=True)
            (root / rel_img).write_bytes(img_bytes)
            (root / 'data').mkdir(parents=True, exist_ok=True)
            (root / rel_db).write_bytes(b'sqlite-bytes')

            puts = []

            class FakeResp:
                def __init__(self, status=200, body=b'{}'):
                    self.status = status
                    self._body = body

                def read(self, *_a):
                    return self._body

                def __enter__(self):
                    return self

                def __exit__(self, *_a):
                    return None

            def fake_urlopen(req, timeout=30):
                if req.get_method() == 'GET' and req.full_url.endswith('/api/r2-state'):
                    listing = {'objects': [{'key': rel_img, 'size': len(img_bytes)}]}
                    return FakeResp(200, json.dumps(listing).encode('utf-8'))
                if req.get_method() == 'PUT':
                    puts.append(req.full_url)
                    return FakeResp(200, b'{"ok":true}')
                raise AssertionError(f'unexpected request: {req.get_method()} {req.full_url}')

            state_checkpoint._UPLOADED_DIGESTS.clear()
            state_checkpoint._REMOTE_R2_SIZES.clear()
            with patch.dict(os.environ, {'AUTOPILOT_SYNC_TOKEN': 'tok', 'CLOUDFLARE_API_TOKEN': ''}, clear=False), \
                 patch('urllib.request.urlopen', side_effect=fake_urlopen):
                res = state_checkpoint.sync_state_to_r2(root=root, force=True)
            self.assertEqual(2, res['checked'])
            self.assertEqual(1, res['uploaded'])
            self.assertTrue(puts[0].endswith(rel_db))

    def test_restore_r2_preserves_newer_git_commits(self):
        rel_db = 'data/fluxixo_pending.sqlite3'
        rel_newer_r2 = 'data/fluxixo_gemini_usage.sqlite3'
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / '.git').mkdir()
            (root / 'data').mkdir()
            (root / rel_db).write_bytes(b'newer-git-state')
            (root / rel_newer_r2).write_bytes(b'older-git-state')

            class FakeResp:
                def __init__(self, status=200, body=b'{}'):
                    self.status = status
                    self._body = body

                def read(self, *_a):
                    return self._body

                def __enter__(self):
                    return self

                def __exit__(self, *_a):
                    return None

            def fake_urlopen(req, timeout=30):
                if req.get_method() == 'GET' and req.full_url.endswith('/api/r2-state'):
                    listing = {
                        'objects': [
                            {'key': rel_db, 'bytes': 99, 'uploaded': '2026-12-05T14:00:00Z'},
                            {'key': rel_newer_r2, 'bytes': 99, 'uploaded': '2026-12-05T14:30:00Z'},
                        ]
                    }
                    return FakeResp(200, json.dumps(listing).encode('utf-8'))
                if req.get_method() == 'GET' and req.full_url.endswith(f'/api/r2-state/{rel_newer_r2}'):
                    return FakeResp(200, b'fresh-r2-state')
                raise AssertionError(f'unexpected request: {req.get_method()} {req.full_url}')

            git_epochs = {
                rel_db: 1796480400.0,       # 2026-12-05T14:20:00Z -> strictly newer than R2 14:00
                rel_newer_r2: 1796479200.0, # 2026-12-05T14:00:00Z -> older than R2 14:30
            }
            with patch.dict(os.environ, {'AUTOPILOT_SYNC_TOKEN': 'tok'}, clear=False), \
                 patch('urllib.request.urlopen', side_effect=fake_urlopen), \
                 patch.object(state_checkpoint, '_git_last_commit_epoch', side_effect=lambda _r, p: git_epochs.get(p)):
                res = state_checkpoint.restore_state_from_r2(root=root)

            self.assertFalse(res['skipped'])
            self.assertEqual(1, res['restored'])
            self.assertEqual(b'newer-git-state', (root / rel_db).read_bytes())
            self.assertEqual(b'fresh-r2-state', (root / rel_newer_r2).read_bytes())

    def test_pending_release_budget_deferrals_unlocks_cf_items(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / 'pending.sqlite3'
            q = pending_products.PendingProducts(db_path)
            q.put({'product_id': '999001', 'title': 'Device A', 'image_urls': ['https://ae01.alicdn.com/kf/a.jpg']}, now=100)
            q.defer('999001', 'cf_image_daily_budget', retry_at=999999, now=100)
            self.assertIsNone(q.claim(now=200))
            released = q.release_budget_deferrals(('cf_image_daily_budget', 'cf_image_unavailable'))
            self.assertEqual(1, released)
            claimed = q.claim(now=200)
            self.assertIsNotNone(claimed)
            self.assertEqual('999001', claimed['product_id'])

    def test_discover_curated_uses_relaxed_judge_threshold(self):
        seen_thresholds = []

        def spy_judge(cands, existing, *, min_score=7.5):
            seen_thresholds.append(min_score)
            return cands

        seed = discovery_curator.CURATED_RARE_QUERIES[0]
        raw = {
            'product_id': '88800999',
            'product_title': f"Precision {' '.join(g[0] for g in seed['groups'])} Studio Kit",
            'product_detail_url': 'https://www.aliexpress.com/item/88800999.html',
            'product_main_image_url': 'https://ae-pic-a1.aliexpress-media.com/kf/Sabc.jpg',
            'product_small_image_urls': {'string': [
                'https://ae-pic-a1.aliexpress-media.com/kf/Sabc.jpg',
                'https://ae-pic-a1.aliexpress-media.com/kf/Sabd.jpg',
                'https://ae-pic-a1.aliexpress-media.com/kf/Sabe.jpg',
            ]},
            'target_sale_price': '85.00',
            'target_sale_price_currency': 'USD',
            'evaluate_rate': '98.0%',
            'lastest_volume': 50,
            'commission_rate': '7.0%',
        }

        def fake_call(method, params):
            key = method.replace('.', '_') + '_response'
            if method == autonomous.DETAIL or method == autonomous.QUERY:
                return {key: {'resp_result': {'resp_code': '200', 'result': {'products': {'product': [raw]}}}}}
            if method == 'aliexpress.affiliate.link.generate':
                return {key: {'resp_result': {'resp_code': '200', 'result': {'promotion_links': {'promotion_link': [
                    {'source_value': params['source_values'], 'promotion_link': 'https://s.click.aliexpress.com/e/_ok99'}
                ]}}}}}
            return {}

        from datetime import datetime, timezone
        with patch.object(discovery_curator, 'judge_candidates_uniqueness', side_effect=spy_judge), \
             patch.object(discovery_curator, 'presearch_exclusivity_check', return_value=(True, 'ok', {'score': 10.0, 'presearch': {'checked': False, 'status': 'local_only'}})):
            picks = autonomous.discover(
                fake_call, [], 1, datetime(2026, 12, 5, 15, 0, tzinfo=timezone.utc),
                seeds=[seed], use_curated_pool=False, check_all_markets=False, use_ai_judge=True,
            )
        self.assertEqual(1, len(picks))
        self.assertEqual([6.0], seen_thresholds)

    def test_hybrid_partial_gallery_synthesizes_secondary_angles_from_clean_hero_ref(self):
        clean_hero = _solid_studio_photo(31)
        promo1 = _solid_studio_photo(32, dirty_bg=True)
        promo2 = _solid_studio_photo(33, dirty_bg=True)
        assets = {
            'https://ae01.alicdn.com/kf/hero.png': clean_hero,
            'https://ae01.alicdn.com/kf/promo1.png': promo1,
            'https://ae01.alicdn.com/kf/promo2.png': promo2,
        }
        cand = {
            'product_id': '999004',
            'title': 'Electric vacuum coffee canister',
            'image_url': 'https://ae01.alicdn.com/kf/hero.png',
            'image_urls': list(assets),
        }

        def partial_plan(_title, _photos):
            return {
                'has_white_or_light_body': False,
                'usable_count': 1,
                'photos': [
                    {'index': 0, 'score': 8.8, 'background_type': 'white_studio', 'same_variant': True, 'best_role': 'hero'},
                    {'index': 1, 'score': 2.0, 'background_type': 'collage_or_promo', 'same_variant': True, 'best_role': 'reject'},
                    {'index': 2, 'score': 2.5, 'background_type': 'collage_or_promo', 'same_variant': True, 'best_role': 'reject'},
                ],
            }

        gen_sources = []
        n = {'i': 0}

        def fake_gen(*, source, title, role, feedback='', model='9b'):
            gen_sources.append((role, source))
            n['i'] += 1
            return _good_cutout(n['i'] + 40)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prep = reviewed_media.ReviewedMediaPreparer(
                root / 'cache',
                source_loader=assets.__getitem__,
                reviewer=lambda *_a, **_k: _approved_review(),
                planner=partial_plan,
                compositor=lambda _raw, **_k: _good_cutout(50),
                generator=fake_gen,
                generation_budget=lambda *_a: True,
                hybrid_mode=True,
                local_first=True,
            )
            stage = root / 'stage'
            stage.mkdir()
            media = prep.prepare(cand, 'auto-999004', stage)
            self.assertEqual(3, len(media['media_review']['frames']))
            self.assertEqual(['application', 'result'], [r for r, _s in gen_sources])
            # Both secondary generations must use the clean hero bytes, never the promo collages!
            self.assertTrue(all(len(s) > 0 for _r, s in gen_sources))
            saved_state = json.loads((root / 'cache' / 'auto-999004' / 'state.json').read_text(encoding='utf-8'))
            hero_ref_bytes = (root / 'cache' / 'auto-999004' / saved_state['slots'][0]['source_file']).read_bytes()
            self.assertTrue(all(s == hero_ref_bytes for _r, s in gen_sources))

    def test_discover_falls_back_to_eligible_when_ai_judge_filters_all(self):
        seed = discovery_curator.CURATED_RARE_QUERIES[0]
        raw = {
            'product_id': '88801001',
            'product_title': f"Precision {' '.join(g[0] for g in seed['groups'])} Studio Kit",
            'product_detail_url': 'https://www.aliexpress.com/item/88801001.html',
            'product_main_image_url': 'https://ae-pic-a1.aliexpress-media.com/kf/Sabc.jpg',
            'product_small_image_urls': {'string': [
                'https://ae-pic-a1.aliexpress-media.com/kf/Sabc.jpg',
                'https://ae-pic-a1.aliexpress-media.com/kf/Sabd.jpg',
                'https://ae-pic-a1.aliexpress-media.com/kf/Sabe.jpg',
            ]},
            'target_sale_price': '85.00',
            'target_sale_price_currency': 'USD',
            'evaluate_rate': '98.0%',
            'lastest_volume': 50,
            'commission_rate': '7.0%',
        }

        def fake_call(method, params):
            key = method.replace('.', '_') + '_response'
            if method == autonomous.DETAIL or method == autonomous.QUERY:
                return {key: {'resp_result': {'resp_code': '200', 'result': {'products': {'product': [raw]}}}}}
            if method == 'aliexpress.affiliate.link.generate':
                return {key: {'resp_result': {'resp_code': '200', 'result': {'promotion_links': {'promotion_link': [
                    {'source_value': params['source_values'], 'promotion_link': 'https://s.click.aliexpress.com/e/_ok1001'}
                ]}}}}}
            return {}

        from datetime import datetime, timezone
        with patch.object(discovery_curator, 'judge_candidates_uniqueness', return_value=[]), \
             patch.object(discovery_curator, 'presearch_exclusivity_check', return_value=(True, 'ok', {'score': 10.0, 'presearch': {'checked': False, 'status': 'local_only'}})):
            picks = autonomous.discover(
                fake_call, [], 1, datetime(2026, 12, 5, 15, 0, tzinfo=timezone.utc),
                seeds=[seed], use_curated_pool=False, check_all_markets=False, use_ai_judge=True,
            )
        self.assertEqual(['88801001'], [p['product_id'] for p in picks])

    def test_prune_published_reviewed_media_cleans_local_and_r2_and_blocks_resurrection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'fluxixo_site/dist/js').mkdir(parents=True)
            (root / 'fluxixo_site/dist/assets/images').mkdir(parents=True)
            (root / 'fluxixo_site/dist/js/catalog.js').write_text(
                'window.FLUXIXO_CATALOG = ' + json.dumps([
                    {'id': 'auto-1001', 'name': 'Published With Asset'},
                    {'id': 'auto-1002', 'name': 'Published Missing Asset'},
                ]) + ';',
                encoding='utf-8',
            )
            (root / 'fluxixo_site/dist/assets/images/auto-1001.webp').write_bytes(b'webp')

            for pid in ('auto-1001', 'auto-1002', 'auto-pending'):
                d = root / 'fluxixo_site/reserve/reviewed-media' / pid
                d.mkdir(parents=True)
                (d / 'state.json').write_text('{"status":"waiting"}', encoding='utf-8')
                (d / f'hero-{"a"*64}.webp').write_bytes(b'cutout')

            deleted_urls = []
            restored_urls = []

            class FakeResp:
                def __init__(self, status=200, body=b'{}'):
                    self.status = status
                    self._body = body

                def read(self, *_a):
                    return self._body

                def __enter__(self):
                    return self

                def __exit__(self, *_a):
                    return None

            def fake_urlopen(req, timeout=30):
                m = req.get_method()
                if m == 'GET' and req.full_url.endswith('/api/r2-state'):
                    objs = [
                        {'key': 'fluxixo_site/reserve/reviewed-media/auto-1001/state.json', 'bytes': 20},
                        {'key': f'fluxixo_site/reserve/reviewed-media/auto-1001/hero-{"a"*64}.webp', 'bytes': 6},
                        {'key': 'fluxixo_site/reserve/reviewed-media/auto-1002/state.json', 'bytes': 20},
                        {'key': 'fluxixo_site/reserve/reviewed-media/auto-pending/state.json', 'bytes': 20},
                    ]
                    return FakeResp(200, json.dumps({'objects': objs}).encode('utf-8'))
                if m == 'DELETE':
                    deleted_urls.append(req.full_url)
                    return FakeResp(200, b'{"ok":true}')
                if m == 'GET':
                    restored_urls.append(req.full_url)
                    return FakeResp(200, b'{"status":"waiting"}')
                raise AssertionError(f'unexpected: {m} {req.full_url}')

            with patch.dict(os.environ, {'AUTOPILOT_SYNC_TOKEN': 'tok'}, clear=False), \
                 patch('urllib.request.urlopen', side_effect=fake_urlopen):
                prune_res = state_checkpoint.prune_published_reviewed_media(root=root, sync_r2=True)
                rest_res = state_checkpoint.restore_state_from_r2(root=root)

            self.assertEqual(1, prune_res['pruned_local_dirs'])
            self.assertEqual(2, prune_res['pruned_local_files'])
            self.assertEqual(2, prune_res['pruned_r2_objects'])
            self.assertFalse((root / 'fluxixo_site/reserve/reviewed-media/auto-1001').exists())
            self.assertTrue((root / 'fluxixo_site/reserve/reviewed-media/auto-1002').exists())
            self.assertTrue((root / 'fluxixo_site/reserve/reviewed-media/auto-pending').exists())
            self.assertTrue(all('auto-1001' in u for u in deleted_urls))
            self.assertFalse(any('auto-1001' in u for u in restored_urls))
            self.assertEqual(2, rest_res['restored'])

    def test_worker_r2_state_listing_uses_cursor_pagination(self):
        worker_src = (ROOT / 'cloudflare_autopilot/src/index.js').read_text(encoding='utf-8')
        start = worker_src.index('async function handleR2State')
        snippet = worker_src[start:start + 1800]
        self.assertIn('listed?.truncated', snippet)
        self.assertIn('listed.cursor', snippet)
        self.assertIn('cursor', snippet)

    def test_gemini_creative_director_passes_bespoke_brief_and_rejects_cropped_fragments(self):
        hero_img = _solid_studio_photo(61)
        app_img = _solid_studio_photo(62)
        cropped_handle = _solid_studio_photo(63, dirty_bg=True)
        assets = {
            'https://ae01.alicdn.com/kf/fridge_hero.png': hero_img,
            'https://ae01.alicdn.com/kf/fridge_open.png': app_img,
            'https://ae01.alicdn.com/kf/fridge_handle_crop.png': cropped_handle,
        }
        cand = {
            'product_id': '999010',
            'title': '8L Alpicool Portable Car Compressor Fridge 12V',
            'image_url': 'https://ae01.alicdn.com/kf/fridge_hero.png',
            'image_urls': list(assets),
        }

        def director_plan(_title, _photos):
            return {
                'has_white_or_light_body': True,
                'product_visual_spec': 'Light beige 8L compressor fridge with dark charcoal lower vent base and digital LED panel.',
                'cutout_risks': 'Light beige housing near white studio background; black U-handle loop.',
                'role_prompts': {
                    'hero': 'Front three-quarter view of complete 8L beige-and-charcoal car fridge with full handle.',
                    'application': 'Open top lid showing clean white insulated interior compartment.',
                    'result': 'Three-quarter full-unit shot highlighting the lower digital LED temperature readout and side 12V port.',
                },
                'usable_count': 2,
                'photos': [
                    {'index': 0, 'score': 9.0, 'background_type': 'white_studio', 'is_cropped': False, 'same_variant': True, 'best_role': 'hero'},
                    {'index': 1, 'score': 8.5, 'background_type': 'white_studio', 'is_cropped': False, 'same_variant': True, 'best_role': 'application'},
                    {'index': 2, 'score': 6.0, 'background_type': 'white_studio', 'is_cropped': True, 'same_variant': True, 'best_role': 'result', 'reason': 'cropped corner/handle'},
                ],
            }

        gen_calls = []
        cut_n = {'i': 0}

        def next_cut(_raw, **_k):
            cut_n['i'] += 1
            return _good_cutout(70 + cut_n['i'])

        def fake_gen(*, source, title, role, feedback='', model='9b', visual_spec='', role_prompt=''):
            gen_calls.append({
                'role': role, 'source': source, 'visual_spec': visual_spec, 'role_prompt': role_prompt,
            })
            return _good_cutout(85)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prep = reviewed_media.ReviewedMediaPreparer(
                root / 'cache',
                source_loader=assets.__getitem__,
                reviewer=lambda *_a, **_k: _approved_review(),
                planner=director_plan,
                compositor=next_cut,
                generator=fake_gen,
                generation_budget=lambda *_a: True,
                hybrid_mode=True,
                local_first=True,
            )
            stage = root / 'stage'
            stage.mkdir()
            media = prep.prepare(cand, 'auto-999010', stage)
            self.assertEqual(3, len(media['media_review']['frames']))
            self.assertEqual(1, len(gen_calls))
            self.assertEqual('result', gen_calls[0]['role'])
            self.assertIn('Light beige 8L compressor fridge', gen_calls[0]['visual_spec'])
            self.assertIn('Avoid: Light beige housing', gen_calls[0]['visual_spec'])
            self.assertIn('digital LED temperature readout', gen_calls[0]['role_prompt'])
            saved = json.loads((root / 'cache/auto-999010/state.json').read_text(encoding='utf-8'))
            hero_ref = (root / 'cache/auto-999010' / saved['slots'][0]['source_file']).read_bytes()
            self.assertEqual(hero_ref, gen_calls[0]['source'])
            self.assertIn('role_prompts', saved['gallery_plan'])

        # Confirm _default_reviewer explicitly rejects floating detached handles / erased main bodies.
        captured = {}
        def spy_call(system_prompt, user_prompt, **_kw):
            captured['system'] = system_prompt
            return _approved_review()

        from fluxixo_ai import gemini_client
        sample_png = _solid_studio_photo(80)
        with patch.object(gemini_client, 'call_json', side_effect=spy_call):
            reviewed_media._default_reviewer(
                sample_png, sample_png, title='8L Car Fridge', role='result', identity_source=sample_png,
            )
        self.assertIn('floating detached handles', captured['system'])

    def test_same_angle_recolored_duplicate_rejected(self):
        from PIL import ImageEnhance
        from fluxixo_ai import image_studio

        base = _good_cutout(1)
        rgb = base.convert('RGB')
        # Recolor / slightly brighten same pose so sha256 and RGB hash diverge while silhouette stays identical
        toned_rgb = ImageEnhance.Brightness(ImageEnhance.Color(rgb).enhance(0.55)).enhance(1.12)
        recolored = toned_rgb.convert('RGBA')
        recolored.putalpha(base.getchannel('A'))
        distinct = _good_cutout(2)

        h_base = image_studio.compute_perceptual_hashes(base)
        h_recolored = image_studio.compute_perceptual_hashes(recolored)
        h_distinct = image_studio.compute_perceptual_hashes(distinct)

        self.assertTrue(reviewed_media._is_same_angle_frame(h_recolored, [h_base]))
        self.assertFalse(reviewed_media._is_same_angle_frame(h_distinct, [h_base]))

        captured = {}

        def spy_call(system_prompt, user_prompt, **_kw):
            captured['system'] = system_prompt
            return _approved_review()

        from fluxixo_ai import gemini_client
        sample_png = _solid_studio_photo(80)
        with patch.object(gemini_client, 'call_json', side_effect=spy_call):
            reviewed_media._default_reviewer(
                sample_png, sample_png, title='8L Car Fridge', role='result', identity_source=sample_png,
            )
        self.assertIn('slightly altered lighting, color tone, contrast or display digits', captured['system'])


if __name__ == '__main__':
    unittest.main()
