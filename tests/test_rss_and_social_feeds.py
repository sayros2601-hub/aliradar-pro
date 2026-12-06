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


if __name__ == '__main__':
    unittest.main()
