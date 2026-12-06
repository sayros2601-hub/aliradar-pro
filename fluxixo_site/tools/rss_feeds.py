"""Multilingual Flipboard-, Feedly-, and web-syndication-ready RSS 2.0 feed builders."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from html import escape as e
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

from PIL import Image

TOOLS_DIR = Path(__file__).resolve().parent
ROOT_DIR = TOOLS_DIR.parent
REPO_ROOT = ROOT_DIR.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))
if str(ROOT_DIR / 'redesign') not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / 'redesign'))

import comparison_guides  # noqa: E402
import journal_pages  # noqa: E402
import locales as L  # noqa: E402
from pinterest_feed import _render_pinterest_jpeg  # noqa: E402
from ui_text import MORE_HEADINGS  # noqa: E402

ORIGIN = 'https://www.fluxixo.shop'
CONTENT_NS = 'http://purl.org/rss/1.0/modules/content/'
MEDIA_NS = 'http://search.yahoo.com/mrss/'
DC_NS = 'http://purl.org/dc/elements/1.1/'
ATOM_NS = 'http://www.w3.org/2005/Atom'

ET.register_namespace('content', CONTENT_NS)
ET.register_namespace('media', MEDIA_NS)
ET.register_namespace('dc', DC_NS)
ET.register_namespace('atom', ATOM_NS)

RSS_PATHS = {
    'ru': '/rss.xml',
    'en': '/en/rss.xml',
    'es': '/es/rss.xml',
    'pt': '/pt/rss.xml',
    'fr': '/fr/rss.xml',
    'he': '/he/rss.xml',
}
JOURNAL_RSS_PATH = '/en/journal/rss.xml'

CHANNEL_META = {
    'ru': (
        'FLUXIXO — Полезные находки и обзоры с AliExpress',
        '/catalog/',
        'Ежедневно пополняемая коллекция практичных находок с AliExpress: честные разборы в 4 блоках, ограничения и памятки перед заказом.',
        'ru',
    ),
    'en': (
        'FLUXIXO — Curated AliExpress Finds & Honest Buying Guides',
        '/',
        'Independent editorial catalog of practical AliExpress finds across nine everyday worlds, backed by honest four-part reviews and pre-order checklists.',
        'en-us',
    ),
    'es': (
        'FLUXIXO — Hallazgos útiles y guías de compra en AliExpress',
        '/es/',
        'Colección editorial de hallazgos prácticos de AliExpress con análisis honestos en cuatro bloques, comparativas y revisiones antes de pedir.',
        'es-mx',
    ),
    'pt': (
        'FLUXIXO — Achados úteis e guias de compra no AliExpress',
        '/pt/',
        'Seleção editorial de achados práticos do AliExpress com análises honestas em quatro blocos, limitações reais e checklist antes da compra.',
        'pt-br',
    ),
    'fr': (
        'FLUXIXO — Trouvailles utiles et guides d’achat AliExpress',
        '/fr/',
        'Sélection éditoriale de trouvailles pratiques sur AliExpress avec avis honnêtes en quatre volets, comparatifs et contrôles avant commande.',
        'fr',
    ),
    'he': (
        'FLUXIXO — מציאות שימושיות ומדריכי קנייה מ־AliExpress',
        '/he/',
        'אוסף עריכתי של מציאות פרקטיות מ־AliExpress עם סקירות כנות בארבעה חלקים, השוואות ובדיקות לפני הזמנה.',
        'he-il',
    ),
}

CTA_READ_REVIEW = {
    'ru': 'Открыть полный обзор на FLUXIXO →',
    'en': 'Read the full 4-part review on FLUXIXO →',
    'es': 'Ver análisis completo en FLUXIXO →',
    'pt': 'Ler análise completa na FLUXIXO →',
    'fr': 'Lire le dossier complet sur FLUXIXO →',
    'he': 'לסקירה המלאה ב־FLUXIXO →',
}

CTA_READ_GUIDE = {
    'ru': 'Читать памятку целиком на FLUXIXO →',
    'en': 'Read the complete buying guide on FLUXIXO →',
    'es': 'Leer la guía completa en FLUXIXO →',
    'pt': 'Ler o guia completo na FLUXIXO →',
    'fr': 'Lire le guide complet sur FLUXIXO →',
    'he': 'למדריך המלא ב־FLUXIXO →',
}

GUIDE_CATEGORY = {
    'ru': 'Памятки покупателя',
    'en': 'Buying Guides',
    'es': 'Guías de compra',
    'pt': 'Guias de compra',
    'fr': 'Guides d’achat',
    'he': 'מדריכי קנייה',
}

AFFILIATE_NOTICE = {
    'ru': 'Раскрытие: FLUXIXO — независимый обзорный проект и может получать комиссию по партнёрским ссылкам на сайте.',
    'en': 'Affiliate disclosure: FLUXIXO is an independent editorial guide and may earn a commission from links on our site.',
    'es': 'Divulgación de afiliados: FLUXIXO es una guía editorial independiente y puede recibir comisión por enlaces en nuestro sitio.',
    'pt': 'Divulgação de afiliados: A FLUXIXO é um guia editorial independente e pode receber comissão por links no site.',
    'fr': 'Transparence affiliation : FLUXIXO est un guide éditorial indépendant et peut percevoir une commission via les liens du site.',
    'he': 'גילוי נאות: FLUXIXO הוא מדריך עריכתי עצמאי ועשוי לקבל עמלה מקישורים באתר.',
}

MIME_BY_EXT = {
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.png': 'image/png',
    '.webp': 'image/webp',
}


def rss_path_for_lang(lang: str) -> str:
    return RSS_PATHS.get(lang, '/en/rss.xml')


def _load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def _load_product_dates() -> dict[str, datetime]:
    """Resolve publication timestamps from the daily ledger and Pinterest baseline state."""
    dates: dict[str, datetime] = {}
    ledger = _load_json(REPO_ROOT / 'data' / 'fluxixo_daily_ledger.json', {})
    for day, rows in (ledger.get('days') or {}).items():
        if not isinstance(rows, list):
            continue
        try:
            dt = datetime.fromisoformat(f'{day}T13:30:00+00:00')
        except ValueError:
            continue
        for row in rows:
            pid = (row or {}).get('catalog_id')
            if isinstance(pid, str) and pid:
                dates[pid] = dt
    for row in (ledger.get('validation_runs') or {}).values():
        pid = (row or {}).get('catalog_id')
        day = (row or {}).get('day')
        if isinstance(pid, str) and pid and isinstance(day, str) and pid not in dates:
            try:
                dates[pid] = datetime.fromisoformat(f'{day}T13:30:00+00:00')
            except ValueError:
                pass
    pin_state = _load_json(TOOLS_DIR / 'pinterest-feed-state.json', {})
    for pid, ts in (pin_state.get('first_seen') or {}).items():
        if pid not in dates and isinstance(ts, str):
            try:
                dates[pid] = datetime.fromisoformat(ts.replace('Z', '+00:00')).astimezone(timezone.utc)
            except ValueError:
                pass
    return dates


def _parse_iso_day(day: str | None, fallback: datetime) -> datetime:
    if isinstance(day, str) and day:
        try:
            return datetime.fromisoformat(f'{day.strip()}T12:00:00+00:00')
        except ValueError:
            pass
    return fallback


def _resolve_media(dist: Path, *, product: dict | None = None, article: dict | None = None, products_by_id: dict | None = None):
    """Return (public_url, mime_type, file_bytes, width, height) for a unique >=500px image."""
    rel_candidates: list[str] = []
    if article is not None:
        if isinstance(article.get('image'), str) and article['image']:
            rel_candidates.append(article['image'])
        pref = article.get('preferred_product')
        if isinstance(pref, str):
            rel_candidates.append(f'assets/pinterest/{pref}.jpg')
            if products_by_id and pref in products_by_id and products_by_id[pref].get('image'):
                rel_candidates.append(products_by_id[pref]['image'])
        rel_candidates.append('assets/journal/buying-checklist.png')
    elif product is not None:
        pid = product.get('id', '')
        src_rel = product.get('image', '')
        src_file = dist / src_rel if src_rel else None
        if pid and src_file and src_file.is_file():
            pin_path = _render_pinterest_jpeg(dist, src_file, pid)
            rel_candidates.append(pin_path.relative_to(dist).as_posix())
        if src_rel:
            rel_candidates.append(src_rel)

    for rel in rel_candidates:
        rel_clean = rel.lstrip('/')
        target = dist / rel_clean
        if not target.is_file() or target.stat().st_size <= 0:
            continue
        ext = target.suffix.lower()
        mime = MIME_BY_EXT.get(ext, 'image/jpeg')
        try:
            with Image.open(target) as im:
                width, height = im.size
        except OSError:
            width, height = 800, 800
        return f'{ORIGIN}/{rel_clean}', mime, target.stat().st_size, width, height
    return None, None, 0, 0, 0


def _append_item(
    channel: ET.Element,
    *,
    title: str,
    link: str,
    guid: str,
    pub_dt: datetime,
    category: str,
    description: str,
    content_html: str,
    media_info: tuple[str | None, str | None, int, int, int],
) -> None:
    item = ET.SubElement(channel, 'item')
    ET.SubElement(item, 'title').text = title
    ET.SubElement(item, 'link').text = link
    ET.SubElement(item, 'guid', {'isPermaLink': 'true'}).text = guid
    ET.SubElement(item, 'pubDate').text = format_datetime(pub_dt.astimezone(timezone.utc))
    ET.SubElement(item, f'{{{DC_NS}}}creator').text = 'FLUXIXO Editorial'
    ET.SubElement(item, 'category').text = category
    ET.SubElement(item, 'description').text = description
    ET.SubElement(item, f'{{{CONTENT_NS}}}encoded').text = content_html
    media_url, mime, byte_len, width, height = media_info
    if media_url and mime:
        ET.SubElement(item, 'enclosure', {
            'url': media_url,
            'type': mime,
            'length': str(byte_len),
        })
        media_attrs = {
            'url': media_url,
            'type': mime,
            'medium': 'image',
        }
        if width and height:
            media_attrs['width'] = str(width)
            media_attrs['height'] = str(height)
        ET.SubElement(item, f'{{{MEDIA_NS}}}content', media_attrs)


def _format_product_html(
    *,
    title: str,
    headline: str,
    summary: str,
    editorial: dict,
    lang: str,
    page_url: str,
    media_url: str | None,
) -> str:
    parts: list[str] = []
    if media_url:
        parts.append(f'<figure><img src="{e(media_url)}" alt="{e(title)}" /></figure>')
    if headline:
        parts.append(f'<p><strong>{e(headline)}</strong></p>')
    parts.append(f'<p>{e(summary)}</p>')
    headings = MORE_HEADINGS.get(lang, MORE_HEADINGS['en'])
    for field in ('who', 'skip', 'compare'):
        val = (editorial or {}).get(field)
        if isinstance(val, str) and val.strip():
            parts.append(f'<h2>{e(headings[field])}</h2><p>{e(val.strip())}</p>')
    checks = (editorial or {}).get('check') or []
    if checks:
        lis = ''.join(f'<li>{e(str(c).strip())}</li>' for c in checks if str(c).strip())
        if lis:
            parts.append(f'<h2>{e(headings["check"])}</h2><ul>{lis}</ul>')
    parts.append(f'<p><a href="{e(page_url)}">{e(CTA_READ_REVIEW.get(lang, CTA_READ_REVIEW["en"]))}</a></p>')
    parts.append(f'<p><small>{e(AFFILIATE_NOTICE.get(lang, AFFILIATE_NOTICE["en"]))}</small></p>')
    return '\n'.join(parts)


def _format_guide_html(
    *,
    title: str,
    desc: str,
    sections: list[tuple[str, str]],
    lang: str,
    page_url: str,
    media_url: str | None,
) -> str:
    parts: list[str] = []
    if media_url:
        parts.append(f'<figure><img src="{e(media_url)}" alt="{e(title)}" /></figure>')
    parts.append(f'<p>{e(desc)}</p>')
    for h2, body in sections:
        parts.append(f'<h2>{e(h2)}</h2><p>{e(body)}</p>')
    parts.append(f'<p><a href="{e(page_url)}">{e(CTA_READ_GUIDE.get(lang, CTA_READ_GUIDE["en"]))}</a></p>')
    parts.append(f'<p><small>{e(AFFILIATE_NOTICE.get(lang, AFFILIATE_NOTICE["en"]))}</small></p>')
    return '\n'.join(parts)


def _new_channel(title: str, home_url: str, feed_url: str, description: str, lang_code: str, last_dt: datetime):
    rss = ET.Element('rss', {'version': '2.0'})
    channel = ET.SubElement(rss, 'channel')
    ET.SubElement(channel, f'{{{ATOM_NS}}}link', {
        'href': feed_url,
        'rel': 'self',
        'type': 'application/rss+xml',
    })
    ET.SubElement(channel, 'title').text = title
    ET.SubElement(channel, 'link').text = home_url
    ET.SubElement(channel, 'description').text = description
    ET.SubElement(channel, 'language').text = lang_code
    ET.SubElement(channel, 'lastBuildDate').text = format_datetime(last_dt.astimezone(timezone.utc))
    return rss, channel


def _serialize_rss(rss: ET.Element) -> str:
    ET.indent(rss, space='  ')
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(rss, encoding='unicode') + '\n'


def _product_localized(product: dict, i18n_data: dict, lang: str) -> tuple[str, str, str, str]:
    pid = product['id']
    if lang == 'ru':
        name = product.get('name', '')
        headline = ' '.join(product.get('headline') or [])
        desc = product.get('description', '')
        cat = L.category_key(product.get('category', '')) or product.get('category', '')
    else:
        tr = (i18n_data.get('products') or {}).get(pid, {}).get(lang, {}) or {}
        name = tr.get('name') or product.get('name', '')
        headline = ' '.join(tr.get('headline') or product.get('headline') or [])
        desc = tr.get('description') or product.get('description', '')
        cat_key = L.category_key(product.get('category', '')) or product.get('category', '')
        cat = ((i18n_data.get('cats') or {}).get(cat_key, {}) or {}).get(lang) or cat_key
    return name.strip(), headline.strip(), desc.strip(), str(cat).strip()


def _guide_entries(
    dist: Path,
    lang: str,
    products_by_id: dict[str, dict],
    now: datetime,
    limit: int | None = None,
) -> list[dict]:
    entries = []
    default_dt = now - timedelta(days=14)
    for idx, art in enumerate(journal_pages.all_articles()):
        tr = (art.get('translations') or {}).get(lang)
        if not tr:
            continue
        _, meta_desc, h1, sections = tr
        slug = art['slug']
        path = journal_pages.article_path(lang, slug)
        clean_url = f'{ORIGIN}{path}'
        day = (art.get('modified_dates') or {}).get(lang) or art.get('modified') or art.get('date')
        pub_dt = _parse_iso_day(day, default_dt - timedelta(hours=idx))
        media_info = _resolve_media(dist, article=art, products_by_id=products_by_id)
        html_body = _format_guide_html(
            title=h1,
            desc=meta_desc,
            sections=sections,
            lang=lang,
            page_url=clean_url,
            media_url=media_info[0],
        )
        notice = AFFILIATE_NOTICE.get(lang, AFFILIATE_NOTICE['en'])
        entries.append({
            'kind': 'guide',
            'sort_dt': pub_dt,
            'title': h1,
            'link': f'{clean_url}?utm_source=rss&utm_medium=organic',
            'guid': clean_url,
            'pub_dt': pub_dt,
            'category': GUIDE_CATEGORY.get(lang, 'Buying Guides'),
            'description': f'{meta_desc} {notice}',
            'content_html': html_body,
            'media_info': media_info,
        })
    entries.sort(key=lambda row: row['sort_dt'], reverse=True)
    return entries[:limit] if limit else entries


def build_language_rss(
    dist: Path,
    products: list[dict],
    i18n_data: dict,
    lang: str,
    *,
    now: datetime | None = None,
    editorial_map: dict | None = None,
    ru_long_map: dict | None = None,
    product_dates: dict[str, datetime] | None = None,
    product_limit: int = 25,
    guide_limit: int = 15,
) -> str:
    """Build a Flipboard/Feedly-compliant RSS 2.0 feed for one FLUXIXO storefront language."""
    dist = Path(dist).resolve()
    now_dt = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if editorial_map is None:
        editorial_map = _load_json(TOOLS_DIR / 'product_editorial.json', {})
    if ru_long_map is None:
        ru_long_map = _load_json(TOOLS_DIR / 'ru_long_copy.json', {})
    if product_dates is None:
        product_dates = _load_product_dates()

    public_products = [p for p in products if not p.get('demo')]
    by_id = {p['id']: p for p in public_products}

    ch_title, ch_path, ch_desc, ch_lang = CHANNEL_META[lang]
    feed_url = f'{ORIGIN}{rss_path_for_lang(lang)}'
    entries: list[dict] = []

    for idx, p in enumerate(public_products[:product_limit]):
        pid = p['id']
        name, headline, desc, cat = _product_localized(p, i18n_data, lang)
        if not name or not desc:
            continue
        ed = ((editorial_map.get(pid) or {}).get(lang) or {})
        if not ed and lang == 'ru':
            ed = ru_long_map.get(pid) or {}
        clean_url = f'{ORIGIN}{L.product_path(p, lang)}'
        pub_dt = product_dates.get(pid) or (now_dt - timedelta(days=2 + idx // 2, hours=idx % 12))
        media_info = _resolve_media(dist, product=p)
        html_body = _format_product_html(
            title=name,
            headline=headline,
            summary=desc,
            editorial=ed,
            lang=lang,
            page_url=clean_url,
            media_url=media_info[0],
        )
        notice = AFFILIATE_NOTICE.get(lang, AFFILIATE_NOTICE['en'])
        entries.append({
            'kind': 'product',
            'sort_dt': pub_dt,
            'title': f'{name} — {cat}' if cat else name,
            'link': f'{clean_url}?utm_source=rss&utm_medium=organic',
            'guid': clean_url,
            'pub_dt': pub_dt,
            'category': cat or 'FLUXIXO',
            'description': f'{desc} {notice}',
            'content_html': html_body,
            'media_info': media_info,
        })

    entries.extend(_guide_entries(dist, lang, by_id, now_dt, limit=guide_limit))
    entries.sort(key=lambda row: (row['sort_dt'], row['title']), reverse=True)
    last_dt = entries[0]['sort_dt'] if entries else now_dt
    rss, channel = _new_channel(ch_title, f'{ORIGIN}{ch_path}', feed_url, ch_desc, ch_lang, last_dt)
    for row in entries:
        _append_item(
            channel,
            title=row['title'],
            link=row['link'],
            guid=row['guid'],
            pub_dt=row['pub_dt'],
            category=row['category'],
            description=row['description'],
            content_html=row['content_html'],
            media_info=row['media_info'],
        )
    return _serialize_rss(rss)


def build_journal_rss(
    dist: Path,
    products: list[dict],
    *,
    lang: str = 'en',
    now: datetime | None = None,
) -> str:
    """Build a dedicated long-form Buying Guides RSS 2.0 feed for Flipboard & newsreaders."""
    dist = Path(dist).resolve()
    now_dt = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    by_id = {p['id']: p for p in products if not p.get('demo')}
    entries = _guide_entries(dist, lang, by_id, now_dt, limit=None)
    last_dt = entries[0]['sort_dt'] if entries else now_dt
    ui = journal_pages.JOURNAL_UI[lang]
    rss, channel = _new_channel(
        f'FLUXIXO Journal — {ui["h1"]}',
        f'{ORIGIN}{journal_pages.index_path(lang)}',
        f'{ORIGIN}{JOURNAL_RSS_PATH}',
        ui['desc'],
        'en-us' if lang == 'en' else lang,
        last_dt,
    )
    for row in entries:
        _append_item(
            channel,
            title=row['title'],
            link=row['link'],
            guid=row['guid'],
            pub_dt=row['pub_dt'],
            category=row['category'],
            description=row['description'],
            content_html=row['content_html'],
            media_info=row['media_info'],
        )
    return _serialize_rss(rss)


def write_all_rss_feeds(dist: Path, products: list[dict], i18n_data: dict, *, now: datetime | None = None) -> list[str]:
    """Write all 6 localized storefront feeds plus the English Journal RSS feed into `dist`."""
    dist = Path(dist).resolve()
    now_dt = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    editorial_map = _load_json(TOOLS_DIR / 'product_editorial.json', {})
    ru_long_map = _load_json(TOOLS_DIR / 'ru_long_copy.json', {})
    product_dates = _load_product_dates()
    written: list[str] = []

    for lang, rel_url in RSS_PATHS.items():
        rel_path = rel_url.lstrip('/')
        xml = build_language_rss(
            dist,
            products,
            i18n_data,
            lang,
            now=now_dt,
            editorial_map=editorial_map,
            ru_long_map=ru_long_map,
            product_dates=product_dates,
        )
        dest = dist / rel_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(xml, encoding='utf-8', newline='\n')
        written.append(rel_path)

    j_rel = JOURNAL_RSS_PATH.lstrip('/')
    j_dest = dist / j_rel
    j_dest.parent.mkdir(parents=True, exist_ok=True)
    j_dest.write_text(build_journal_rss(dist, products, lang='en', now=now_dt), encoding='utf-8', newline='\n')
    written.append(j_rel)
    return written
