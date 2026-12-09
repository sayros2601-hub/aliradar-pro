"""Unit tests for Flipboard-ready multilingual RSS feeds and clean social feed output."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'fluxixo_site' / 'tools'
DIST = ROOT / 'fluxixo_site' / 'dist'
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import rss_feeds  # noqa: E402
import tumblr_autopost  # noqa: E402
import wpcom_autopost  # noqa: E402
import blogger_autopost  # noqa: E402
import threads_autopost  # noqa: E402


CONTENT_TAG = f'{{{rss_feeds.CONTENT_NS}}}encoded'
DC_CREATOR_TAG = f'{{{rss_feeds.DC_NS}}}creator'
MEDIA_CONTENT_TAG = f'{{{rss_feeds.MEDIA_NS}}}content'


class MultilingualRssAndSocialFeedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        catalog_text = (DIST / 'js' / 'catalog.js').read_text(encoding='utf-8')
        cls.products = json.loads(catalog_text.split('=', 1)[1].strip().rstrip(';'))['products']
        cls.i18n = json.loads((TOOLS / 'i18n_data.json').read_text(encoding='utf-8'))
        cls.editorial = json.loads((TOOLS / 'product_editorial.json').read_text(encoding='utf-8'))
        cls.ru_long = json.loads((TOOLS / 'ru_long_copy.json').read_text(encoding='utf-8'))

    def test_all_six_language_rss_feeds_are_valid_flipboard_compliant_and_free_of_raw_affiliate_links(self):
        now = datetime(2026, 12, 6, 15, 0, tzinfo=timezone.utc)
        for lang in ('ru', 'en', 'es', 'pt', 'fr', 'he'):
            xml = rss_feeds.build_language_rss(
                DIST,
                self.products,
                self.i18n,
                lang,
                now=now,
                editorial_map=self.editorial,
                ru_long_map=self.ru_long,
                product_limit=10,
                guide_limit=10,
            )
            self.assertNotIn('s.click.aliexpress.com', xml, msg=f'Raw affiliate URL leaked into {lang} RSS')
            root = ET.fromstring(xml)
            items = root.findall('./channel/item')
            self.assertGreaterEqual(len(items), 20, msg=f'{lang} RSS should contain >=20 items')
            for item in items:
                link = item.findtext('link') or ''
                self.assertTrue(link.startswith('https://www.fluxixo.shop/'), msg=f'Unexpected link {link}')
                self.assertTrue((item.findtext(CONTENT_TAG) or '').strip())
                self.assertTrue((item.findtext(DC_CREATOR_TAG) or '').strip())
                enclosure = item.find('enclosure')
                media = item.find(MEDIA_CONTENT_TAG)
                self.assertIsNotNone(enclosure)
                self.assertIsNotNone(media)
                self.assertGreaterEqual(int(media.get('width', '0')), 500)
                self.assertGreaterEqual(int(media.get('height', '0')), 500)

    def test_english_journal_rss_contains_longform_guides_only(self):
        now = datetime(2026, 12, 6, 15, 0, tzinfo=timezone.utc)
        xml = rss_feeds.build_journal_rss(DIST, self.products, lang='en', now=now)
        self.assertNotIn('s.click.aliexpress.com', xml)
        root = ET.fromstring(xml)
        items = root.findall('./channel/item')
        self.assertGreaterEqual(len(items), 20)
        for item in items:
            guid = item.findtext('guid') or ''
            self.assertIn('/en/journal/', guid)
            self.assertIn('<h2>', item.findtext(CONTENT_TAG) or '')
            media = item.find(MEDIA_CONTENT_TAG)
            self.assertIsNotNone(media)
            self.assertGreaterEqual(int(media.get('width', '0')), 500)

    def test_tumblr_oauth1_header_is_deterministic_and_valid(self):
        creds = {
            'consumer_key': 'ck_test',
            'consumer_secret': 'cs_test',
            'token': 'tk_test',
            'token_secret': 'ts_test',
        }
        header = tumblr_autopost.build_oauth1_header(
            'POST',
            'https://api.tumblr.com/v2/blog/fluxixo.tumblr.com/posts',
            creds,
            timestamp='1796570000',
            nonce='fixednonce123',
        )
        self.assertTrue(header.startswith('OAuth '))
        self.assertIn('oauth_consumer_key="ck_test"', header)
        self.assertIn('oauth_token="tk_test"', header)
        self.assertIn('oauth_signature_method="HMAC-SHA1"', header)
        self.assertIn('oauth_signature="', header)

    def test_tumblr_npf_candidates_and_mocked_publish_contain_no_raw_affiliate_urls(self):
        candidates = tumblr_autopost.collect_candidates(DIST, {'posted': {}})
        self.assertGreaterEqual(len(candidates), 20)
        kinds = {c['kind'] for c in candidates[:6]}
        self.assertEqual(kinds, {'guide', 'product'})
        for cand in candidates[:10]:
            payload = tumblr_autopost.build_npf_payload(cand)
            self.assertIsInstance(payload['tags'], str)
            self.assertEqual(payload['state'], 'published')
            self.assertTrue(payload['source_url'].startswith('https://www.fluxixo.shop/en/'))
            self.assertNotIn('s.click.aliexpress.com', json.dumps(payload))
            link_blocks = [
                b for b in payload['content']
                if b.get('type') == 'text' and any(f.get('type') == 'link' for f in (b.get('formatting') or []))
            ]
            self.assertTrue(link_blocks, msg=f'Missing clickable link formatting in {cand["key"]}')

        captured = {}

        def fake_post(endpoint, body, headers):
            captured['endpoint'] = endpoint
            captured['body'] = json.loads(body.decode('utf-8'))
            captured['auth'] = headers['Authorization']
            return {'response': {'id_string': '987654321', 'post_url': 'https://fluxixo.tumblr.com/post/987654321'}}

        resp = tumblr_autopost.post_to_tumblr(
            tumblr_autopost.build_npf_payload(candidates[0]),
            {
                'consumer_key': 'ck',
                'consumer_secret': 'cs',
                'token': 'tk',
                'token_secret': 'ts',
                'blog': 'fluxixo.tumblr.com',
            },
            requester=fake_post,
        )
        self.assertEqual(resp['response']['id_string'], '987654321')
        self.assertTrue(captured['endpoint'].endswith('/v2/blog/fluxixo.tumblr.com/posts'))
        self.assertTrue(captured['auth'].startswith('OAuth '))

    def test_wpcom_payload_and_mocked_publish_use_bearer_and_clean_links(self):
        candidates = tumblr_autopost.collect_candidates(DIST, {'posted': {}})
        self.assertGreaterEqual(len(candidates), 20)
        cand = candidates[0]
        payload = wpcom_autopost.build_post_payload(cand, featured_media_id='555')
        self.assertEqual(payload['status'], 'publish')
        self.assertEqual(payload['featured_image'], '555')
        self.assertIn('utm_source=wordpress&amp;utm_medium=organic', payload['content'])
        self.assertIn('https://www.fluxixo.shop/en/', payload['content'])
        self.assertNotIn('utm_source=tumblr', payload['content'])
        self.assertNotIn('s.click.aliexpress.com', json.dumps(payload))

        captured = {}

        def fake_wp_post(endpoint, body, headers):
            captured['endpoint'] = endpoint
            captured['body'] = json.loads(body.decode('utf-8'))
            captured['auth'] = headers['Authorization']
            return {'ID': 42, 'URL': 'https://phenomenal-kilomint.wordpress.com/2026/12/06/test/'}

        resp = wpcom_autopost.post_to_wpcom(
            payload,
            {'site': 'phenomenal-kilomint.wordpress.com', 'access_token': 'wp_tok_123'},
            requester=fake_wp_post,
        )
        self.assertEqual(resp['ID'], 42)
        self.assertEqual(
            captured['endpoint'],
            'https://public-api.wordpress.com/rest/v1.1/sites/phenomenal-kilomint.wordpress.com/posts/new',
        )
        self.assertEqual(captured['auth'], 'Bearer wp_tok_123')

    def test_blogger_and_threads_payloads_and_mocked_publish_are_affiliate_safe(self):
        candidates = tumblr_autopost.collect_candidates(DIST, {'posted': {}})
        self.assertGreaterEqual(len(candidates), 20)
        cand = candidates[0]

        blogger_payload = blogger_autopost.build_post_payload(cand, blog_id='8124884377388005929')
        self.assertEqual(blogger_payload['kind'], 'blogger#post')
        self.assertEqual(blogger_payload['blog']['id'], '8124884377388005929')
        self.assertIn('utm_source=blogger&amp;utm_medium=organic', blogger_payload['content'])
        self.assertNotIn('s.click.aliexpress.com', json.dumps(blogger_payload))

        b_calls = {}

        def fake_blogger_post(endpoint, body, headers):
            b_calls['endpoint'] = endpoint
            b_calls['auth'] = headers['Authorization']
            return {'id': '7771', 'url': 'https://fluxixo.blogspot.com/2026/12/test.html'}

        b_resp = blogger_autopost.post_to_blogger(
            blogger_payload,
            {'blog_id': '8124884377388005929', 'client_id': 'cid', 'client_secret': 'csec', 'refresh_token': 'rtok'},
            access_token='ya29_test',
            requester=fake_blogger_post,
        )
        self.assertEqual(b_resp['id'], '7771')
        self.assertEqual(b_calls['endpoint'], 'https://www.googleapis.com/blogger/v3/blogs/8124884377388005929/posts')
        self.assertEqual(b_calls['auth'], 'Bearer ya29_test')

        t_text = threads_autopost.build_post_text(cand)
        self.assertLessEqual(len(t_text), 500)
        self.assertIn('utm_source=threads&utm_medium=organic', t_text)
        self.assertNotIn('s.click.aliexpress.com', t_text)

        t_calls = []

        def fake_threads_form(url, fields):
            t_calls.append((url, fields))
            if url.endswith('/threads'):
                return {'id': 'cr_123'}
            return {'id': 'pub_456'}

        t_resp = threads_autopost.post_to_threads(
            cand,
            {'user_id': '999000', 'access_token': 'th_tok', 'handle': 'anot_kirpick'},
            requester=fake_threads_form,
        )
        self.assertEqual(t_resp['id'], 'pub_456')
        self.assertEqual(len(t_calls), 2)
        self.assertEqual(t_calls[0][1]['media_type'], 'IMAGE')
        self.assertEqual(t_calls[1][1]['creation_id'], 'cr_123')


if __name__ == '__main__':
    unittest.main()
