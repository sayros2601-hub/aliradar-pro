"""Regression tests for the 1/day autoposting, unit parser, border-stripper, and 6-lang editorial gate."""
from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'fluxixo_site/tools'
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import ai_seo  # noqa: E402
from fluxixo_ai import daily_schedule, reviewed_media  # noqa: E402


class AutopostingOverhaulTests(unittest.TestCase):
    def test_numeric_units_ignores_spanish_portuguese_range_preposition(self):
        self.assertEqual({'32mm', '3.2mm'}, ai_seo._numeric_units('Llave de 8 a 32 mm y puntas de 3,2 mm'))
        self.assertEqual({'230v'}, ai_seo._numeric_units('Prise 230 V'))
        self.assertEqual({'5a'}, ai_seo._numeric_units('Salida 5A estable'))

    def test_validate_product_editorial_catches_cross_language_leaks(self):
        valid = {
            lang: {
                'who': 'x' * 95 + '.',
                'skip': 'x' * 85 + '.',
                'compare': 'x' * 85 + '.',
                'check': ['c' * 40 + '.', 'd' * 40 + '.', 'e' * 40 + '.'],
            }
            for lang in ai_seo.LANGS
        }
        valid['ru'] = {
            'who': 'Подходит для домашней мастерской и выездного ремонта узких креплений без громоздкого стационарного инструмента на верстаке.',
            'skip': 'Не подойдёт для крупногабаритного промышленного крепежа или ударных гайковёртов с высоким крутящим моментом на СТО.',
            'compare': 'В отличие от тяжёлых разводных ключей, набор из хром-ванадиевой стали занимает меньше места и точнее фиксирует грани.',
            'check': [
                'Проверьте рабочий диапазон в миллиметрах в таблице размеров продавца.',
                'Уточните наличие чехла или пластикового держателя в выбранной комплектации.',
                'Сравните толщину губок, если работаете в узких нишах под капотом.',
            ],
        }
        valid['en'] = {
            'who': 'Built for apartment repairs, bike maintenance, and compact toolkits where carrying full wrench rolls stays impractical.',
            'skip': 'Skip it for seized axle nuts or rusted suspension bolts needing long breaker bars and heavy torque.',
            'compare': 'Unlike chunky adjustable wrenches that slip on tight fasteners, fixed metric openings seat cleanly around hex flats.',
            'check': [
                'Confirm the full millimeter size span printed on the seller specification chart.',
                'Check whether a fabric pouch or storage rack ships with the selected kit.',
                'Compare jaw depth if you plan to reach recessed fittings.',
            ],
        }
        valid['es'] = {
            'who': 'Ideal para arreglos en casa, ajustes en bicicleta y estuches compactos donde cargar cajas grandes de llaves estorba demasiado.',
            'skip': 'Evita este juego si trabajas con tuercas oxidadas de eje pesado o tornillería industrial que exige manerales largos.',
            'compare': 'A diferencia de un perico ajustable que suele patinar bajo esfuerzo, la medida fija apoya firme en cada cara del tornillo.',
            'check': [
                'Revisa el rango completo en milímetros dentro de las variantes de la publicación.',
                'Confirma si la opción elegida incluye funda enrollable o soporte organizador.',
                'Verifica el largo total del mango antes de usarla en espacios reducidos.',
            ],
        }
        valid['pt'] = {
            'who': 'Indicado para reparos domésticos, ajustes de bicicleta e kits enxutos onde carregar jogos pesados no porta-malas atrapalha.',
            'skip': 'Não vale para porcas de roda travadas por ferrugem ou manutenção pesada que exige cabo de força comprido.',
            'compare': 'Diferente de chaves ajustáveis que criam folga no sextavado, a medida fixa apoia por igual em torno do parafuso.',
            'check': [
                'Confira as medidas em milímetros descritas na variação selecionada no anúncio.',
                'Verifique se o estojo organizador acompanha o pacote escolhido antes do pedido.',
                'Observe a espessura da cabeça para alcançar espaços estreitos com conforto.',
            ],
        }
        valid['fr'] = {
            'who': 'Conçu pour le bricolage domestique, l’entretien de vélo et les trousses compactes quand une mallette complète encombre inutilement.',
            'skip': 'Écartez ce coffret pour les écrous grippés d’essieu lourd ou la mécanique intensive demandant de longues barres de force.',
            'compare': 'Contrairement à une clé à molette qui prend du jeu sous charge, les empreintes fixes épousent nettement les six pans.',
            'check': [
                'Vérifiez la plage exacte en millimètres dans les options proposées sur la fiche.',
                'Contrôlez si une pochette de rangement est fournie avec le jeu retenu.',
                'Comparez la longueur du manche si vous travaillez dans des recoins exigus.',
            ],
        }
        valid['he'] = {
            'who': 'מתאים לתיקונים בבית, לתחזוקת אופניים ולערכת כלים קומפקטית כשאין מקום לנשיאת ארגז מפתחות כבד במיוחד.',
            'skip': 'דלגו על הסט אם אתם מתמודדים עם אומים תקועים מחלודה בכלי רכב כבדים הדורשים מוט הארכה ארוך במיוחד.',
            'compare': 'בניגוד למפתח שוודי מתכוונן שעלול להחליק תחת עומס חזק, מידה קבועה אוחזת בצורה יציבה יותר בצלעות הבורג.',
            'check': [
                'בדקו את טווח המידות המלא במילימטרים בתוך אפשרויות הדגם בדף המוצר.',
                'ודאו אם נרתיק בד או תפס אחסון כלול בערכה שבחרתם לפני ההזמנה.',
                'השוו את אורך הידית כאשר עובדים באזורים צפופים במיוחד.',
            ],
        }
        self.assertEqual([], ai_seo.validate_product_editorial(valid))

        leaked = {**valid, 'es': {**valid['es'], 'who': 'Ideal para llevar todo con sua mascota en casa cuando sales.'}}
        probs = ai_seo.validate_product_editorial(leaked)
        self.assertTrue(any('editorial.es.who' in p for p in probs))

    def test_strip_border_frame_removes_uniform_black_frame_and_preserves_unframed(self):
        framed = Image.new('RGBA', (800, 800), (0, 0, 0, 255))
        draw = ImageDraw.Draw(framed)
        draw.rectangle((20, 20, 779, 779), fill=(210, 205, 195, 255))
        stripped = reviewed_media._strip_border_frame(framed)
        self.assertEqual((760, 760), stripped.size)

        plain = Image.new('RGBA', (800, 800), (140, 145, 150, 255))
        draw_p = ImageDraw.Draw(plain)
        draw_p.rectangle((100, 100, 700, 700), fill=(40, 90, 150, 255))
        kept = reviewed_media._strip_border_frame(plain)
        self.assertEqual((800, 800), kept.size)

    def test_daily_schedule_target_is_one_per_day(self):
        self.assertEqual(1, daily_schedule.DAILY_TARGET)
        ledger = {'version': 1, 'days': {}, 'validation_runs': {}}
        state = {'version': 1, 'days': {}}
        plan = daily_schedule.plan(ledger, state, now=datetime(2026, 11, 25, 13, 30, tzinfo=timezone.utc))
        self.assertEqual(1, plan['add_count'])

    def test_daily_schedule_skips_saturday_rest_day_and_uses_90m_retry(self):
        self.assertEqual(90, daily_schedule.WAITING_RETRY_MINUTES)
        self.assertEqual(5, daily_schedule.REST_WEEKDAY)
        ledger = {'version': 1, 'days': {}, 'validation_runs': {}}
        state = {'version': 1, 'days': {}}
        saturday = datetime(2026, 11, 28, 14, 0, tzinfo=timezone.utc)  # Saturday 16:00 Asia/Jerusalem
        skipped = daily_schedule.plan(ledger, state, now=saturday)
        self.assertEqual(('skip', 'weekly_rest_day', 0), (skipped['action'], skipped['reason'], skipped['add_count']))
        manual = daily_schedule.plan(ledger, state, now=saturday, manual_count=1)
        self.assertEqual(('prepare', 1), (manual['action'], manual['add_count']))
        sunday = datetime(2026, 11, 29, 14, 0, tzinfo=timezone.utc)  # Sunday 16:00 Asia/Jerusalem
        active = daily_schedule.plan(ledger, state, now=sunday)
        self.assertEqual(('prepare', 1), (active['action'], active['add_count']))

    def test_transient_503_never_permanently_burns_copy_drafts(self):
        from fluxixo_ai import copy_revisions
        from fluxixo_ai.gemini_client import GeminiDeferred
        state = {}
        calls = 0

        def flaky(_problems):
            nonlocal calls
            calls += 1
            if calls <= 6:
                raise GeminiDeferred('gemini_http_503')
            return {'ok': True}, 'test'

        for _ in range(6):
            with self.assertRaises(GeminiDeferred) as err:
                copy_revisions.run_bounded_copy(
                    'Compact Pocket Tool',
                    scope='bundle',
                    state=state,
                    checkpoint=lambda: None,
                    generate=flaky,
                    validate=lambda _cand: [],
                    review=lambda _cand: [],
                )
            self.assertNotIsInstance(err.exception, copy_revisions.GeminiCopyStopped)

        cand, provider = copy_revisions.run_bounded_copy(
            'Compact Pocket Tool',
            scope='bundle',
            state=state,
            checkpoint=lambda: None,
            generate=flaky,
            validate=lambda _cand: [],
            review=lambda _cand: [],
        )
        self.assertEqual({'ok': True}, cand)
        self.assertEqual('test', provider)

    def test_link_health_guard_loads_catalog_js_and_ignores_demos(self):
        import tempfile
        import link_health_guard
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'catalog.js'
            p.write_text(
                'window.MIRA_CATALOG = {"products": ['
                '{"id": "a1", "affiliateUrl": "https://s.click.aliexpress.com/e/_real", "demo": false},'
                '{"id": "d1", "affiliateUrl": "https://s.click.aliexpress.com/e/_demo", "demo": true}'
                ']};',
                encoding='utf-8',
            )
            loaded = link_health_guard.load_catalog_products(p)
        self.assertEqual(1, len(loaded))
        self.assertEqual('a1', loaded[0]['id'])
        self.assertEqual('https://s.click.aliexpress.com/e/_real', loaded[0]['affiliate_url'])

    def test_thin_category_bonus_prioritizes_sparse_worlds(self):
        from fluxixo_ai import discovery_curator
        existing = [{'id': f't{i}', 'category': 'Техника', 'sourceTitle': f'Unrelated Gadget {i}'} for i in range(12)]
        existing.append({'id': 'o1', 'category': 'На природе', 'sourceTitle': 'Solar Camp Lantern'})
        ok_thin, _, meta_thin = discovery_curator.presearch_exclusivity_check(
            {'product_id': '901', 'title': 'Compact Folding Titanium Pocket Stove', 'category': 'На природе',
             'evaluate_rate': '98%', 'lastest_volume': 200},
            existing,
        )
        ok_full, _, meta_full = discovery_curator.presearch_exclusivity_check(
            {'product_id': '902', 'title': 'Compact Folding Titanium Pocket Stove', 'category': 'Техника',
             'evaluate_rate': '98%', 'lastest_volume': 200},
            existing,
        )
        self.assertTrue(ok_thin and ok_full)
        self.assertGreater(meta_thin['score'], meta_full['score'])

    def test_free_text_failover_requires_flag_and_falls_back_on_503(self):
        import json as json_mod
        from unittest.mock import patch
        from fluxixo_ai.gemini_client import GeminiDeferred
        keys_off = {'FLUXIXO_TEXT_PROVIDER': 'gemini', 'FLUXIXO_TEXT_GEMINI_API_KEY': 'k'}
        with patch('fluxixo_ai.gemini_client.call_json', side_effect=GeminiDeferred('gemini_http_503')):
            with self.assertRaises(GeminiDeferred):
                ai_seo.complete_json('sys', 'usr', keys=keys_off)

        keys_on = {**keys_off, 'FLUXIXO_TEXT_FALLBACK_FREE': '1', 'GITHUB_TOKEN': 'gh-test'}

        def fake_transport(_url, _payload, _headers):
            return {'choices': [{'message': {'content': json_mod.dumps({'ok': 'fallback'})}}]}

        with patch('fluxixo_ai.gemini_client.call_json', side_effect=GeminiDeferred('gemini_http_503')):
            data, prov = ai_seo.complete_json('sys', 'usr', keys=keys_on, transport=fake_transport)
        self.assertEqual({'ok': 'fallback'}, data)
        self.assertTrue(prov.startswith('github_models:'))

    def test_cf_image_budget_enforces_24h_caps_and_resets_cleanly(self):
        import tempfile
        from fluxixo_ai import cf_image_budget
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'cf_budget.sqlite3'
            r1 = cf_image_budget.reserve('9b', path=db, now=1000.0, neuron_limit=1900, call_limit=3)
            self.assertEqual(1600, r1['used_neurons'])
            self.assertFalse(cf_image_budget.can_spend('9b', path=db, now=1001.0, neuron_limit=1900, call_limit=3))
            self.assertTrue(cf_image_budget.can_spend('4b', path=db, now=1001.0, neuron_limit=1900, call_limit=3))
            r2 = cf_image_budget.reserve('4b', path=db, now=1002.0, neuron_limit=1900, call_limit=3)
            self.assertEqual(1800, r2['used_neurons'])
            with self.assertRaises(cf_image_budget.BudgetExhausted) as err:
                cf_image_budget.reserve('4b', path=db, now=1003.0, neuron_limit=1900, call_limit=3)
            self.assertEqual('cf_image_daily_budget', err.exception.code)
            self.assertGreater(err.exception.retry_at, 86400.0)
            # 24h later rolling window resets cleanly.
            r3 = cf_image_budget.reserve('9b', path=db, now=1000.0 + 86405.0, neuron_limit=1900, call_limit=3)
            self.assertEqual(1, r3['calls'])

    def test_strip_detached_text_and_has_floating_text_on_studio_cutout(self):
        from unittest.mock import patch
        im = Image.new('RGBA', (1000, 1000), (0, 0, 0, 0))
        draw = ImageDraw.Draw(im)
        # Main large product body (center, fraction > 0.90)
        draw.rectangle((220, 320, 780, 860), fill=(40, 45, 55, 255))
        # Detached promo caption strip above product (fraction < 0.04)
        draw.rectangle((140, 60, 480, 105), fill=(20, 20, 20, 255))
        fake_boxes = [{'text': 'PROMO', 'alnum': 'PROMO', 'conf': 88.0, 'x': 140, 'y': 60, 'w': 340, 'h': 45}]
        with patch.object(reviewed_media, '_ocr_tsv_boxes', return_value=fake_boxes):
            self.assertEqual(['PROMO'], reviewed_media._has_floating_text(im))
            cleaned = reviewed_media._strip_detached_text(im)
        self.assertEqual(0, cleaned.getpixel((250, 82))[3])
        self.assertEqual(255, cleaned.getpixel((500, 550))[3])

    def test_hybrid_media_preparer_routes_clean_vs_dirty_and_respects_budget(self):
        import random
        import tempfile
        from io import BytesIO
        from fluxixo_ai import cf_image_budget

        def make_source(idx, *, dirty_bg):
            bg = (65, 115, 165, 255) if dirty_bg else (255, 255, 255, 255)
            im = Image.new('RGBA', (900, 900), bg)
            d = ImageDraw.Draw(im)
            if dirty_bg:
                for x in range(0, 900, 90):
                    d.line((x, 0, x + 50, 900), fill=(95, 150, 195, 255), width=6)
            rng = random.Random(100 + idx)
            d.rectangle((240 + idx * 25, 220, 620, 720 - idx * 35), fill=(35 + idx * 30, 50, 90, 255))
            for _ in range(18):
                px = rng.randrange(260, 580)
                py = rng.randrange(260, 600)
                d.rectangle((px, py, px + 40, py + 40), fill=(210, 170, 80, 255))
            buf = BytesIO()
            im.save(buf, 'PNG')
            return buf.getvalue()

        def ok_cutout(idx):
            im = Image.new('RGBA', (1254, 1254), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            rng = random.Random(500 + idx * 17)
            for _ in range(900):
                x = rng.randrange(220, 960)
                y = rng.randrange(220, 960)
                d.rectangle((x, y, x + 42, y + 42), fill=(rng.randrange(50, 220), rng.randrange(40, 200), rng.randrange(40, 210), 255))
            return im

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            clean_assets = {f'https://ae01.alicdn.com/kf/c{i}.png': make_source(i, dirty_bg=False) for i in range(4)}
            gen_calls = []
            cut_idx = {'n': 0}

            def fake_comp(_raw):
                out = ok_cutout(cut_idx['n'])
                cut_idx['n'] += 1
                return out

            def fake_gen(**kw):
                gen_calls.append(kw.get('model'))
                return ok_cutout(len(gen_calls) + 5)

            prep_clean = reviewed_media.ReviewedMediaPreparer(
                root / 'c_cache',
                source_loader=clean_assets.__getitem__,
                reviewer=lambda *a, **k: {
                    'accepted': True, 'identity': True, 'shape': True, 'completeness': True,
                    'color': True, 'markings': True, 'role': True, 'quality': True, 'distinct': True,
                    'material_defects': [], 'reasons': [],
                },
                compositor=fake_comp,
                generator=fake_gen,
                generation_budget=lambda *a: True,
                hybrid_mode=True,
            )
            stage_c = root / 'stage_c'
            stage_c.mkdir()
            prep_clean.prepare(
                {'product_id': 'c1', 'title': 'Clean Studio Widget',
                 'image_url': next(iter(clean_assets)), 'image_urls': list(clean_assets)},
                'auto-c1', stage_c,
            )
            self.assertEqual([], gen_calls)

            dirty_assets = {f'https://ae01.alicdn.com/kf/d{i}.png': make_source(i, dirty_bg=True) for i in range(4)}
            prep_dirty = reviewed_media.ReviewedMediaPreparer(
                root / 'd_cache',
                source_loader=dirty_assets.__getitem__,
                reviewer=lambda *a, **k: {
                    'accepted': True, 'identity': True, 'shape': True, 'completeness': True,
                    'color': True, 'markings': True, 'role': True, 'quality': True, 'distinct': True,
                    'material_defects': [], 'reasons': [],
                },
                compositor=lambda _raw: self.fail('dirty scene must route directly to generator'),
                generator=fake_gen,
                generation_budget=lambda *a: True,
                hybrid_mode=True,
            )
            stage_d = root / 'stage_d'
            stage_d.mkdir()
            prep_dirty.prepare(
                {'product_id': 'd1', 'title': 'Dirty Scene Hammer',
                 'image_url': next(iter(dirty_assets)), 'image_urls': list(dirty_assets)},
                'auto-d1', stage_d,
            )
            self.assertEqual(['9b', '4b', '4b'], gen_calls)

            def exhausted_gen(**_kw):
                raise cf_image_budget.BudgetExhausted('cf_image_daily_budget', 9999.0)

            prep_cap = reviewed_media.ReviewedMediaPreparer(
                root / 'cap_cache',
                source_loader=dirty_assets.__getitem__,
                reviewer=lambda *a, **k: {},
                generator=exhausted_gen,
                generation_budget=lambda *a: True,
                hybrid_mode=True,
                clock=lambda: 1000.0,
            )
            stage_cap = root / 'stage_cap'
            stage_cap.mkdir()
            with self.assertRaises(reviewed_media.MediaDeferred) as err:
                prep_cap.prepare(
                    {'product_id': 'cap1', 'title': 'Dirty Scene Hammer',
                     'image_url': next(iter(dirty_assets)), 'image_urls': list(dirty_assets)},
                    'auto-cap1', stage_cap,
                )
            self.assertEqual('cf_image_daily_budget', err.exception.code)
            self.assertNotEqual('MediaStopped', type(err.exception).__name__)

    def test_default_reviewer_rubric_blocks_floating_text_collages_and_debris(self):
        from unittest.mock import patch
        seen = []

        def fake_call(system, payload, *, model, images):
            seen.append(system)
            return {
                'accepted': True, 'identity': True, 'shape': True, 'completeness': True,
                'color': True, 'markings': True, 'role': True, 'quality': True, 'distinct': True,
                'material_defects': [], 'reasons': [],
            }

        with patch('fluxixo_ai.gemini_client.call_json', side_effect=fake_call):
            reviewed_media._default_reviewer(b'ref', b'out', title='Hammer', role='hero', identity_source=b'id')
        rubric = seen[0]
        self.assertIn('Accept harmless differences in background, soft shadow, framing', rubric)
        self.assertIn('opening the drinking bowl', rubric)
        self.assertIn('floating or clipped seller promo text', rubric)
        self.assertIn('detached collage inset people', rubric)
        self.assertIn('glass/scenery debris', rubric)

    def test_complete_json_uses_env_fallback_free_flag_when_keys_dict_passed(self):
        import json as json_mod
        import os
        from unittest.mock import patch
        from fluxixo_ai.gemini_client import GeminiDeferred

        def fake_transport(url, _payload, _headers):
            if '/api/generate-copy' in url:
                return {'ok': True, 'model': '@cf/meta/llama-3.3-70b-instruct-fp8-fast', 'provider': 'cloudflare-workers-ai',
                        'choices': [{'message': {'content': json_mod.dumps({'ok': 'worker-free'})}}]}
            raise AssertionError(f'unexpected url: {url}')

        passed_keys = {'FLUXIXO_TEXT_PROVIDER': 'gemini', 'FLUXIXO_TEXT_GEMINI_API_KEY': 'k'}
        with patch.dict(os.environ, {
            'FLUXIXO_TEXT_FALLBACK_FREE': '1',
            'CLOUDFLARE_AUTOPILOT_URL': 'https://fluxixo-autopilot.sayros2601.workers.dev',
            'AUTOPILOT_SYNC_TOKEN': 'sync-tok',
            'FLUXIXO_AI_TRANSPORT': 'worker',
        }, clear=False), patch('fluxixo_ai.gemini_client.call_json', side_effect=GeminiDeferred('gemini_http_503')):
            data, prov = ai_seo.complete_json('sys', 'usr', keys=passed_keys, transport=fake_transport)
        self.assertEqual({'ok': 'worker-free'}, data)
        self.assertTrue(prov.startswith('cloudflare:'))

    def test_free_vision_reviewer_encodes_compact_jpeg_and_tries_worker(self):
        import io
        import json as json_mod
        import os
        from unittest.mock import patch

        im = Image.new('RGBA', (1600, 1600), (20, 40, 80, 255))
        buf = io.BytesIO()
        im.save(buf, format='PNG')
        raw_png = buf.getvalue()

        seen = []

        class FakeResp:
            def __init__(self, body):
                self._body = body

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, _n=-1):
                return self._body

        def fake_urlopen(req, timeout=60):
            body = json_mod.loads(req.data.decode('utf-8'))
            seen.append((req.full_url, body))
            return FakeResp(json_mod.dumps({'ok': True, 'result': {'accepted': True, 'reasons': []}}).encode('utf-8'))

        with patch.dict(os.environ, {
            'CLOUDFLARE_AUTOPILOT_URL': 'https://fluxixo-autopilot.sayros2601.workers.dev',
            'AUTOPILOT_SYNC_TOKEN': 'sync-tok',
            'FLUXIXO_AI_TRANSPORT': 'worker',
        }, clear=False), patch('urllib.request.urlopen', side_effect=fake_urlopen):
            res = reviewed_media._call_free_vision_reviewer('sys', {'id': 'p1'}, [raw_png])

        self.assertEqual({'accepted': True, 'reasons': []}, res)
        self.assertEqual(1, len(seen))
        self.assertTrue(seen[0][0].endswith('/api/review-media'))
        self.assertTrue(seen[0][1]['images'][0].startswith('data:image/jpeg;base64,'))

    def test_cf_image_budget_accounts_for_schnell_fallback(self):
        from fluxixo_ai import cf_image_budget
        self.assertEqual('schnell', cf_image_budget.infer_model_tag('@cf/black-forest-labs/flux-1-schnell'))
        self.assertEqual(300, cf_image_budget.cost_for_model('@cf/black-forest-labs/flux-1-schnell'))

    @staticmethod
    def _sample_valid_editorial():
        return {
            'ru': {
                'who': 'Подходит для домашней мастерской и выездного ремонта узких креплений без громоздкого стационарного инструмента на верстаке.',
                'skip': 'Не подойдёт для крупногабаритного промышленного крепежа или ударных гайковёртов с высоким крутящим моментом на СТО.',
                'compare': 'В отличие от тяжёлых разводных ключей, набор из хром-ванадиевой стали занимает меньше места и точнее фиксирует грани.',
                'check': [
                    'Проверьте рабочий диапазон в миллиметрах в таблице размеров продавца.',
                    'Уточните наличие чехла или пластикового держателя в выбранной комплектации.',
                    'Сравните толщину губок, если работаете в узких нишах под капотом.',
                ],
            },
            'en': {
                'who': 'Built for apartment repairs, bike maintenance, and compact toolkits where carrying full wrench rolls stays impractical.',
                'skip': 'Skip it for seized axle nuts or rusted suspension bolts needing long breaker bars and heavy torque.',
                'compare': 'Unlike chunky adjustable wrenches that slip on tight fasteners, fixed metric openings seat cleanly around hex flats.',
                'check': [
                    'Confirm the full millimeter size span printed on the seller specification chart.',
                    'Check whether a fabric pouch or storage rack ships with the selected kit.',
                    'Compare jaw depth if you plan to reach recessed fittings.',
                ],
            },
            'es': {
                'who': 'Ideal para arreglos en casa, ajustes en bicicleta y estuches compactos donde cargar cajas grandes de llaves estorba demasiado.',
                'skip': 'Evita este juego si trabajas con tuercas oxidadas de eje pesado o tornillería industrial que exige manerales largos.',
                'compare': 'A diferencia de un perico ajustable que suele patinar bajo esfuerzo, la medida fija apoya firme en cada cara del tornillo.',
                'check': [
                    'Revisa el rango completo en milímetros dentro de las variantes de la publicación.',
                    'Confirma si la opción elegida incluye funda enrollable o soporte organizador.',
                    'Verifica el largo total del mango antes de usarla en espacios reducidos.',
                ],
            },
            'pt': {
                'who': 'Indicado para reparos domésticos, ajustes de bicicleta e kits enxutos onde carregar jogos pesados no porta-malas atrapalha.',
                'skip': 'Não vale para porcas de roda travadas por ferrugem ou manutenção pesada que exige cabo de força comprido.',
                'compare': 'Diferente de chaves ajustáveis que criam folga no sextavado, a medida fixa apoia por igual em torno do parafuso.',
                'check': [
                    'Confira as medidas em milímetros descritas na variação selecionada no anúncio.',
                    'Verifique se o estojo organizador acompanha o pacote escolhido antes do pedido.',
                    'Observe a espessura da cabeça para alcançar espaços estreitos com conforto.',
                ],
            },
            'fr': {
                'who': 'Conçu pour le bricolage domestique, l’entretien de vélo et les trousses compactes quand une mallette complète encombre inutilement.',
                'skip': 'Écartez ce coffret pour les écrous grippés d’essieu lourd ou la mécanique intensive demandant de longues barres de force.',
                'compare': 'Contrairement à une clé à molette qui prend du jeu sous charge, les empreintes fixes épousent nettement les six pans.',
                'check': [
                    'Vérifiez la plage exacte en millimètres dans les options proposées sur la fiche.',
                    'Contrôlez si une pochette de rangement est fournie avec le jeu retenu.',
                    'Comparez la longueur du manche si vous travaillez dans des recoins exigus.',
                ],
            },
            'he': {
                'who': 'מתאים לתיקונים בבית, לתחזוקת אופניים ולערכת כלים קומפקטית כשאין מקום לנשיאת ארגז מפתחות כבד במיוחד.',
                'skip': 'דלגו על הסט אם אתם מתמודדים עם אומים תקועים מחלודה בכלי רכב כבדים הדורשים מוט הארכה ארוך במיוחד.',
                'compare': 'בניגוד למפתח שוודי מתכוונן שעלול להחליק תחת עומס חזק, מידה קבועה אוחזת בצורה יציבה יותר בצלעות הבורג.',
                'check': [
                    'בדקו את טווח המידות המלא במילימטרים בתוך אפשרויות הדגם בדף המוצר.',
                    'ודאו אם נרתיק בד או תפס אחסון כלול בערכה שבחרתם לפני ההזמנה.',
                    'השוו את אורך הידית כאשר עובדים באזורים צפופים במיוחד.',
                ],
            },
        }

    def test_validate_product_editorial_enforces_word_count_floors(self):
        short_ed = self._sample_valid_editorial()
        short_ed['en']['who'] = 'x' * 95 + '.'
        probs = ai_seo.validate_product_editorial(short_ed)
        self.assertTrue(any('editorial.en.who: too few words' in p for p in probs), probs)

        short_check = self._sample_valid_editorial()
        short_check['ru']['check'][1] = 'П' * 40 + '.'
        probs_chk = ai_seo.validate_product_editorial(short_check)
        self.assertTrue(any('editorial.ru.check[1]: too few words' in p for p in probs_chk), probs_chk)

    def test_gemini_claim_problems_handles_list_booleans_and_indexed_fields(self):
        import os
        import tempfile
        from unittest.mock import patch
        ed = self._sample_valid_editorial()
        with tempfile.TemporaryDirectory() as tmp, \
             patch.dict(os.environ, {'FLUXIXO_GEMINI_BUDGET_PATH': str(Path(tmp) / 'budget.sqlite3')}, clear=False):
            verdict = {
                'accepted': True,
                'checks': {
                    lang: {'who': True, 'skip': True, 'compare': True, 'check': [True, True, True]}
                    for lang in ai_seo.LANGS
                },
                'unsupported_claims': [],
            }
            probs = ai_seo._gemini_claim_problems(
                'Compact metric wrench set for bike and apartment maintenance',
                ed, ('who', 'skip', 'compare', 'check'),
                keys={'FLUXIXO_TEXT_PROVIDER': 'gemini', 'FLUXIXO_TEXT_GEMINI_API_KEY': 'k'},
                transport=lambda *_: {'candidates': [{'finishReason': 'STOP', 'content': {'parts': [
                    {'text': __import__('json').dumps(verdict)}
                ]}}]},
            )
            self.assertEqual([], probs)

            bad_verdict = {
                'accepted': False,
                'checks': {
                    lang: {'who': True, 'skip': True, 'compare': True, 'check': [True, lang != 'en', True]}
                    for lang in ai_seo.LANGS
                },
                'unsupported_claims': [
                    {'locale': 'en', 'field': 'check[1]', 'claim': 'fabric pouch', 'reason': 'Not stated in title.'}
                ],
            }
            probs_bad = ai_seo._gemini_claim_problems(
                'Compact metric wrench set',
                ed, ('who', 'skip', 'compare', 'check'),
                keys={'FLUXIXO_TEXT_PROVIDER': 'gemini', 'FLUXIXO_TEXT_GEMINI_API_KEY': 'k'},
                transport=lambda *_: {'candidates': [{'finishReason': 'STOP', 'content': {'parts': [
                    {'text': __import__('json').dumps(bad_verdict)}
                ]}}]},
            )
            self.assertTrue(any(p.startswith('en.check: source_claims:') for p in probs_bad), probs_bad)
            self.assertFalse(any('malformed factual review' in p for p in probs_bad), probs_bad)

            str_bool_verdict = {
                'accepted': True,
                'checks': {
                    lang: {'who': 'true' if lang == 'pt' else True, 'skip': True, 'compare': True, 'check': True}
                    for lang in ai_seo.LANGS
                },
                'unsupported_claims': [],
            }
            probs_str = ai_seo._gemini_claim_problems(
                'Compact metric wrench set',
                ed, ('who', 'skip', 'compare', 'check'),
                keys={'FLUXIXO_TEXT_PROVIDER': 'gemini', 'FLUXIXO_TEXT_GEMINI_API_KEY': 'k'},
                transport=lambda *_: {'candidates': [{'finishReason': 'STOP', 'content': {'parts': [
                    {'text': __import__('json').dumps(str_bool_verdict)}
                ]}}]},
            )
            self.assertTrue(any('malformed factual review' in p for p in probs_str), probs_str)

    def test_autonomous_editorial_falls_back_to_worker_and_fails_closed_when_both_fail(self):
        import os
        from unittest.mock import patch
        from fluxixo_ai import autonomous
        from fluxixo_ai.gemini_client import GeminiDeferred

        ed = self._sample_valid_editorial()
        bundle = {
            'ru': {
                'name': 'Набор метрических гаечных ключей',
                'headline': ['Точный хват', 'для крепежа'],
                'description': 'Набор компактных гаечных ключей подходит для мелкого домашнего ремонта, настройки велосипеда и сборки узлов в стеснённом пространстве без громоздких кейсов.',
            },
            'en': {
                'name': 'Compact Metric Wrench Set',
                'headline': ['Fixed metric', 'tight-space grip'],
                'description': 'A compact set of metric wrenches helps with apartment fixes, bike upkeep, and mechanical adjustments where bulky tool chests get in the way.',
            },
            'pt': {
                'name': 'Jogo compacto de chaves métricas',
                'headline': ['Aperto firme', 'em espaços curtos'],
                'description': 'Este jogo compacto de chaves métricas ajuda em reparos domésticos, ajustes na bicicleta e manutenções simples onde caixas grandes ocupam espaço demais.',
            },
            'es': {
                'name': 'Juego compacto de llaves métricas',
                'headline': ['Ajuste firme', 'en poco espacio'],
                'description': 'Este juego compacto de llaves métricas facilita reparaciones del hogar, ajustes en bicicleta y montajes donde una caja grande resulta estorbosa en casa.',
            },
            'fr': {
                'name': 'Jeu compact de clés métriques',
                'headline': ['Prise précise', 'en format compact'],
                'description': 'Ce jeu compact de clés métriques convient aux réparations domestiques, aux réglages de vélo et aux montages courants lorsque une grande caisse encombre.',
            },
            'he': {
                'name': 'סט מפתחות ברגים קומפקטי',
                'headline': ['אחיזה מדויקת', 'למקום צפוף'],
                'description': 'סט מפתחות קומפקטי זה מתאים לתיקונים בבית, לתחזוקת אופניים ולכיוונים מדויקים במקומות צפופים בלי לסחוב ארגז כלים כבד וגדול.',
            },
        }
        record_item = {
            'id': 'auto-90001',
            'sourceProductId': '90001',
            'sourceTitle': 'Compact Metric Wrench Set Tool Kit',
            'category': 'Инструменты',
            'sourceMarket': 'US',
            **bundle['ru'],
        }
        translated = {k: bundle[k] for k in ai_seo.LANGS if k != 'ru'}
        candidate = {'product_id': '90001', 'title': 'Compact Metric Wrench Set Tool Kit'}

        seen_providers = []

        def fake_enrich_editorial(_ctx, _enriched, keys=None, **_kw):
            prov = (keys or {}).get('FLUXIXO_TEXT_PROVIDER')
            seen_providers.append((prov, (keys or {}).get('CLOUDFLARE_AUTOPILOT_URL')))
            if prov == 'gemini':
                return None, 'rejected'
            return ed, 'cloudflare:@cf/meta/llama-3.3-70b-instruct-fp8-fast'

        with patch.dict(os.environ, {
            'FLUXIXO_TEXT_PROVIDER': 'gemini',
            'FLUXIXO_TEXT_GEMINI_API_KEY': 'fake-gem-key',
            'FLUXIXO_TEXT_FALLBACK_FREE': '1',
            'FLUXIXO_STRICT_COPY': '1',
            'CLOUDFLARE_AUTOPILOT_URL': 'https://fluxixo-autopilot.sayros2601.workers.dev',
            'AUTOPILOT_SYNC_TOKEN': 'sync-tok',
            'FLUXIXO_AI_TRANSPORT': 'worker',
        }, clear=False), \
             patch.object(ai_seo, 'enrich_product_copy', return_value=(bundle, 'gemini:gemini-3.5-flash-lite:HIGH')), \
             patch.object(ai_seo, 'enrich_product_editorial', side_effect=fake_enrich_editorial), \
             patch.object(autonomous, '_copy_validation_problems', return_value=[]):
            out_rec, _ = autonomous._maybe_ai_enrich(record_item, translated, candidate, ROOT / 'fluxixo_site')

        self.assertEqual(ed, out_rec['_product_editorial'])
        self.assertEqual([
            ('gemini', None),
            ('worker', 'https://fluxixo-autopilot.sayros2601.workers.dev'),
        ], seen_providers)

        with patch.dict(os.environ, {
            'FLUXIXO_TEXT_PROVIDER': 'gemini',
            'FLUXIXO_TEXT_GEMINI_API_KEY': 'fake-gem-key',
            'FLUXIXO_TEXT_FALLBACK_FREE': '1',
            'FLUXIXO_STRICT_COPY': '1',
            'CLOUDFLARE_AUTOPILOT_URL': 'https://fluxixo-autopilot.sayros2601.workers.dev',
            'AUTOPILOT_SYNC_TOKEN': 'sync-tok',
            'FLUXIXO_AI_TRANSPORT': 'worker',
        }, clear=False), \
             patch.object(ai_seo, 'enrich_product_copy', return_value=(bundle, 'gemini:gemini-3.5-flash-lite:HIGH')), \
             patch.object(ai_seo, 'enrich_product_editorial', return_value=(None, 'rejected')), \
             patch.object(autonomous, '_copy_validation_problems', return_value=[]):
            with self.assertRaises(GeminiDeferred) as err:
                autonomous._maybe_ai_enrich(record_item, translated, candidate, ROOT / 'fluxixo_site')
            self.assertEqual('editorial_copy_unavailable', err.exception.code)

    def test_pre_deploy_gate_and_verify_release_enforce_editorial_blocks(self):
        from fluxixo_ai import discovery_curator
        sys.path.insert(0, str(TOOLS))
        import verify_release  # noqa: E402

        item = {
            'id': 'auto-9901',
            'name': 'Набор метрических гаечных ключей',
            'headline': ['Точный хват', 'для крепежа'],
            'description': 'Компактный набор метрических ключей подходит для домашнего ремонта, настройки велосипеда и работы в стеснённых местах без тяжёлого ящика.',
            'category': 'Инструменты',
            'sourceProductId': '9901',
            'sourceTitle': 'Compact Metric Wrench Set Tool Kit',
            'availableMarkets': ['US', 'RU'],
            'imageQualityVerified': True,
        }
        ok_miss, errs_miss = discovery_curator.pre_deploy_catalog_gate(
            [item], [], require_markets=True, require_editorial=True,
        )
        self.assertFalse(ok_miss)
        self.assertTrue(any('missing_product_editorial' in e for e in errs_miss), errs_miss)

        ok_good, errs_good = discovery_curator.pre_deploy_catalog_gate(
            [{**item, '_product_editorial': self._sample_valid_editorial()}],
            [], require_markets=True, require_editorial=True,
        )
        self.assertTrue(ok_good, errs_good)

        missing_more_html = {
            'https://www.fluxixo.shop/products/auto-1/': (
                '<html><body><main><h1>Item</h1><section class="p-more p-guides"><div><h2>Guides</h2><ul><li><a href="/g/">G</a></li></ul></div></section></main></body></html>'
            )
        }
        errs_html = verify_release.validate_product_editorial_sections(missing_more_html)
        self.assertEqual(1, len(errs_html))

        good_more_html = {
            'https://www.fluxixo.shop/products/auto-1/': (
                '<html><body><main><h1>Item</h1><section class="p-more">'
                '<div><h2>A</h2><p>text</p></div><div><h2>B</h2><p>text</p></div>'
                '<div><h2>C</h2><p>text</p></div><div><h2>D</h2><ul><li>1</li><li>2</li><li>3</li></ul></div>'
                '</section></main></body></html>'
            )
        }
        self.assertEqual([], verify_release.validate_product_editorial_sections(good_more_html))

    def test_numeric_units_handles_thousands_separators_without_false_zeros(self):
        self.assertEqual({'5000mah'}, ai_seo._numeric_units('Batterie de 5 000 mAh et 5\u00a0000mAh et 5,000 mAh'))
        self.assertEqual({'32mm', '3.2mm'}, ai_seo._numeric_units('Llave de 8 a 32 mm y puntas de 3,2 mm'))

    def test_check_texts_allows_technical_terms_full_hd_power_bank_while_catching_english_prose(self):
        import check_texts
        problems_ok = []
        check_texts.check_string('Поддержка Full HD и встроенный Power Bank через MicroSD.', 'ru', 'ru.test', problems_ok)
        check_texts.check_string('תמיכה בתקן Qi2 ורזולוציית Full HD מלאה.', 'he', 'he.test', problems_ok)
        self.assertEqual([], problems_ok)

        problems_bad = []
        check_texts.check_string('Поддержка wireless waterproof camera для дома.', 'ru', 'ru.bad', problems_bad)
        self.assertTrue(any('Latin words left untranslated' in p for p in problems_bad), problems_bad)

    def test_require_product_editorial_propagates_gemini_copy_stopped_after_worker_fallback_fails(self):
        import os
        from unittest.mock import patch
        from fluxixo_ai import autonomous
        from fluxixo_ai.copy_revisions import GeminiCopyStopped

        ed = self._sample_valid_editorial()
        record_item = {'id': 'auto-90002', 'category': 'Техника', 'sourceTitle': 'Solar Emergency Radio'}
        candidate = {'product_id': '90002', 'title': 'Solar Emergency Radio'}
        keys = {'FLUXIXO_TEXT_PROVIDER': 'gemini', 'FLUXIXO_TEXT_GEMINI_API_KEY': 'k'}

        def both_stop(_ctx, _enriched, keys=None, **_kw):
            if (keys or {}).get('FLUXIXO_TEXT_PROVIDER') == 'gemini':
                raise GeminiCopyStopped('copy_lint_failed', 'a' * 64)
            return None, 'rejected'

        with patch.dict(os.environ, {
            'FLUXIXO_TEXT_PROVIDER': 'gemini',
            'FLUXIXO_TEXT_FALLBACK_FREE': '1',
            'CLOUDFLARE_AUTOPILOT_URL': 'https://fluxixo-autopilot.sayros2601.workers.dev',
            'AUTOPILOT_SYNC_TOKEN': 'sync-tok',
            'FLUXIXO_AI_TRANSPORT': 'worker',
        }, clear=False), patch.object(ai_seo, 'enrich_product_editorial', side_effect=both_stop):
            with self.assertRaises(GeminiCopyStopped) as caught:
                autonomous._require_product_editorial(
                    ai_seo, record_item, candidate, {}, keys, {}, require_editorial=True,
                )
            self.assertEqual('copy_lint_failed', caught.exception.reason)

        def worker_rescues(_ctx, _enriched, keys=None, **_kw):
            if (keys or {}).get('FLUXIXO_TEXT_PROVIDER') == 'gemini':
                raise GeminiCopyStopped('copy_lint_failed', 'a' * 64)
            return ed, 'cloudflare:@cf/meta/llama-3.3-70b-instruct-fp8-fast'

        with patch.dict(os.environ, {
            'FLUXIXO_TEXT_PROVIDER': 'gemini',
            'FLUXIXO_TEXT_FALLBACK_FREE': '1',
            'CLOUDFLARE_AUTOPILOT_URL': 'https://fluxixo-autopilot.sayros2601.workers.dev',
            'AUTOPILOT_SYNC_TOKEN': 'sync-tok',
            'FLUXIXO_AI_TRANSPORT': 'worker',
        }, clear=False), patch.object(ai_seo, 'enrich_product_editorial', side_effect=worker_rescues):
            rescued = autonomous._require_product_editorial(
                ai_seo, record_item, candidate, {}, keys, {}, require_editorial=True,
            )
            self.assertEqual(ed, rescued)

    def test_pending_defer_enforces_exponential_backoff_on_editorial_failures(self):
        import sqlite3
        import tempfile
        from fluxixo_ai.pending_products import PendingProducts

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / 'pending.sqlite3'
            q = PendingProducts(db_path)
            q.put({'product_id': '777', 'title': 'Solar Radio'}, now=1000)
            q.claim(now=1001)
            q.claim(now=2000)  # attempts == 2 -> backoff == 1800s
            q.defer('777', 'editorial_copy_unavailable', retry_at=2300, now=2001)
            with sqlite3.connect(db_path) as db:
                next_attempt = db.execute('SELECT next_attempt FROM pending WHERE product_id=?', ('777',)).fetchone()[0]
            self.assertGreaterEqual(next_attempt, 2001 + 1800)

    def test_media_first_skips_copy_enrichment_when_media_stops_and_runs_after_media_ok(self):
        import json as json_mod
        import os
        import tempfile
        from unittest.mock import patch
        from fluxixo_ai import autonomous
        from fluxixo_ai.reviewed_media import MediaStopped

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            site = root / 'fluxixo_site'
            dist = site / 'dist'
            reserve = site / 'reserve'
            for p in (dist / 'js', site / 'tools', reserve, root / 'data'):
                p.mkdir(parents=True)
            ids = ('find-064-book-light', 'find-065-spice-grinder', 'find-067-pill-organizer')
            old = [{'id': item, 'name': item, 'affiliateUrl': f'https://s.click.aliexpress.com/e/{item}'} for item in ids]
            (dist / 'js/catalog.js').write_text('window.MIRA_CATALOG = ' + json_mod.dumps({'products': old}) + ';', encoding='utf-8')
            (site / 'tools/i18n_data.json').write_text('{"products": {}}', encoding='utf-8')
            live_ledger = json_mod.loads((ROOT / 'data/fluxixo_daily_ledger.json').read_text(encoding='utf-8'))
            seed_ledger = {'version': live_ledger['version'], 'days': {'2026-11-10': live_ledger['days']['2026-11-10']}, 'validation_runs': {}}
            ledger_path = root / 'data/fluxixo_daily_ledger.json'
            ledger_path.write_text(json_mod.dumps(seed_ledger), encoding='utf-8')

            bad_task, good_task = autonomous.SEEDS[0], autonomous.SEEDS[1]
            bad = {
                'product_id': '111', 'title': bad_task['query'],
                'detail_url': 'https://www.aliexpress.com/item/111.html',
                'image_url': 'https://ae01.alicdn.com/kf/111.jpg',
                'affiliate_url': 'https://s.click.aliexpress.com/e/111',
                'model_key': None, 'task': bad_task,
            }
            good = {
                'product_id': '222', 'title': good_task['query'],
                'detail_url': 'https://www.aliexpress.com/item/222.html',
                'image_url': 'https://ae01.alicdn.com/kf/222.jpg',
                'affiliate_url': 'https://s.click.aliexpress.com/e/222',
                'model_key': None, 'task': good_task,
            }
            copy_calls = []

            def fake_enrich(rec, trans, cand, *_a, **_kw):
                copy_calls.append(cand['product_id'])
                rec['_product_editorial'] = self._sample_valid_editorial()
                return rec, trans

            def fake_media(cand, internal_id, stage, **_kw):
                if cand['product_id'] == '111':
                    raise MediaStopped('review_rejected', 'b' * 64)
                img = stage / f'{internal_id}.webp'
                orig = stage / f'{internal_id}-orig.png'
                ident = stage / f'{internal_id}-ident.png'
                rev = stage / f'{internal_id}-rev.png'
                for fp in (img, orig, ident, rev):
                    Image.new('RGBA', (64, 64), (10, 20, 30, 255)).save(fp, 'PNG')
                return {
                    'image': str(img), 'original': str(orig), 'views': [],
                    'identity_source': str(ident), 'review_sources': [str(rev)],
                    'source_sha256': 'c' * 64, 'pixel_sha256': 'd' * 64,
                    'media_review': {
                        'frames': [{'source_asset': f'assets/originals/{internal_id}-rev.png'}],
                        'identity_source_asset': f'assets/originals/{internal_id}-ident.png',
                    },
                    'image_quality_verified': True,
                }

            with patch.dict(os.environ, {
                'FLUXIXO_REVIEW_REQUIRED': '1',
                'FLUXIXO_STRICT_COPY': '1',
                'FLUXIXO_MEDIA_FIRST': '1',
                'FLUXIXO_AI_TRANSPORT': 'disabled',
            }, clear=False), \
                 patch('fluxixo_ai.reviewed_media.verify_review_bindings', return_value=True), \
                 patch.object(autonomous, '_copy_validation_problems', return_value=[]), \
                 patch.object(autonomous, '_maybe_ai_enrich', side_effect=fake_enrich):
                out = autonomous.accumulate(
                    count=1, site_root=site, dist=dist, reserve_dir=reserve,
                    ledger_path=ledger_path, now=datetime(2026, 12, 9, 14, 0, tzinfo=timezone.utc),
                    enforce_unique_copy=True,
                    discover_fn=lambda *_: [bad, good], media_fn=fake_media,
                )
            self.assertEqual(1, out['added'])
            self.assertEqual(['222'], copy_calls)
            saved_catalog = json_mod.loads((dist / 'js/catalog.js').read_text(encoding='utf-8').split('=', 1)[1].strip().removesuffix(';'))
            self.assertEqual('222', saved_catalog['products'][0]['sourceProductId'])

    def test_hybrid_local_first_escalates_to_flux2_on_rejected_feedback_retry(self):
        import random
        import tempfile
        from io import BytesIO

        def make_clean(idx):
            im = Image.new('RGBA', (900, 900), (255, 255, 255, 255))
            d = ImageDraw.Draw(im)
            d.rectangle((220 + idx * 20, 220, 660, 680), fill=(30 + idx * 25, 60, 120, 255))
            buf = BytesIO()
            im.save(buf, 'PNG')
            return buf.getvalue()

        def ok_cutout(seed_val):
            im = Image.new('RGBA', (1254, 1254), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            rng = random.Random(seed_val)
            for _ in range(900):
                x = rng.randrange(220, 960)
                y = rng.randrange(220, 960)
                d.rectangle((x, y, x + 42, y + 42), fill=(rng.randrange(50, 220), rng.randrange(40, 200), rng.randrange(40, 210), 255))
            return im

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            assets = {f'https://ae01.alicdn.com/kf/p{i}.png': make_clean(i) for i in range(4)}
            gen_calls = []
            rev_calls = {'n': 0}

            def fake_comp(_raw, **_kw):
                return ok_cutout(10 + rev_calls['n'])

            def fake_gen(**kw):
                gen_calls.append((kw.get('role'), kw.get('model'), kw.get('feedback')))
                return ok_cutout(900 + len(gen_calls))

            def fake_review(_src, _out, **kw):
                rev_calls['n'] += 1
                if rev_calls['n'] == 1:
                    return {
                        'accepted': False, 'identity': True, 'shape': False, 'completeness': True,
                        'color': True, 'markings': True, 'role': True, 'quality': False, 'distinct': True,
                        'material_defects': ['broken_frame'], 'reasons': ['Broken frame edge'],
                    }
                return {
                    'accepted': True, 'identity': True, 'shape': True, 'completeness': True,
                    'color': True, 'markings': True, 'role': True, 'quality': True, 'distinct': True,
                    'material_defects': [], 'reasons': [],
                }

            prep = reviewed_media.ReviewedMediaPreparer(
                root / 'cache',
                source_loader=assets.__getitem__,
                reviewer=fake_review,
                compositor=fake_comp,
                generator=fake_gen,
                generation_budget=lambda *a: True,
                hybrid_mode=True,
                local_first=True,
            )
            stage = root / 'stage'
            stage.mkdir()
            prep.prepare(
                {'product_id': 'lf1', 'title': 'White Box',
                 'image_url': next(iter(assets)), 'image_urls': list(assets)},
                'auto-lf1', stage,
            )
            self.assertEqual(1, len(gen_calls))
            self.assertEqual('hero', gen_calls[0][0])
            self.assertIn('shape', gen_calls[0][2])

    def test_daily_schedule_prepare_start_minutes_env_override(self):
        import os
        from unittest.mock import patch
        ledger = {'version': 1, 'days': {}, 'validation_runs': {}}
        state = {'version': 1, 'days': {}}
        at_1130_ist = datetime(2026, 12, 9, 9, 30, tzinfo=timezone.utc)  # 11:30 Asia/Jerusalem (UTC+2)
        default_plan = daily_schedule.plan(ledger, state, now=at_1130_ist)
        self.assertEqual(('skip', 'outside_daily_window'), (default_plan['action'], default_plan['reason']))
        with patch.dict(os.environ, {'FLUXIXO_PREPARE_START_MINUTES': '690'}, clear=False):
            early_plan = daily_schedule.plan(ledger, state, now=at_1130_ist)
        self.assertEqual(('prepare', 1, 'daily_batch_due'), (early_plan['action'], early_plan['add_count'], early_plan['reason']))
