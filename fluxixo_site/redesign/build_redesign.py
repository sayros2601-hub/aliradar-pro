"""The FLUXIXO storefront ("editorial" design: paper, ink, one accent).

Reads the catalog (dist/js/catalog.js, tools/i18n_data.json) and writes every visitor-facing page.
  python redesign/build_redesign.py               local preview in redesign/site/ (noindex)
  python redesign/build_redesign.py --production  writes into dist/, after tools/build_search.py, which still owns
                                                  thumbnails, sitemaps, robots.txt and the feeds
"""
import colorsys
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from html import escape as e
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DIST = ROOT / 'dist'
PROD = '--production' in sys.argv
OUT = DIST if PROD else HERE / 'site'
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(HERE))
import locales as L  # noqa: E402
import journal_pages  # noqa: E402
import market_seo  # noqa: E402
import rss_feeds  # noqa: E402
from ui_text import (CATALOG_EN, CATEGORY_COPY_RU, CATEGORY_GUIDES_HEADING, CATEGORY_LONG, CATEGORY_LONG_HEADING,  # noqa: E402
                     CATEGORY_LONG_RU, GUIDES_HEADING, MORE_HEADINGS, MORE_RU, ROOT_EN, RU_CHECKLIST_GUIDE, RU_CHECKLIST_WORLDS, UI)
from featured_carousel import CAROUSEL_COPY, FEATURED_IMAGE_OVERRIDES, copy_featured_images, select_featured_products  # noqa: E402

ORIGIN = 'https://www.fluxixo.shop'
LANGS = ('es', 'pt', 'en', 'fr', 'he', 'ru')
RTL = {'he'}
ACCENT = '#e4007c'
INK = '#121014'
PAPER = '#f3f0e9'


def last_drop_day():
    """UTC day of the latest real addition, from the daily job's ledger; today when there is no ledger."""
    try:
        ledger = json.loads((ROOT.parent / 'data/fluxixo_daily_ledger.json').read_text(encoding='utf-8'))
        days = [day for day, rows in ledger.get('days', {}).items() if rows]
        days += [row['day'] for row in ledger.get('validation_runs', {}).values() if row.get('day')]
        if days:
            return max(days)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return datetime.now(timezone.utc).date().isoformat()


LAST_DROP = last_drop_day()


def countdown_metadata(state_path=None, now=None, prepared_day=None):
    """Advance the public clock only for the release that is actually served.

    A prepared-day override belongs to the immutable build being deployed. A
    mere prepared/reserved state entry does not prove a public release exists.
    """
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(ZoneInfo('Asia/Jerusalem')).date()
    published_days = []
    try:
        state = json.loads((state_path or ROOT.parent / 'data/fluxixo_publish_state.json').read_text(encoding='utf-8'))
        published_days = [date.fromisoformat(row.get('published_day', day)) for day, row in state.get('days', {}).items()
                          if row.get('status') == 'published']
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    prepared_day = os.environ.get('FLUXIXO_PREPARED_PUBLISH_DAY', '') if prepared_day is None else prepared_day
    if prepared_day:
        published_days.append(date.fromisoformat(prepared_day))
    published = max(published_days) if published_days else None
    return {'published_day': published.isoformat() if published else '',
            'due_day': (published + timedelta(days=1) if published else today).isoformat()}

# One calm pastel per world; the page repaints to it as the world scrolls into the middle of the screen.
WORLDS = {
    'Техника': '#dfe5fb', 'Дом': '#f1e3cf', 'Кухня': '#d9eede', 'В дороге': '#fbe7a6', 'Инструменты': '#fdd8c4',
    'Уход': '#f8d9e6', 'Спорт': '#d3edf5', 'На природе': '#dfeac4', 'Питомцы': '#e9dcf8',
}


# Self-hosted @font-face rules (the site's CSP allows fonts from its own domain only); see fetch_fonts.py.
FONT_CSS = json.loads((HERE / 'static/fonts.json').read_text(encoding='utf-8'))
FONT_PRELOAD = {'ru': 'oswald-normal-cyrillic', 'he': 'heebo-normal-hebrew'}
CSS = re.sub(r'\s*\n\s*', ' ', re.sub(r'/\*.*?\*/', '', (HERE / 'static/style.css').read_text(encoding='utf-8'), flags=re.S)).strip().replace('</', '<\\/')
VERIFY = ('<meta name="google-site-verification" content="BUSamFSGELSfaWQEaVVj2QzUgKQvWovtg-ZaHCfKNb0">'
          '<meta name="msvalidate.01" content="49287D3DFF71EA9430905E14A0A426F2">'
          '<meta name="p:domain_verify" content="c0f81b8dc452173100fb9d91208205a1"/>')
ROOT_TITLE, ROOT_DESC = ROOT_EN['title'], ROOT_EN['desc']
# Extra buyer advice for Russian product pages: {product id: {"who": text, "check": [text, text, text]}}.
# A product without an entry (a brand-new daily one) simply has no such block until its text is written.
LONG_RU_FILE = ROOT / 'tools/ru_long_copy.json'
EDITORIAL_FILE = ROOT / 'tools/product_editorial.json'
CATEGORY_LONG_FILE = ROOT / 'tools/category_long_copy.json'
HOME_EDITORIAL_FILE = ROOT / 'tools/home_editorial.json'


_SVG = '<svg viewBox="0 0 24 24" aria-hidden="true">{}</svg>'
ICONS = {
    'home': _SVG.format('<path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>'),
    'grid': _SVG.format('<rect x="3" y="3" width="7.5" height="7.5" rx="2"/><rect x="13.5" y="3" width="7.5" height="7.5" rx="2"/>'
                        '<rect x="3" y="13.5" width="7.5" height="7.5" rx="2"/><rect x="13.5" y="13.5" width="7.5" height="7.5" rx="2"/>'),
    'bag': _SVG.format('<path d="M5 8h14l-1 13H6z"/><path d="M9 8V6a3 3 0 0 1 6 0v2"/>'),
    'search': _SVG.format('<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>'),
    'globe': _SVG.format('<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>'),
}

_FAQ_Q_TEMPLATES = {
    'ru': {
        'who': 'Кому и для каких задач подойдёт {qname}?',
        'skip': 'Когда лучше отказаться от покупки {qname}?',
        'check': 'Что проверить в карточке {qname} перед заказом?',
    },
    'en': {
        'who': 'Who is {name} best suited for?',
        'skip': 'When should you skip {name}?',
        'check': 'What should you check before ordering {name}?',
    },
    'pt': {
        'who': 'Para quem {name} faz mais sentido?',
        'skip': 'Quando vale evitar {name}?',
        'check': 'O que conferir antes de comprar {name}?',
    },
    'es': {
        'who': '¿Para quién funciona mejor {name}?',
        'skip': '¿Cuándo conviene evitar {name}?',
        'check': '¿Qué revisar antes de pedir {name}?',
    },
    'fr': {
        'who': 'Pour quels usages choisir {name} ?',
        'skip': 'Dans quels cas éviter {name} ?',
        'check': 'Points à vérifier avant de commander {name} ?',
    },
    'he': {
        'who': 'למי מתאים {name} במיוחד?',
        'skip': 'מתי כדאי לוותר על {name}?',
        'check': 'מה לבדוק בעמוד המוצר של {name} לפני ההזמנה?',
    },
}


def product_faq_schema(name, lang, ed):
    """Build FAQPage JSON-LD strictly grounded in the product's own visible editorial blocks."""
    if not isinstance(ed, dict):
        return None
    tpls = _FAQ_Q_TEMPLATES.get(lang)
    if not tpls:
        return None
    qname = name if ('«' in name or '"' in name) else f'«{name}»'
    entities = []
    for field in ('who', 'skip'):
        ans = ' '.join(str(ed.get(field) or '').split())
        if ans:
            entities.append({
                '@type': 'Question',
                'name': tpls[field].format(name=name, qname=qname),
                'acceptedAnswer': {'@type': 'Answer', 'text': ans},
            })
    checks = [' '.join(str(c or '').split()) for c in (ed.get('check') or ()) if str(c or '').strip()]
    if checks:
        entities.append({
            '@type': 'Question',
            'name': tpls['check'].format(name=name, qname=qname),
            'acceptedAnswer': {'@type': 'Answer', 'text': ' '.join(checks)},
        })
    if not entities:
        return None
    return {'@type': 'FAQPage', 'mainEntity': entities}


def product_metadata(name, description, lang, source_id, marker=None):
    """Preserve legacy metadata; keep new listings readable and bounded."""
    if source_id is None:
        return L.fit_title(name, lang), L.fit_description(description, lang)
    if not isinstance(source_id, str) or not re.fullmatch(r'[1-9][0-9]{0,31}', source_id):
        raise ValueError('Invalid source product ID')
    label = f'{marker} · {name}' if marker else name
    title = L.fit_title(label, lang)
    if len(title) > 70:
        suffix = ' | FLUXIXO'
        title = ' '.join(label.split())[:70 - len(suffix)].rstrip() + suffix
    desc = L.fit_description(f'{marker}. {description}' if marker else description, lang)
    return title, desc


_METADATA_MARKERS = {
    'ru': 'Предложение', 'en': 'Listing', 'pt': 'Oferta',
    'es': 'Opción', 'fr': 'Offre', 'he': 'אפשרות',
}


def assign_product_metadata(items_by_lang):
    """Resolve collisions across locales while preserving all legacy metadata."""
    from collections import Counter

    rows = []
    for lang in LANGS:
        for product in items_by_lang.get(lang, []):
            source_id = product.get('sourceProductId')
            base = product_metadata(product['name'], product['description'], lang, source_id)
            if lang == 'ru' and product['id'] == 'import-0024':
                base = WATCH_SEO_RU['title'], WATCH_SEO_RU['description']
            rows.append((lang, product, source_id, base))
    title_counts = Counter(row[3][0] for row in rows)
    desc_counts = Counter(row[3][1] for row in rows)
    result, used_titles, used_desc = {}, set(), set()
    pending = []
    for lang, product, source_id, base in rows:
        if source_id is None or (title_counts[base[0]] == 1 and desc_counts[base[1]] == 1):
            result[(lang, product['id'])] = base
            used_titles.add(base[0])
            used_desc.add(base[1])
        else:
            pending.append((lang, product, source_id, base))

    # Rank the complete same-name family, including unchanged legacy entries.
    families = {}
    for lang, product, source_id, _ in rows:
        key = (lang, ' '.join(product['name'].split()).casefold())
        sort_key = (0, product['id']) if source_id is None else (1, int(source_id), product['id'])
        families.setdefault(key, []).append((sort_key, product['id']))
    ranks = {}
    for key, members in families.items():
        for rank, (_, product_id) in enumerate(sorted(members), 1):
            ranks[(key[0], product_id)] = rank
    for lang, product, source_id, _ in sorted(pending, key=lambda row: (row[0], int(row[2]), row[1]['id'])):
        rank = ranks[(lang, product['id'])]
        while True:
            marker = f'{_METADATA_MARKERS[lang]} {rank}'
            title, desc = product_metadata(product['name'], product['description'], lang, source_id, marker)
            if title not in used_titles and desc not in used_desc:
                break
            rank += 1
        result[(lang, product['id'])] = title, desc
        used_titles.add(title)
        used_desc.add(desc)
    return result


WATCH_SEO_RU = {
    'title': 'Купить наручные часы — умные часы на AliExpress | FLUXIXO',
    'description': 'Купить умные наручные часы с круглым экраном и стальным браслетом на AliExpress: проверьте совместимость, размеры и условия доставки.',
    'heading': 'Умные наручные часы',
    'copy': ('Умные наручные часы с круглым цветным экраном, металлическим корпусом и стальным браслетом со звеньями. '
             'Купить часы можно на AliExpress — до заказа сверьте точную комплектацию и функции в карточке товара, '
             'совместимость со смартфоном, ширину ремешка и диаметр корпуса, а также сроки доставки и условия возврата.'),
}


def load():
    catalog = json.loads((DIST / 'js/catalog.js').read_text(encoding='utf-8').split('=', 1)[1].strip().rstrip(';'))
    data = json.loads((ROOT / 'tools/i18n_data.json').read_text(encoding='utf-8'))
    products = [p for p in catalog['products'] if not p['demo']]
    # Odd category names map onto the hub whose English label they share.
    by_label = {data['cats'][k]['en']: k for k in L.CATEGORY_SLUGS if k in data['cats']}
    long_ru = long_copy()
    editorial = product_editorial()
    for p in products:
        p['more'] = long_ru.get(p['id'])
        p['editorial'] = editorial.get(p['id'], {})
        key = L.category_key(p['category'])
        p['world'] = key or by_label.get(data['cats'].get(p['category'], {}).get('en'), 'Дом')
        colour, p['dark'] = tint(p['image'])
        p['tint'] = colour or WORLDS[p['world']]
        # Extra cut-out views the daily job makes for each new product (assets/images/<id>-v2.webp, -v3.webp).
        p['views'] = [p['image']] + [v for v in p.get('views') or [] if isinstance(v, str) and (DIST / v).is_file()]
    return products, data


def long_copy():
    """Well-formed entries of tools/ru_long_copy.json; a malformed entry is skipped rather than half-shown."""
    if not LONG_RU_FILE.exists():
        return {}
    entries = json.loads(LONG_RU_FILE.read_text(encoding='utf-8'))
    return {pid: v for pid, v in entries.items()
            if isinstance(v, dict) and isinstance(v.get('who'), str) and v['who'].strip()
            and isinstance(v.get('check'), list) and v['check'] and all(isinstance(c, str) and c.strip() for c in v['check'])}


def product_editorial():
    """Load 6-language product editorial sections from tools/product_editorial.json."""
    if not EDITORIAL_FILE.exists():
        return {}
    raw = json.loads(EDITORIAL_FILE.read_text(encoding='utf-8'))
    result = {}
    for pid, by_lang in raw.items():
        if not isinstance(by_lang, dict):
            continue
        cleaned = {}
        for lang, v in by_lang.items():
            if not isinstance(v, dict):
                continue
            entry = {}
            for field in ('who', 'skip', 'compare'):
                val = v.get(field)
                if isinstance(val, str) and val.strip():
                    entry[field] = val.strip()
            chk = v.get('check')
            if isinstance(chk, list) and chk and all(isinstance(c, str) and c.strip() for c in chk):
                entry['check'] = [c.strip() for c in chk]
            if entry:
                cleaned[lang] = entry
        if cleaned:
            result[pid] = cleaned
    return result


def category_long_map():
    """Merge built-in CATEGORY_LONG and CATEGORY_LONG_RU with category_long_copy.json."""
    merged = {key: dict(by_lang) for key, by_lang in CATEGORY_LONG.items()}
    for key, ru_text in CATEGORY_LONG_RU.items():
        if isinstance(ru_text, str) and ru_text.strip():
            merged.setdefault(key, {})['ru'] = ru_text.strip()
    if CATEGORY_LONG_FILE.exists():
        extra = json.loads(CATEGORY_LONG_FILE.read_text(encoding='utf-8'))
        for key, by_lang in extra.items():
            if isinstance(by_lang, dict):
                merged.setdefault(key, {}).update(
                    {lang: text.strip() for lang, text in by_lang.items() if isinstance(text, str) and text.strip()}
                )
    return merged


def home_editorial():
    """Load 6-language homepage editorial copy and standalone /en/ catalog note."""
    if not HOME_EDITORIAL_FILE.exists():
        return {}
    return json.loads(HOME_EDITORIAL_FILE.read_text(encoding='utf-8'))


def tint(image):
    """A pastel of the product's own dominant colour; grey products get None and take their world's colour. Also says if the product is dark."""
    path = DIST / L.thumb(image)
    if not path.exists():
        path = DIST / image
    r = g = b = weight = light = seen = 0.0
    small = Image.open(path).convert('RGBA').resize((48, 48))
    # Pillow renamed getdata(); the daily build server and this PC may run different versions.
    for pr, pg, pb, pa in (small.get_flattened_data() if hasattr(small, 'get_flattened_data') else small.getdata()):
        if pa < 128:
            continue
        _, lum, sat = colorsys.rgb_to_hls(pr / 255, pg / 255, pb / 255)
        light, seen = light + lum, seen + 1
        w = sat * sat * (1 - abs(lum - 0.5) * 1.6) if 0.12 < lum < 0.92 else 0
        r, g, b, weight = r + pr * w, g + pg * w, b + pb * w, weight + w
    dark = seen > 0 and light / seen < 0.42
    if weight < 60:
        return None, dark
    hue, _, sat = colorsys.rgb_to_hls(r / weight / 255, g / weight / 255, b / weight / 255)
    rr, gg, bb = colorsys.hls_to_rgb(hue, 0.88, min(0.75, max(0.4, sat)))
    return f'#{round(rr * 255):02x}{round(gg * 255):02x}{round(bb * 255):02x}', dark


def slug(key):
    return L.CATEGORY_SLUGS[key]['en']


def img(path, width=None):
    if width:
        t = L.thumb(path, width)
        if (DIST / t).exists():
            return '/' + t
    return '/' + path


def responsive(path, widths, sizes):
    """srcset/sizes for the thumbnails that exist, so a phone downloads the width it shows instead of a desktop copy."""
    parts = [f'/{L.thumb(path, w)} {w}w' for w in widths if (DIST / L.thumb(path, w)).exists()]
    return f' srcset="{", ".join(parts)}" sizes="{sizes}"' if len(parts) > 1 else ''


# One brand node shared by the front page and the About pages.
ORGANIZATION = {'@type': 'Organization', '@id': ORIGIN + '/#organization', 'name': 'FLUXIXO', 'url': ORIGIN + '/',
                'logo': ORIGIN + '/apple-touch-icon.png'}
GUIDES = journal_pages.all_articles()


class Site:
    def __init__(self, products, data, lang, root=False):
        # root: the English home served at '/'. It is the English member of the entry-page hreflang cluster;
        # /en/ remains a separate full catalog with its own canonical URL.
        self.lang, self.data, self.ui, self.root = lang, data, UI[lang], root
        self.items = []
        self.rtl = lang in RTL
        self.fwd, self.back = ('←', '→') if self.rtl else ('→', '←')
        fields = ('name', 'headline', 'description')
        for p in products:
            translation = p if lang == 'ru' else data['products'].get(p['id'], {}).get(lang) or {}
            missing = [field for field in fields if not translation.get(field)]
            if missing:
                raise ValueError(f"Product {p['id']} is missing {lang} copy: {', '.join(missing)}")
            self.items.append({**p, **{field: translation[field] for field in fields}})
        self.drop_items = list(self.items[:3])
        lang_market = {'ru': 'RU', 'en': 'US', 'pt': 'BR', 'es': 'MX', 'fr': 'FR', 'he': 'IL'}.get(lang)
        if lang_market:
            def _market_rank(item):
                avail = item.get('availableMarkets')
                if isinstance(avail, list) and avail:
                    return 0 if lang_market in avail else 2
                src_mkt = item.get('sourceMarket')
                if src_mkt == lang_market:
                    return 0
                if src_mkt in (None, 'US'):
                    return 1
                return 2
            self.items.sort(key=_market_rank)
        self.worlds = [k for k in WORLDS if any(p['world'] == k for p in self.items)]

    def home(self):
        return '/' if self.root else L.catalog_path(self.lang)

    def start(self):
        """The language's entry page: English uses '/', Russian uses '/catalog/'."""
        return '/' if self.lang == 'en' else L.catalog_path(self.lang)

    def anchor(self, name):
        """The short front page uses its language's full catalog for catalog and search targets."""
        if self.lang == 'en' and name in ('drop', 'mundos'):
            return f'/#{name}'  # /en/ is the plain full catalog: the drop and the category bands live on '/'
        base = L.catalog_path(self.lang) if self.root and name in ('todo', 'find') else self.home()
        return f'{base}#{name}'

    def copy(self, key):
        return CATEGORY_COPY_RU[key] if self.lang == 'ru' else L.CATEGORY_COPY[key][self.lang]

    def ppath(self, p):
        return L.product_path(p, self.lang)

    def cpath(self, key):
        return L.category_path(key, self.lang)

    def cat(self, key):
        return key if self.lang == 'ru' else self.data['cats'].get(key, {}).get(self.lang, key)

    def in_world(self, key):
        return [p for p in self.items if p['world'] == key]

    def buy(self, p, attrs=''):
        extra = f'data-product-id="{e(p["id"])}" data-world="{e(slug(p["world"]))}"'
        attr_str = f'{extra} {attrs}'.strip() if attrs else extra
        href = L.localize_affiliate_url(p['affiliateUrl'], self.lang)
        return (f'<a class="btn" href="{e(href)}" target="_blank" rel="sponsored nofollow noopener" {attr_str}>'
                f'{e(self.ui["cta"])} <span aria-hidden="true">{self.fwd}</span></a>')

    def page(self, title, desc, path, body, alt_paths, schema=None, image=None, colour=PAPER, hreflang=True, noindex=False, tab=None, buy=None,
             language_paths=None, shared_fragments=(), hero_preload=None):
        u = self.ui
        tag, og_locale = L.LANGUAGES[self.lang][:2]
        language_paths = alt_paths if language_paths is None else language_paths
        lang_links = ''.join(
            f'<a href="{e(language_paths.get(l, L.catalog_path(l)))}" hreflang="{L.LANGUAGES[l][0]}"{" aria-current=\"true\"" if l == self.lang else ""}>'
            f'<b>{l.upper()}</b><span lang="{L.LANGUAGES[l][0]}">{e(L.LANGUAGES[l][2])}</span></a>'
            for l in LANGS)
        language_fragments = f' data-shared-fragments="{" ".join(shared_fragments)}"' if shared_fragments else ''
        lang_button = (f'<button type="button" class="lang-btn" aria-label="{e(u["language"])}" aria-expanded="false">{ICONS["globe"]}{self.lang.upper()}</button>')
        nav = ''.join(f'<a href="{self.anchor(anchor)}">{e(label)}</a>' for anchor, label in zip(('drop', 'mundos', 'todo'), u['nav']))
        canonical = '' if path == '/404.html' else f'<link rel="canonical" href="{ORIGIN}{path}">\n'
        image = image or self.items[0]['image']
        ld = ('<script type="application/ld+json">' + json.dumps(schema, ensure_ascii=False).replace('<', '\\u003c') + '</script>') if schema else ''
        about = L.about_path(self.lang)
        j_path = journal_pages.index_path(self.lang)
        j_label = {'ru': 'Памятки', 'en': 'Guides', 'pt': 'Guias', 'es': 'Guías', 'fr': 'Guides', 'he': 'מדריכים'}.get(self.lang, 'Guides')
        robots = 'index,follow,max-image-preview:large' if PROD and not noindex else 'noindex,follow'
        rss_title = rss_feeds.CHANNEL_META.get(self.lang, rss_feeds.CHANNEL_META['en'])[0]
        rss_href = f'{ORIGIN}{rss_feeds.rss_path_for_lang(self.lang)}'
        rss = f'<link rel="alternate" type="application/rss+xml" title="{e(rss_title)}" href="{rss_href}">\n'
        if self.lang == 'en':
            rss += f'<link rel="alternate" type="application/rss+xml" title="FLUXIXO Journal" href="{ORIGIN}{rss_feeds.JOURNAL_RSS_PATH}">\n'
        alternates = '\n' + L.alternates(ORIGIN, alt_paths) if hreflang and alt_paths else ''
        fonts = FONT_CSS['latin'] + FONT_CSS.get(self.lang, '')
        preload = FONT_PRELOAD.get(self.lang, 'bricolage-grotesque-normal-latin')
        image_preload = f'\n<link rel="preload" as="image" href="{e(hero_preload)}" fetchpriority="high">' if hero_preload else ''
        return f'''<!doctype html>
<html lang="{tag}" dir="{"rtl" if self.rtl else "ltr"}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">
<meta name="theme-color" content="{colour}">
{canonical}{rss}<meta name="robots" content="{robots}">
<meta property="og:type" content="website"><meta property="og:site_name" content="FLUXIXO">
<meta property="og:title" content="{e(title)}"><meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{ORIGIN}{path}"><meta property="og:image" content="{ORIGIN}/{e(image)}">
<meta property="og:locale" content="{og_locale}"><meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="{e(title)}"><meta name="twitter:description" content="{e(desc)}"><meta name="twitter:image" content="{ORIGIN}/{e(image)}">{alternates}
{VERIFY if self.root else ""}
<meta name="mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-title" content="FLUXIXO"><link rel="manifest" href="/{self.manifest_name()}"><link rel="icon" href="/assets/favicon.svg"><link rel="icon" type="image/png" sizes="96x96" href="/favicon-96x96.png"><link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="preload" as="font" type="font/woff2" href="/assets/fonts/{preload}.woff2" crossorigin>{image_preload}
<script src="/js/early.js"></script>
<style>{fonts}{CSS}</style>
{ld}
</head>
<body style="--page:{colour}">
<header class="top"><a class="logo" href="{self.start()}">FLU<i>X</i>I<i>X</i>O</a><nav aria-label="Menu">{nav}</nav>{lang_button}<div class="langs"{language_fragments}>{lang_links}</div></header>
<main id="main">
{body}
</main>
<footer class="foot">
<p class="wordmark" aria-hidden="true">FLU<i>X</i>I<i>X</i>O</p>
<div class="foot-row"><p>{e(u["foot"])} {e(L.DISCLOSURE[self.lang])}</p>
<nav><a href="{self.start()}">{e(u["home"])}</a><a href="{j_path}">{e(j_label)}</a><a href="{about}">{e(u["about"])}</a><a href="{about}#privacy">{e(u["privacy"])}</a></nav></div>
</footer>
{self.tabs(tab, buy)}
<script src="/js/fx.js" defer></script>
{('<script defer src="https://static.cloudflareinsights.com/beacon.min.js" data-cf-beacon=\'{"token":"2f975b7003994ff681244fb713e4b8b1"}\'></script>' if PROD else '')}
</body>
</html>'''

    # ---------- components ----------
    def manifest_name(self):
        return 'app.webmanifest' if self.root else f'app-{self.lang}.webmanifest'

    def tabs(self, current=None, buy=None):
        """Phone bottom bar. On a product page it carries the buy button, so the way to the seller is always under the thumb."""
        home, labels = self.home(), self.ui['tabs']
        links = [('home', self.start(), 'home', labels[0]), ('cats', f'{home}#cats', 'grid', labels[1]),
                 ('all', self.anchor('todo'), 'bag', labels[2]), ('find', self.anchor('find'), 'search', labels[3])]
        if buy:
            links = [links[0], links[2]]
        html = ''.join(f'<a href="{href}" data-tab="{name}"{" aria-current=\"page\"" if name == current else ""}>{ICONS[icon]}<span>{e(label)}</span></a>'
                       for name, href, icon, label in links)
        return f'<nav class="tabs{" buy" if buy else ""}" aria-label="{e(self.ui["app"])}">{html}{self.buy(buy) if buy else ""}</nav>'

    def rope(self, items, eager=False, lead=False, width=None):
        n = len(items)
        ts = [0.5] if n == 1 else [0.17 + i * (0.66 / (n - 1)) for i in range(n)]
        # Widths measured on the live pages: the lead card is ~57vw on phones and 23vw on desktop, the four-item
        # "related" row ~210px on phones and 18vw on desktop, the three-item category row (desktop only) ~27vw.
        if lead:
            widths, sizes = (480, 800), '(max-width:860px) 57vw, 23vw'
        elif n > 3:
            widths, sizes = (320, 480), '(max-width:480px) 38vw, (max-width:860px) 210px, 18vw'
        else:
            widths, sizes = (480, 800), '(max-width:860px) 40vw, 27vw'
        hangs = ''.join(
            f'<a class="hang" data-go href="{self.ppath(p)}" style="left:{t * 100:.1f}%;--y:{(40 + 360 * t * (1 - t)) / 300:.3f};--t:{p["tint"]}">'
            f'<i class="pin"></i><i class="str"></i>'
            f'<img class="cut" src="{img(p["image"], width or (800 if eager else 480))}"{responsive(p["image"], widths, sizes)} alt="{e(L.editorial_image_alt(p["name"], self.cat(p["world"]), self.lang, role="rope"))}" width="480" height="480" loading="{"eager" if eager else "lazy"}" decoding="async"'
            f'{" fetchpriority=\"high\"" if lead and i == 0 else ""}>'
            f'<small>{i + 1:02d}</small><b>{e(p["name"])}</b>{"<span class=hl>" + e(" ".join(p["headline"])) + "</span>" if lead else ""}<em>{e(self.ui["more"])}</em></a>'
            for i, (p, t) in enumerate(zip(items, ts)))
        return (f'<div class="rope{" four" if n > 3 else ""}{" lead" if lead else ""}"{" data-dots" if lead else ""}><svg viewBox="0 0 1200 300" preserveAspectRatio="none" aria-hidden="true">'
                f'<path d="M0 40 Q 600 220 1200 40"/></svg>{hangs}</div>')

    def gallery(self, p, name):
        """The one cut-out image. A product with a short clip in assets/video/<id>.mp4 (a real seller video, cut to the
        moment the product works, no sound or captions) fades it in over the photo and back, in a loop, while on screen."""
        photo = f'<img class="cut" src="{img(p["image"], 800)}" alt="{e(L.editorial_image_alt(name, self.cat(p["world"]), self.lang, role="hero"))}" width="800" height="800" decoding="async" fetchpriority="high">'
        clip = f'assets/video/{p["id"]}.mp4'
        if (DIST / clip).exists():
            # Cached for a week, so each address carries a content version: a re-edit reaches everyone at once.
            def url(path):
                return f'/{path}?v={hashlib.sha256((DIST / path).read_bytes()).hexdigest()[:10]}'
            # Lightest first: AV1, then HEVC (every iPhone decodes it in hardware), then H.264 for everything else.
            # The page drops a format the device would not decode smoothly in hardware, so each visitor loads one file.
            sources = ''.join(
                f'<source src="{url(path)}" type=\'video/mp4; codecs="{codecs}"\' data-codec="{name}">'
                for name, codecs in (('av1', 'av01.0.04M.08'), ('hevc', 'hvc1.1.6.L90.B0'))
                for path in [f'assets/video/{p["id"]}.{name}.mp4'] if (DIST / path).exists())
            sources += f'<source src="{url(clip)}" type=\'video/mp4; codecs="avc1.64001F"\'>'
            poster = f'assets/video/{p["id"]}.poster.jpg'
            poster_attr = f' poster="/{poster}"' if (DIST / poster).exists() else ''
            photo = (f'<figure class="demo">{photo}<video muted playsinline loop preload="metadata"{poster_attr} '
                     f'disablepictureinpicture>{sources}</video></figure>')
        # More cut-out views swipe on a phone and step with arrows and dots on a desktop (app.js).
        views_list = p.get('views', [])
        total_views = max(1, len(views_list))
        extra = ''.join(
            f'<img class="cut" src="{img(v, 800)}" alt="{e(L.editorial_image_alt(name, self.cat(p["world"]), self.lang, role="view", view_index=idx, total_views=total_views))}" width="800" height="800" decoding="async" loading="lazy">'
            for idx, v in enumerate(views_list[1:], start=2)
        )
        if not extra:
            return f'<div class="p-gallery"><div class="p-stage">{photo}</div></div>'
        return (f'<div class="p-gallery" data-label-prev="{e(self.ui["prev"])}" data-label-next="{e(self.ui["next"])}">'
                f'<div class="p-stage" data-dots>{photo}{extra}</div></div>')

    def guides(self, p):
        """Links to the buying guides written about this product (journal preferred_product or related_products) in this language;
        Russian tech, tool and travel items also get the general pre-order checklist."""
        found, seen = [], set()
        for article in GUIDES:
            slug_id = article['slug']
            if slug_id in seen:
                continue
            text = article['translations'].get(self.lang)
            if not text:
                continue
            is_related = article['preferred_product'] == p['id'] or p['id'] in (article.get('related_products') or ())
            if is_related or (
                    self.lang == 'ru' and slug_id == RU_CHECKLIST_GUIDE and p['world'] in RU_CHECKLIST_WORLDS):
                found.append((journal_pages.article_path(self.lang, slug_id), text[2]))
                seen.add(slug_id)
        if not found:
            return ''
        links = ''.join(f'<li><a href="{href}">{e(heading)}</a></li>' for href, heading in found)
        return f'<section class="p-more p-guides"><div><h2>{e(GUIDES_HEADING[self.lang])}</h2><ul>{links}</ul></div></section>'

    def home_editorial_top_html(self):
        """Render primary editorial intro, vetting pillars, and featured Journal guides near the top of homepages."""
        entry = home_editorial().get(self.lang)
        if not entry:
            return ''
        about_ps = ''.join(f'<p>{e(p)}</p>' for p in entry.get('about', ()))
        pillars = ''.join(
            f'<article class="home-pillar"><h3>{e(item["h"])}</h3><p>{e(item["p"])}</p></article>'
            for item in entry.get('pillars', ())
        )
        priority_slugs = (
            'wifi-repeater-buying-guide',
            'portable-camping-shower-buying-guide',
            'phone-lock-box-digital-detox-guide',
            'magnetic-levitating-planter-guide',
            'home-coffee-kitchen-tools-guide',
            'diy-measurement-precision-tools-guide',
            'home-balance-reflex-training-guide',
            'smart-pet-care-gadgets-guide',
            'scalp-and-daily-grooming-tools-guide',
            'usb-c-buying-checklist',
        )
        by_slug = {art['slug']: art for art in journal_pages.all_articles()}
        picked, seen = [], set()
        for slug_id in (*priority_slugs, *by_slug.keys()):
            if slug_id in seen or slug_id not in by_slug:
                continue
            art = by_slug[slug_id]
            tr = art['translations'].get(self.lang)
            if not tr:
                continue
            picked.append((journal_pages.article_path(self.lang, slug_id), tr[2], tr[1]))
            seen.add(slug_id)
            if len(picked) >= 8:
                break
        guide_cards = ''.join(
            f'<li><a href="{href}"><h3>{e(heading)}</h3><p>{e(desc)}</p></a></li>'
            for href, heading, desc in picked
        )
        return (
            f'<section class="home-editorial home-editorial-top" id="editorial" data-page="{PAPER}">'
            f'<div class="home-editorial-head"><h2>{e(entry["about_h"])}</h2>{about_ps}</div>'
            f'<div class="home-pillars-wrap"><h2>{e(entry["pillars_h"])}</h2><div class="home-pillars">{pillars}</div></div>'
            f'<div class="home-guides"><h2>{e(entry["guides_h"])}</h2><p class="home-guides-intro">{e(entry["guides_intro"])}</p>'
            f'<ul class="home-guides-grid">{guide_cards}</ul>'
            f'<div class="lang-bar"><a class="btn line" href="{journal_pages.index_path(self.lang)}">{e(entry["guides_cta"])} <span aria-hidden="true">{self.fwd}</span></a></div></div>'
            f'</section>'
        )

    def home_editorial_bottom_html(self, entry_pages):
        """Render Q&A and cross-language switcher at the bottom of homepages."""
        entry = home_editorial().get(self.lang)
        if not entry:
            return ''
        qa_items = ''.join(
            f'<details class="faq-item"><summary>{e(item["q"])}</summary><p>{e(item["a"])}</p></details>'
            for item in entry.get('qa', ())
        )
        others = ''.join(
            f'<a class="btn line" href="{entry_pages[l]}" hreflang="{L.LANGUAGES[l][0]}" lang="{L.LANGUAGES[l][0]}">{e(L.LANGUAGES[l][2])}</a>'
            for l in LANGS if l != self.lang and l in entry_pages
        )
        return (
            f'<section class="home-editorial home-editorial-bottom" data-page="{PAPER}">'
            f'<div class="home-qa"><h2>{e(entry["qa_h"])}</h2>{qa_items}</div>'
            f'<div class="home-langs"><h2>{e(entry["langs_h"])}</h2><div class="lang-bar">{others}</div></div>'
            f'</section>'
        )

    def home_editorial_html(self, entry_pages):
        """Render combined homepage editorial top + bottom sections."""
        return self.home_editorial_top_html() + self.home_editorial_bottom_html(entry_pages)

    def card(self, p, *, eager=False, priority=False):
        s480 = img(p['image'], 480)
        # Cards are ~38vw wide in the two-column phone grid and at most 240px on desktop.
        srcset = responsive(p['image'], (320, 480, 800), '(max-width:860px) 38vw, 240px')
        attrs = ' loading="eager" decoding="async"' if eager else ' loading="lazy" decoding="async"'
        if priority:
            attrs += ' fetchpriority="high"'
        return (f'<a class="card" data-go data-w="{slug(p["world"])}" href="{self.ppath(p)}" style="--t:{WORLDS[p["world"]]}">'
                f'<span class="ph"><img src="{s480}"{srcset} alt="{e(L.editorial_image_alt(p["name"], self.cat(p["world"]), self.lang, role="card"))}" width="480" height="480"{attrs}></span>'
                f'<span class="nm">{e(p["name"])}</span><span class="ct">{e(self.cat(p["world"]))}</span></a>')

    # ---------- pages ----------
    def build_home(self):
        u, items = self.ui, self.items
        clock = countdown_metadata()
        drop = self.drop_items
        featured = select_featured_products(items)
        carousel = CAROUSEL_COPY[self.lang]
        guide_label = {'ru': 'Памятки перед покупкой', 'en': 'Buying guides', 'pt': 'Guias de compra',
                       'es': 'Guías de compra', 'fr': 'Guides d’achat', 'he': 'מדריכי קנייה'}[self.lang]
        he_entry = home_editorial().get(self.lang, {})
        hero_lead = he_entry.get('hero_lead') or u['drop_text']
        hero_cards = he_entry.get('hero_cards') or ()
        hero_highlights = (
            f'<ul class="drop-highlights">'
            + ''.join(f'<li><strong>{e(c["k"])}</strong><span>{e(c["v"])}</span></li>' for c in hero_cards)
            + '</ul>'
        ) if hero_cards else ''
        hero = (f'<section class="drop" id="drop" data-page="{PAPER}"><div class="drop-bar">'
                # The cached page outlives midnight, so "today's drop" holds only while the date is really today;
                # after that the same eyebrow reads "latest drop" (server picks at build, the browser re-picks live).
                f'<p class="eye"><b>●</b> <span data-drop="{e(u["drop"])}|{e(u["drop_old"])}" data-on="{LAST_DROP}">'
                f'{e(u["drop"] if LAST_DROP >= datetime.now(timezone.utc).date().isoformat() else u["drop_old"])}</span>'
                f' · <time data-day datetime="{LAST_DROP}">{LAST_DROP}</time></p>'
                f'<p class="clock row" title="{e(u["countdown_schedule"])}">{e(u["countdown_label"])}'
                f'<b data-countdown data-published-day="{clock["published_day"]}" data-due-day="{clock["due_day"]}" '
                f'data-timezone="Asia/Jerusalem" data-hour="15" data-minute="30" data-awaiting="{e(u["countdown_awaiting"])}" '
                f'role="timer" aria-live="off">--:--:--</b></p></div>'
                f'{self.rope(drop, eager=True, lead=True)}<div class="drop-copy">'
                f'<h1>{e(u["hero_heading"])}</h1><div class="drop-summary">'
                f'<p class="drop-sub">{e(hero_lead)}</p>'
                f'<div class="drop-actions"><a class="btn" href="{L.catalog_path(self.lang)}#todo">{e(u["hero_cta"])}</a>'
                f'<a class="guide-link" href="{journal_pages.index_path(self.lang)}">{e(guide_label)} <span aria-hidden="true">{self.fwd}</span></a></div>'
                f'<p class="drop-frequency">{e(u["hero_note"])}</p>'
                f'</div>{hero_highlights}</div></section>')

        # Phone only: every world one tap away, right under today's drop.
        tiles = ''.join(
            f'<a href="{self.cpath(k)}" style="--t:{WORLDS[k]}"><img src="{img(self.in_world(k)[0]["image"], 480)}"{responsive(self.in_world(k)[0]["image"], (320, 480), "72px")} alt="" width="480" height="480" loading="lazy" decoding="async">'
            f'<b>{e(self.cat(k))}</b><small>{len(self.in_world(k))}</small></a>' for k in self.worlds)
        cats = f'<nav class="cats" id="cats" aria-label="{e(u["nav"][1])}"><h2 class="d">{e(u["nav"][1])}</h2><div>{tiles}</div></nav>'

        slides = []
        for index, star in enumerate(featured, 1):
            position = carousel['count'].format(current=index, total=len(featured))
            override = FEATURED_IMAGE_OVERRIDES.get(star['id'])
            image_src = override or img(star['image'], 800)
            image_class = ' class="day-cutout"' if override else ''
            seller_href = L.localize_affiliate_url(star['affiliateUrl'], self.lang)
            seller_link = (f'<a class="btn line" href="{e(seller_href)}" target="_blank" '
                           f'rel="sponsored nofollow noopener" data-product-id="{e(star["id"])}" data-world="{e(slug(star["world"]))}">{e(u["seller_cta"])} <span aria-hidden="true">↗</span></a>')
            slides.append(
                f'<article class="day-card" data-carousel-slide data-product-id="{e(star["id"])}" '
                f'role="group" aria-roledescription="{e(carousel["slide"])}" aria-label="{e(position + ": " + star["name"])}" '
                f'style="--tint:{star["tint"]}"{" hidden" if index > 1 else ""}>'
                f'<a class="day-prod" data-go href="{self.ppath(star)}"><img{image_class} src="{e(image_src)}" alt="{e(star["name"])}" width="800" height="800" loading="lazy" decoding="async"></a>'
                f'<div class="day-info"><p class="eye day-eye"><b>●</b> {e(carousel["title"])} · {e(self.cat(star["world"]))}</p>'
                f'<h2 id="spotlight-title-{index}">{e(star["name"])}</h2><p class="day-caption">{e(" ".join(star["headline"]))}</p>'
                f'<p class="t">{e(star["description"])}</p><div class="row"><a class="btn" data-go href="{self.ppath(star)}">{e(u["more"])}</a>'
                f'{seller_link}</div></div></article>')
        drop_ids = {p['id'] for p in drop}
        pool_source = [p for p in items if p['id'] not in drop_ids and p.get('affiliateUrl') and not p.get('pendingLink')]
        if len(pool_source) < len(featured):
            pool_source = [p for p in items if p.get('affiliateUrl') and not p.get('pendingLink')] or list(featured)
        pool_entries = []
        for item in pool_source:
            item_override = FEATURED_IMAGE_OVERRIDES.get(item['id'])
            entry = {
                'id': item['id'],
                'name': item['name'],
                'caption': ' '.join(item['headline']),
                'desc': item['description'],
                'cat': self.cat(item['world']),
                'world': slug(item['world']),
                'tint': item['tint'],
                'img': item_override or img(item['image'], 800),
                'href': self.ppath(item),
                'buy': L.localize_affiliate_url(item['affiliateUrl'], self.lang),
            }
            if item_override:
                entry['cut'] = 1
            pool_entries.append(entry)
        pool_json = json.dumps(pool_entries, ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c')
        controls = (
            f'<div class="day-controls" data-carousel-controls role="group" aria-label="{e(carousel["controls"])}" hidden>'
            f'<button class="btn line" type="button" data-carousel-prev aria-label="{e(carousel["prev"])}"><span aria-hidden="true">{self.back}</span></button>'
            f'<span data-carousel-count aria-hidden="true">1 / {len(featured)}</span>'
            f'<button class="btn line" type="button" data-carousel-next aria-label="{e(carousel["next"])}"><span aria-hidden="true">{self.fwd}</span></button></div>')
        day = (f'<section class="day" id="hoy" data-carousel role="region" aria-roledescription="{e(carousel["carousel"])}" '
               f'aria-label="{e(carousel["title"])}" data-page="{PAPER}">{controls}'
               f'<div class="day-slides rv" data-carousel-slides aria-live="off">{"".join(slides)}</div>'
               f'<span class="sr-only" data-carousel-status role="status" aria-live="polite" aria-atomic="true" '
               f'data-count-template="{e(carousel["count"])}"></span>'
               f'<script type="application/json" data-carousel-pool>{pool_json}</script></section>')

        bands = []
        total = len(self.worlds)
        for i, key in enumerate(self.worlds):
            group = self.in_world(key)
            minis = ''.join(
                f'<a class="mini" data-go href="{self.ppath(p)}"><img class="cut" src="{img(p["image"], 480)}"{responsive(p["image"], (320, 480, 800), "(max-width:860px) 36vw, 18.5vw")} alt="{e(L.editorial_image_alt(p["name"], self.cat(p["world"]), self.lang, role="mini"))}" width="480" height="480" loading="lazy" decoding="async"><b>{e(p["name"])}</b></a>'
                for p in [q for q in group if q not in drop][:5] or group[:5])
            bands.append(
                f'<section class="world"{" id=\"mundos\"" if i == 0 else ""} data-page="{WORLDS[key]}" style="--t:{WORLDS[key]}"><div class="rv">'
                f'<p class="eye">{e(u["world"])} {i + 1:02d} / {total:02d}</p><h2 class="d"><a href="{self.cpath(key)}">{e(self.cat(key))}</a></h2>'
                f'<p class="t">{e(self.copy(key))}</p>'
                f'<a class="btn line" href="{self.cpath(key)}">{e(u["enter"])} · {len(group)} <span aria-hidden="true">{self.fwd}</span></a></div>'
                f'<div class="strip rv">{minis}</div></section>')

        chips = (f'<button type="button" data-filter="*" aria-pressed="true">{e(u["filter_all"])}</button>'
                 + ''.join(f'<button type="button" data-filter="{slug(k)}" aria-pressed="false">{e(self.cat(k))}</button>' for k in self.worlds))
        more_tpl = {
            'ru': 'Показать ещё {n}',
            'en': 'Show {n} more',
            'es': 'Ver {n} más',
            'pt': 'Ver mais {n}',
            'fr': 'Afficher {n} de plus',
            'he': 'הצג עוד {n}',
        }.get(self.lang, 'Show {n} more')
        more_html = (
            f'<div class="catalog-more" hidden><button type="button" class="btn line" '
            f'data-catalog-more data-label-template="{e(more_tpl)}">{e(more_tpl.replace("{n}", "24"))}</button></div>'
            if len(items) > 24 else ''
        )
        everything = (f'<section class="all" id="todo" data-page="{PAPER}"><h2 class="d rv">{e(u["all"][0])} <span class="s">{len(items)}</span> {e(u["all"][1])}</h2>'
                      f'<div class="tools"><input class="find" id="find" type="search" inputmode="search" enterkeyhint="search" autocomplete="off" '
                      f'placeholder="{e(u["search"])}" aria-label="{e(u["tabs"][3])}"><div class="chips">{chips}</div></div>'
                      f'<p class="none" hidden>{e(u["nothing"])}</p><div class="grid">{"".join(self.card(p, eager=(self.lang == "en" and idx < 4), priority=(self.lang == "en" and idx == 0)) for idx, p in enumerate(items))}</div>{more_html}</section>')

        listing = {'@type': 'ItemList', 'name': u['title'], 'numberOfItems': len(items),
                   'itemListElement': [{'@type': 'ListItem', 'position': i + 1, 'url': ORIGIN + self.ppath(p), 'name': p['name']} for i, p in enumerate(items)]}
        catalogs = {l: L.catalog_path(l) for l in LANGS}
        entry_pages = {**catalogs, 'en': '/'}
        overrides = market_seo.load_overrides()
        ed_top = self.home_editorial_top_html()
        ed_bottom = self.home_editorial_bottom_html(entry_pages)
        body = hero + cats + day + ed_top + ''.join(bands) + everything
        qa_entries = (home_editorial().get(self.lang) or {}).get('qa') or ()
        faq_node = {
            '@type': 'FAQPage',
            'mainEntity': [
                {'@type': 'Question', 'name': item['q'], 'acceptedAnswer': {'@type': 'Answer', 'text': item['a']}}
                for item in qa_entries if item.get('q') and item.get('a')
            ],
        } if qa_entries else None
        if self.root:
            # The front page is not a second catalog: the newest finds, editorial showcase near the top, and the way on.
            r, catalog, newest = ROOT_EN, L.catalog_path(self.lang), items[:12]
            fresh = (f'<section class="all" id="new" data-page="{PAPER}"><h2 class="d rv">{e(r["fresh"][0])} <span class="s">{e(r["fresh"][1])}</span></h2>'
                     f'<div class="grid">{"".join(self.card(p) for p in newest)}</div>'
                     f'<div class="lang-bar"><a class="btn" href="{catalog}#todo">{e(r["all_btn"].format(n=len(items)))} <span aria-hidden="true">{self.fwd}</span></a>'
                     f'<a class="btn line" href="{journal_pages.index_path(self.lang)}">{e(r["guides"])}</a></div></section>')
            if not ed_bottom:
                others = ''.join(f'<a class="btn line" href="{L.catalog_path(l)}" hreflang="{L.LANGUAGES[l][0]}" lang="{L.LANGUAGES[l][0]}">{e(L.LANGUAGES[l][2])}</a>'
                                 for l in LANGS if l != self.lang)
                ed_bottom = (f'<section class="about home-about"><h2>{e(r["about_h"])}</h2>{"".join(f"<p>{e(t)}</p>" for t in r["about"])}'
                             f'<h2>{e(r["how_h"])}</h2><p>{e(r["how"])}</p>'
                             f'<p><a class="guide-link" href="{journal_pages.article_path("en", "wifi-repeater-buying-guide")}">'
                             'How to choose and place a Wi-Fi range extender</a></p>'
                             f'<h2>{e(r["langs_h"])}</h2><div class="lang-bar">{others}</div></section>')
            root_body = hero + cats + day + ed_top + ''.join(bands) + fresh + ed_bottom
            root_listing = {'@type': 'ItemList', 'name': r['title'], 'numberOfItems': len(newest),
                            'itemListElement': [{'@type': 'ListItem', 'position': i + 1, 'url': ORIGIN + self.ppath(p), 'name': p['name']} for i, p in enumerate(newest)]}
            root_graph = [
                {'@type': 'WebSite', 'name': 'FLUXIXO', 'url': ORIGIN + '/', 'inLanguage': ['en', 'ru', 'pt-BR', 'es-MX', 'fr', 'he-IL'],
                 'publisher': {'@id': ORGANIZATION['@id']}},
                ORGANIZATION, root_listing]
            if faq_node and ed_bottom:
                root_graph.append(faq_node)
            schema = {'@context': 'https://schema.org', '@graph': root_graph}
            ov_root = market_seo.route_override(overrides, '/')
            language_paths = {l: '/' if l == 'en' else f'{path}#drop' for l, path in entry_pages.items()}
            root_hero_preload = img((drop or items)[0]['image'], 800) if (drop or items) else None
            write('/', self.page(ov_root.get('title') or ROOT_TITLE, ov_root.get('description') or ROOT_DESC, '/', root_body,
                                 entry_pages, schema, tab='home', language_paths=language_paths,
                                 shared_fragments=('drop', 'mundos', 'cats'), hero_preload=root_hero_preload))
            return
        # Titles and descriptions stay as search engines know them unless explicitly tuned in seo_overrides.json.
        ov_home = market_seo.route_override(overrides, self.home())
        desc = ov_home.get('description') or (
            f'{len(items)} товаров из коллекции FLUXIXO: студийные фотографии, описания, рубрики и партнёрские ссылки на AliExpress.'
            if self.lang == 'ru' else L.CATALOG_DESCRIPTION[self.lang]
        )
        home_title = ov_home.get('title') or L.CATALOG_TITLE[self.lang]
        if self.lang == 'en':
            # /en/ is the standalone full English catalog. The drop, the featured carousel and the category bands
            # belong to the English front page at '/', so repeating them here only made two near-identical pages.
            head = (f'<section class="c-hero"><h1 class="d">{e(CATALOG_EN["h1"])} <span class="s">{e(u["count"](n=len(items)))}</span></h1>'
                    f'<p class="t">{e(CATALOG_EN["intro"])}</p></section>')
            cat_en = home_editorial().get('catalog_en')
            cat_note = ''
            if cat_en:
                featured_en = []
                for slug_id in ('wifi-repeater-buying-guide', 'portable-camping-shower-buying-guide', 'phone-lock-box-digital-detox-guide'):
                    for art in journal_pages.all_articles():
                        if art['slug'] == slug_id and 'en' in art['translations']:
                            featured_en.append(f'<li><a href="{journal_pages.article_path("en", slug_id)}">{e(art["translations"]["en"][2])}</a></li>')
                            break
                cat_note = (
                    f'<section class="c-about home-catalog-note"><h2>{e(cat_en["h2"])}</h2>'
                    f'<p>{e(cat_en["p1"])}</p><p>{e(cat_en["p2"])}</p>'
                    f'<h2>{e(cat_en["guides_h"])}</h2><ul>{"".join(featured_en)}</ul>'
                    f'<div class="lang-bar"><a class="btn line" href="/en/journal/">{e(cat_en["guides_cta"])} <span aria-hidden="true">{self.fwd}</span></a>'
                    f'<a class="btn line" href="/">{e(cat_en["front_cta"])}</a></div></section>'
                )
            body = head + cats + everything + cat_note
        else:
            body += ed_bottom
        hub_schema = market_seo.collection_schema(origin=ORIGIN, path=self.home(), title=home_title, description=desc,
                                                  lang=L.LANGUAGES[self.lang][0],
                                                  items=[(self.ppath(p), p['name']) for p in items],
                                                  crumbs=[(u['home'], self.home())])
        if faq_node and self.lang != 'en' and ed_bottom:
            hub_schema['@graph'].append(faq_node)
        language_paths = {l: f'{path}#todo' if l != self.lang else path for l, path in catalogs.items()}
        fragments = ('todo', 'find', 'cats') if self.lang == 'en' else ('todo', 'find', 'cats', 'drop', 'mundos')
        home_hero_preload = (
            img(items[0]['image'], 480) if self.lang == 'en' and items
            else (img((drop or items)[0]['image'], 800) if (drop or items) else None)
        )
        write(self.home(), self.page(home_title, desc, self.home(), body, entry_pages, hub_schema,
                                     hreflang=self.lang != 'en', tab='home', language_paths=language_paths,
                                     shared_fragments=fragments, hero_preload=home_hero_preload))

    def build_404(self):
        body = (f'<section class="c-hero"><p class="eye">404</p><h1 class="d">Page not found <span class="s">This link may have changed.</span></h1>'
                f'<div class="row" style="margin:30px 0 80px"><a class="btn" href="/">Back to the finds <span aria-hidden="true">→</span></a></div></section>')
        (OUT / '404.html').write_text(self.page('Page Not Found | FLUXIXO', 'The requested page was not found on FLUXIXO.', '/404.html', body, {},
                                                hreflang=False, noindex=True), encoding='utf-8', newline='\n')

    def build_products(self, siblings, metadata_by_product=None):
        u, n = self.ui, len(self.items)
        overrides = market_seo.load_overrides()
        for i, p in enumerate(self.items):
            prev, nxt = self.items[i - 1], self.items[(i + 1) % n]
            key, path, name = p['world'], self.ppath(p), p['name']
            title, desc = (metadata_by_product[(self.lang, p['id'])] if metadata_by_product is not None
                           else product_metadata(name, p['description'], self.lang, p.get('sourceProductId')))
            page_description = p['description']
            if self.lang == 'ru' and p['id'] == 'import-0024':
                name, title = WATCH_SEO_RU['heading'], WATCH_SEO_RU['title']
                desc, page_description = WATCH_SEO_RU['description'], WATCH_SEO_RU['copy']
            ov = market_seo.route_override(overrides, path)
            if not (self.lang == 'ru' and p['id'] == 'import-0024'):
                title = ov.get('title') or title
                desc = ov.get('description') or desc
                name = ov.get('h1') or name
            crumbs = [(u['home'], self.home()), (self.cat(key), self.cpath(key)), (name, path)]
            schema = L.item_page_schema(
                ORIGIN, path, title, desc, p['image'], self.lang,
                L.editorial_image_caption(name, self.cat(key), self.lang), crumbs,
                extra_images=p.get('views'), image_name=name, dist_root=DIST,
            )
            _, vid_schema = market_seo.video_block_and_schema(ORIGIN, DIST, p, name, desc, self.lang, p['image'])
            if vid_schema:
                schema['@graph'].append(vid_schema)
            chk_html = market_seo.market_checklist_html(key, self.lang)
            seo_notes_html = f'<div class="seo-notes">{chk_html}</div>' if chk_html else ''
            facts = ''.join(f'<li>{e(L.translate_fact(self.data, f["label"], self.lang))}: {e(L.translate_fact(self.data, f["value"], self.lang))}</li>'
                            for f in L.public_facts(p))
            crumb_html = ''.join(f'<li><a href="{href}">{e(label)}</a></li>' for label, href in crumbs[:-1])
            ed = p.get('editorial', {}).get(self.lang) or (p.get('more') if self.lang == 'ru' else None)
            faq_schema = product_faq_schema(name, self.lang, ed)
            if faq_schema:
                schema['@graph'].append(faq_schema)
            more_html = ''
            if ed:
                headings = MORE_HEADINGS[self.lang]
                blocks = [f'<div><h2>{e(headings[field])}</h2><p>{e(ed[field])}</p></div>'
                          for field in ('who', 'skip', 'compare') if ed.get(field)]
                if ed.get('check'):
                    blocks.append(f'<div><h2>{e(headings["check"])}</h2><ul>{"".join(f"<li>{e(c)}</li>" for c in ed["check"])}</ul></div>')
                if blocks:
                    more_html = f'<section class="p-more">{"".join(blocks)}</section>'
            related = market_seo.rotating_related(self.items, p, self.in_world(key), limit=4)
            body = (f'<section class="p-hero{" dark" if p["dark"] else ""}">'
                    f'<ol class="crumbs" aria-label="{e(L.BREADCRUMB_ARIA[self.lang])}">{crumb_html}</ol><h1 class="d">{e(name)}</h1>'
                    f'<div class="p-body"><div class="p-text"><p class="s">{e(" ".join(p["headline"]))}</p><p class="t">{e(page_description)}</p>'
                    f'{"<ul class=facts>" + facts + "</ul>" if facts else ""}'
                    f'<div class="row">{self.buy(p, "data-main-cta")}</div><p class="note">{e(L.DISCLOSURE[self.lang])}</p></div>'
                    f'{self.gallery(p, name)}</div></section>'
                    f'{more_html}{self.guides(p)}{seo_notes_html}')
            if related:
                body += (f'<section class="related"><p class="eye"><b>●</b> {e(self.cat(key))}</p>'
                         f'<h2 class="d rv">{e(u["related"][0])} <span class="s">{e(u["related"][1])}</span></h2>{self.rope(related)}</section>')
            body += (f'<nav class="pn"><a data-go href="{self.ppath(prev)}"><img src="{img(prev["image"], 480)}" alt="" width="480" height="480" loading="lazy" decoding="async"><span><small>{self.back} {e(u["prev"])}</small><b>{e(prev["name"])}</b></span></a>'
                     f'<a data-go href="{self.ppath(nxt)}"><span><small>{e(u["next"])} {self.fwd}</small><b>{e(nxt["name"])}</b></span><img src="{img(nxt["image"], 480)}" alt="" width="480" height="480" loading="lazy" decoding="async"></a></nav>')
            alt = {l: L.product_path(p, l) for l in LANGS if p['id'] in siblings[l]}
            write(path, self.page(title, desc, path, body, alt, schema, p['image'], p['tint'], buy=p))

    def build_categories(self):
        u = self.ui
        overrides = market_seo.load_overrides()
        cat_long = category_long_map()
        for key in self.worlds:
            group, name, path = self.in_world(key), self.cat(key), self.cpath(key)
            chips = ''.join(f'<a href="{self.cpath(k)}"{" aria-current=\"page\"" if k == key else ""}>{e(self.cat(k))}</a>' for k in self.worlds)
            body = (f'<section class="c-hero"><ol class="crumbs"><li><a href="{self.home()}">{e(u["home"])}</a></li></ol>'
                    f'<h1 class="d">{e(name)} <span class="s">{e(u["count"](n=len(group)))}</span></h1><p class="t">{e(self.copy(key))}</p></section>'
                    f'<section class="c-body">{self.rope(group[:3], width=800) if len(group) >= 3 else ""}'
                    f'<div class="chips">{chips}</div><div class="grid">{"".join(self.card(p) for p in group)}</div></section>')
            long_text = cat_long.get(key, {}).get(self.lang) or (CATEGORY_LONG_RU.get(key) if self.lang == 'ru' else None)
            if long_text:
                heading = CATEGORY_LONG_HEADING[self.lang].format(name=name)
                body += f'<section class="c-about"><h2>{e(heading)}</h2><p>{e(long_text)}</p></section>'
            group_ids = {p['id'] for p in group}
            extra_tech = {'usb-c-buying-checklist', 'wifi-repeater-buying-guide', 'desk-cable-management', 'compare-the-final-price'} if slug(key) == 'tech' else set()
            cat_articles = []
            for article in journal_pages.all_articles():
                if self.lang not in article['translations']:
                    continue
                art_pids = {article.get('preferred_product'), *(article.get('related_products') or ())} - {None}
                if (art_pids & group_ids) or (article['slug'] in extra_tech):
                    cat_articles.append(article)
            if cat_articles:
                guide_links = ''.join(
                    f'<li><a class="guide-link" href="{journal_pages.article_path(self.lang, article["slug"])}">'
                    f'{e(article["translations"][self.lang][2])}</a></li>'
                    for article in cat_articles
                )
                body += f'<section class="c-about"><h2>{e(CATEGORY_GUIDES_HEADING[self.lang])}</h2><ul>{guide_links}</ul></section>'
            ov = market_seo.route_override(overrides, path)
            title = ov.get('title') or L.CATEGORY_TITLE[self.lang].format(cat=name)
            desc = ov.get('description') or (self.copy(key) + ' ' + L.CATEGORY_COUNT[self.lang].format(n=len(group)))
            cat_schema = market_seo.collection_schema(ORIGIN, path, title, desc, L.LANGUAGES[self.lang][0],
                                                      [(self.ppath(p), p['name']) for p in group],
                                                      [(u['home'], self.home()), (name, path)])
            write(path, self.page(title, desc, path, body, {l: L.category_path(key, l) for l in LANGS}, schema=cat_schema, colour=WORLDS[key], tab='cats'))

    def build_about(self):
        copy = L.ABOUT[self.lang]
        sections = ''.join(f'<section id="{a}"><h2>{e(h)}</h2><p>{e(t)}</p></section>' for a, h, t in copy['sections'])
        path = L.about_path(self.lang)
        schema = {'@context': 'https://schema.org', '@graph': [
            {'@type': 'AboutPage', '@id': ORIGIN + path, 'url': ORIGIN + path, 'name': copy['title'],
             'description': copy['desc'], 'inLanguage': L.LANGUAGES[self.lang][0],
             'isPartOf': {'@type': 'WebSite', 'name': 'FLUXIXO', 'url': ORIGIN + '/'},
             'about': {'@id': ORGANIZATION['@id']}},
            ORGANIZATION]}
        write(path, self.page(copy['title'], copy['desc'], path, f'<article class="about"><h1 class="d">{e(copy["h1"])}</h1>{sections}</article>',
                              {l: L.about_path(l) for l in LANGS}, schema, shared_fragments=('privacy',)))


def write(path, html):
    target = OUT / path.strip('/') / 'index.html' if path.strip('/') else OUT / 'index.html'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(html, encoding='utf-8', newline='\n')


def link_assets():
    # A junction keeps the 38 MB of product images in one place instead of copying them.
    link = OUT / 'assets'
    if not link.exists():
        subprocess.run(['cmd', '/c', 'mklink', '/J', str(link), str(DIST / 'assets')], check=True, capture_output=True)
    for name in ('favicon.ico', 'favicon-96x96.png', 'apple-touch-icon.png'):
        shutil.copy2(DIST / name, OUT / name)


def app_icons():
    """Home-screen icons, drawn from the same shape as assets/favicon.svg (64 x 64 units)."""
    from PIL import ImageDraw
    letter = [(20, 15), (49, 15), (49, 23), (29, 23), (29, 31), (46, 31), (46, 39), (29, 39), (29, 53), (20, 53)]
    for name, size, rounded in (('icon-192.png', 192, True), ('icon-512.png', 512, True), ('icon-maskable-512.png', 512, False)):
        k = size * 4 / 64
        big = Image.new('RGBA', (size * 4, size * 4), (0, 0, 0, 0))
        draw = ImageDraw.Draw(big)
        if rounded:
            draw.rounded_rectangle((0, 0, size * 4 - 1, size * 4 - 1), radius=14 * k, fill='#162d57')
        else:
            draw.rectangle((0, 0, size * 4, size * 4), fill='#162d57')
        draw.polygon([(x * k, y * k) for x, y in letter], fill='#f6f1e8')
        big.resize((size, size), Image.LANCZOS).save(OUT / name, optimize=True)


def app_manifest(site):
    """Lets a phone add the storefront to its home screen and open it without browser chrome, in the visitor's language."""
    manifest = {
        'name': f'FLUXIXO · {site.ui["app"]}', 'short_name': 'FLUXIXO', 'lang': L.LANGUAGES[site.lang][0],
        'dir': 'rtl' if site.rtl else 'ltr', 'start_url': site.home(), 'scope': '/', 'display': 'standalone',
        'background_color': PAPER, 'theme_color': PAPER,
        'icons': [{'src': '/icon-192.png', 'sizes': '192x192', 'type': 'image/png'},
                  {'src': '/icon-512.png', 'sizes': '512x512', 'type': 'image/png'},
                  {'src': '/icon-maskable-512.png', 'sizes': '512x512', 'type': 'image/png', 'purpose': 'maskable'}],
    }
    (OUT / site.manifest_name()).write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding='utf-8', newline='\n')

def proofread():
    """Mechanical proofreading of every product and interface text. A preview build stops on a problem;
    the daily production build reports it as a warning so that one odd word never blocks new products."""
    import check_texts
    problems = check_texts.run()
    for lang, strings in UI.items():
        for key, text in strings.items():
            for part in (text if isinstance(text, tuple) else (text,)):
                if isinstance(part, str) and part:
                    check_texts.check_string(part, lang, f'interface/{lang}/{key}', problems)
    for key, text in ROOT_EN.items():
        for part in (text if isinstance(text, tuple) else (text,)):
            check_texts.check_string(part, 'en', f'front page/{key}', problems)
    # The Russian-only category notes and extra product advice.
    for key, text in CATEGORY_LONG_RU.items():
        check_texts.check_string(text, 'ru', f'category note/{key}', problems)
    # Category notes in the other languages, their headings, the /en/ catalog intro and the guide links heading.
    for key, by_lang in category_long_map().items():
        for lang, text in by_lang.items():
            check_texts.check_string(text, lang, f'category note/{key}/{lang}', problems)
    for lang, text in CATEGORY_LONG_HEADING.items():
        check_texts.check_string(text.format(name='X'), lang, f'category note heading/{lang}', problems)
    for key, text in CATALOG_EN.items():
        check_texts.check_string(text, 'en', f'en catalog/{key}', problems)
    for lang, text in GUIDES_HEADING.items():
        check_texts.check_string(text, lang, f'guides heading/{lang}', problems)
    for lang, text in CATEGORY_GUIDES_HEADING.items():
        check_texts.check_string(text, lang, f'category guides heading/{lang}', problems)
    for lang, headings in MORE_HEADINGS.items():
        for field, text in headings.items():
            check_texts.check_string(text, lang, f'more heading/{lang}/{field}', problems)
    for lang, text in journal_pages.JOURNAL_RELATED_HEADING.items():
        check_texts.check_string(text, lang, f'journal related/{lang}', problems)
    he_data = home_editorial()
    for lang in LANGS:
        entry = he_data.get(lang, {})
        for field in ('hero_lead', 'about_h', 'pillars_h', 'guides_h', 'guides_intro', 'guides_cta', 'qa_h', 'langs_h'):
            if entry.get(field):
                check_texts.check_string(entry[field], lang, f'home/{lang}/{field}', problems)
        for idx, card in enumerate(entry.get('hero_cards', ())):
            check_texts.check_string(card['k'], lang, f'home/{lang}/hero_card/{idx}/k', problems)
            check_texts.check_string(card['v'], lang, f'home/{lang}/hero_card/{idx}/v', problems)
        for idx, part in enumerate(entry.get('about', ())):
            check_texts.check_string(part, lang, f'home/{lang}/about/{idx}', problems)
        for idx, item in enumerate(entry.get('pillars', ())):
            check_texts.check_string(item['h'], lang, f'home/{lang}/pillar/{idx}/h', problems)
            check_texts.check_string(item['p'], lang, f'home/{lang}/pillar/{idx}/p', problems)
        for idx, item in enumerate(entry.get('qa', ())):
            check_texts.check_string(item['q'], lang, f'home/{lang}/qa/{idx}/q', problems)
            check_texts.check_string(item['a'], lang, f'home/{lang}/qa/{idx}/a', problems)
    for key, text in he_data.get('catalog_en', {}).items():
        check_texts.check_string(text, 'en', f'home/catalog_en/{key}', problems)
    for pid, entry in long_copy().items():
        for part in (entry['who'], *entry['check']):
            check_texts.check_string(part, 'ru', f'{pid}/more', problems)
    for pid, by_lang in product_editorial().items():
        for lang, entry in by_lang.items():
            for field in ('who', 'skip', 'compare'):
                if field in entry:
                    check_texts.check_string(entry[field], lang, f'{pid}/editorial/{lang}/{field}', problems)
            for idx, part in enumerate(entry.get('check', ())):
                check_texts.check_string(part, lang, f'{pid}/editorial/{lang}/check/{idx}', problems)
    if journal_pages.EXTRA_MULTILINGUAL_FILE.exists():
        for article in json.loads(journal_pages.EXTRA_MULTILINGUAL_FILE.read_text(encoding='utf-8')):
            slug_id = article['slug']
            for lang, payload in article.get('translations', {}).items():
                title, desc, h1, sections = payload
                check_texts.check_string(title.removesuffix(' | FLUXIXO'), lang, f'journal/{slug_id}/{lang}/title', problems)
                check_texts.check_string(desc, lang, f'journal/{slug_id}/{lang}/desc', problems)
                check_texts.check_string(h1, lang, f'journal/{slug_id}/{lang}/h1', problems)
                for idx, (h2, body) in enumerate(sections):
                    check_texts.check_string(h2, lang, f'journal/{slug_id}/{lang}/s{idx}/h2', problems)
                    check_texts.check_string(body, lang, f'journal/{slug_id}/{lang}/s{idx}/body', problems)
    if journal_pages.EXTRA_RU_FILE.exists():
        for article in json.loads(journal_pages.EXTRA_RU_FILE.read_text(encoding='utf-8')):
            slug_id = article['slug']
            check_texts.check_string(article['title'].removesuffix(' | FLUXIXO'), 'ru', f'journal_ru/{slug_id}/ru/title', problems)
            check_texts.check_string(article['description'], 'ru', f'journal_ru/{slug_id}/ru/desc', problems)
            check_texts.check_string(article['h1'], 'ru', f'journal_ru/{slug_id}/ru/h1', problems)
            for idx, (h2, body) in enumerate(article.get('sections', ())):
                check_texts.check_string(h2, 'ru', f'journal_ru/{slug_id}/ru/s{idx}/h2', problems)
                check_texts.check_string(body, 'ru', f'journal_ru/{slug_id}/ru/s{idx}/body', problems)
            for lang, payload in article.get('translations', {}).items():
                if lang == 'ru':
                    continue
                title, desc, h1, sections = payload
                check_texts.check_string(title.removesuffix(' | FLUXIXO'), lang, f'journal_ru/{slug_id}/{lang}/title', problems)
                check_texts.check_string(desc, lang, f'journal_ru/{slug_id}/{lang}/desc', problems)
                check_texts.check_string(h1, lang, f'journal_ru/{slug_id}/{lang}/h1', problems)
                for idx, (h2, body) in enumerate(sections):
                    check_texts.check_string(h2, lang, f'journal_ru/{slug_id}/{lang}/s{idx}/h2', problems)
                    check_texts.check_string(body, lang, f'journal_ru/{slug_id}/{lang}/s{idx}/body', problems)
    import comparison_guides
    for article in comparison_guides.GUIDES:
        slug_id = article['slug']
        for lang, payload in article.get('translations', {}).items():
            title, desc, h1, sections = payload
            check_texts.check_string(title.removesuffix(' | FLUXIXO'), lang, f'cmp_guide/{slug_id}/{lang}/title', problems)
            check_texts.check_string(desc, lang, f'cmp_guide/{slug_id}/{lang}/desc', problems)
            check_texts.check_string(h1, lang, f'cmp_guide/{slug_id}/{lang}/h1', problems)
            for idx, (h2, body) in enumerate(sections):
                check_texts.check_string(h2, lang, f'cmp_guide/{slug_id}/{lang}/s{idx}/h2', problems)
                check_texts.check_string(body, lang, f'cmp_guide/{slug_id}/{lang}/s{idx}/body', problems)
        for lang, qa_list in article.get('faq', {}).items():
            for idx, (q, a) in enumerate(qa_list):
                check_texts.check_string(q, lang, f'cmp_guide/{slug_id}/{lang}/faq{idx}/q', problems)
                check_texts.check_string(a, lang, f'cmp_guide/{slug_id}/{lang}/faq{idx}/a', problems)
    if problems:
        sys.exit('Text problems, build stopped:\n' + '\n'.join(problems))


def main():
    proofread()
    products, data = load()
    if not PROD:
        if OUT.exists():
            for child in OUT.iterdir():
                if child.name != 'assets':
                    shutil.rmtree(child) if child.is_dir() else child.unlink()
        OUT.mkdir(exist_ok=True)
        link_assets()
    copy_featured_images(OUT)
    (OUT / 'js').mkdir(exist_ok=True)
    shutil.copyfile(HERE / 'static/early.js', OUT / 'js/early.js')
    shutil.copyfile(HERE / 'static/app.js', OUT / 'js/fx.js')
    (OUT / 'js/ym.js').unlink(missing_ok=True)
    # This status travels with the release, so open pages reset only after it is live.
    (OUT / 'drop-status.json').write_text(
        json.dumps({'published_day': countdown_metadata()['published_day']}) + '\n', encoding='utf-8')
    sites = {lang: Site(products, data, lang) for lang in LANGS}
    siblings = {lang: {p['id'] for p in s.items} for lang, s in sites.items()}
    metadata_by_product = assign_product_metadata({lang: site.items for lang, site in sites.items()})
    for lang, site in sites.items():
        site.build_home()
        site.build_products(siblings, metadata_by_product)
        site.build_categories()
        site.build_about()
        app_manifest(site)
        print(f'{lang}: {len(site.items)} products, {len(site.worlds)} worlds')
    journal_pages.generate_journal_pages(
        ORIGIN, products, data,
        lambda title, desc, path, body, schema=None, image=None, language='ru', alternate_paths=None: sites[language].page(
            title, desc, path, body, alternate_paths, schema=schema, image=image,
            language_paths={l: alternate_paths.get(l, journal_pages.index_path(l)) for l in LANGS},
        ),
        lambda rel_html_path, html: write('/' + rel_html_path.removesuffix('/index.html').removesuffix('index.html'), html),
        L.alternates,
    )
    root = Site(products, data, 'en', root=True)
    root.build_home()
    app_manifest(root)
    app_icons()
    sites['en'].build_404()
    print(f'Storefront written to {OUT}')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
