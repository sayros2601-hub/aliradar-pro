"""Rebuild crawlable FLUXIXO pages, category SEO hubs, RSS/Pinterest feeds, and sitemap."""
from pathlib import Path
from html import escape
from locales import (
    ABOUT, BREADCRUMB_ARIA, CATALOG_TITLE, CATEGORY_TITLE, IMAGE_SIZES, LANGUAGES, DISCLOSURE, STAGE_CAPTION, about_path, alternates,
    card_image, catalog_path, category_key, category_paths, fit_description, fit_title, generate, generate_about,
    header_lang_select, hero_image, item_page_schema, language_links, localize_affiliate_url, product_path, public_facts, sticky_cta, sync_showroom, thumb,
    translations
)
import journal_pages
from pinterest_feed import build_pinterest_feed
import rss_feeds
from PIL import Image
import csv
import hashlib
import io
import json
import re
import secrets
import shutil
from datetime import datetime, timezone
from email.utils import format_datetime
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / 'dist'
ORIGIN = 'https://www.fluxixo.shop'
GOOGLE = 'BUSamFSGELSfaWQEaVVj2QzUgKQvWovtg-ZaHCfKNb0'
BING = '49287D3DFF71EA9430905E14A0A426F2'
# Inlined because the render-blocking stylesheet cost about 900 ms on mobile.
INLINE_CSS = re.sub(r'\s*\n\s*', ' ', re.sub(r'/\*.*?\*/', '', (DIST/'css/search.css').read_text(encoding='utf-8'), flags=re.S)).strip().replace('</', '<\\/')
catalog = json.loads((DIST/'js/catalog.js').read_text(encoding='utf-8').split('=', 1)[1].strip().rstrip(';'))
products = [p for p in catalog['products'] if not p['demo']]
e = escape
i18n = json.loads((ROOT/'tools/i18n_data.json').read_text(encoding='utf-8'))
sync_showroom(DIST, i18n)
first_product = catalog['products'][0]
default_image = first_product['image']

# Clean up obsolete category folder if present
obsolete_cat = DIST / 'categories' / 'raznoe'
if obsolete_cat.exists():
    shutil.rmtree(obsolete_cat, ignore_errors=True)

CAT_SLUGS = {
    'Техника': ('tehnika', 'Гаджеты, электроника и умные аксессуары для дома и работы'),
    'Дом': ('dom', 'Практичные приборы, освещение и полезные находки для уюта и порядка дома'),
    'Кухня': ('kuhnya', 'Кухонные гаджеты, приборы для готовки, вакууматоры и аксессуары для напитков'),
    'В дороге': ('v-doroge', 'Автомобильные аксессуары, дорожные гаджеты и снаряжение для поездок'),
    'Инструменты': ('instrumenty', 'Лазерные дальномеры, паяльники, детекторы и компактный электроинструмент'),
    'Уход': ('uhod', 'Приборы для ухода за собой, стерилизаторы, стайлеры и массажёры'),
    'Спорт': ('sport', 'Спортивные тренажёры, велоаксессуары и инвентарь для домашних тренировок'),
    'На природе': ('na-prirode', 'Снаряжение для кемпинга, рыбалки, походов и активного отдыха'),
    'Питомцы': ('pitomcy', 'Автоматические игрушки, трекеры и аксессуары для собак и кошек'),
    'Для питомцев': ('pitomcy', 'Автоматические игрушки, трекеры и аксессуары для собак и кошек'),
}

def cat_slug(cat_name):
    return CAT_SLUGS.get(cat_name, ('raznoe', 'Интересные находки и аксессуары с AliExpress'))[0]

def cat_desc(cat_name):
    return CAT_SLUGS.get(cat_name, ('raznoe', 'Интересные находки и аксессуары с AliExpress'))[1]

def write(path, text):
    dest = DIST/path
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Fixed line endings keep content hashes, and so sitemap lastmod, equal between Windows and CI builds.
    dest.write_text(text, encoding='utf-8', newline='\n')

def make_thumbnails():
    # The main cut-out and the extra views the daily job adds (product pages switch between them).
    pictures = [image for p in products for image in [p['image'], *(p.get('views') or [])] if isinstance(image, str)]
    for image in pictures:
        source = DIST/image
        if not source.exists():
            continue
        with Image.open(source) as picture:
            IMAGE_SIZES[image] = picture.size
        # 320 serves phone cards and small tiles (they are shown ~145-160px wide), 480/800 the larger slots.
        for width in (320, 480, 800):
            relative = thumb(image, width)
            target = DIST/relative
            # A zero-byte file or a thumbnail older than its source image is rebuilt.
            stale = (
                not (target.exists() and target.stat().st_size)
                or target.stat().st_mtime_ns < source.stat().st_mtime_ns
            )
            if stale:
                target.parent.mkdir(parents=True, exist_ok=True)
                with Image.open(source) as picture:
                    picture.thumbnail((width, width), Image.Resampling.LANCZOS)
                    picture.save(target, 'WEBP', quality=86, method=4)
            with Image.open(target) as picture:
                IMAGE_SIZES[relative] = picture.size

make_thumbnails()

def route(p):
    return '/products/' + p['id'] + '/'

def cat_route(slug):
    return f'/categories/{slug}/'

def structured(data):
    return '<script type="application/ld+json">'+json.dumps(data,ensure_ascii=False).replace('<','\\u003c')+'</script>'

def metadata(title, description, path, image=default_image, language="ru"):
    rss_href = f'{ORIGIN}{rss_feeds.rss_path_for_lang(language)}'
    rss_title = rss_feeds.CHANNEL_META.get(language, rss_feeds.CHANNEL_META['en'])[0]
    rss = f'<link rel="alternate" type="application/rss+xml" title="{e(rss_title)}" href="{rss_href}">\n'
    if language == 'en':
        rss += f'<link rel="alternate" type="application/rss+xml" title="FLUXIXO Journal" href="{ORIGIN}{rss_feeds.JOURNAL_RSS_PATH}">\n'
    return f"""<meta name="theme-color" content="#100f26">
<link rel="canonical" href="{ORIGIN}{path}">
{rss}<meta name="robots" content="index,follow,max-image-preview:large">
<meta property="og:type" content="website"><meta property="og:site_name" content="FLUXIXO">
<meta property="og:title" content="{e(title)}"><meta property="og:description" content="{e(description)}">
<meta property="og:url" content="{ORIGIN}{path}"><meta property="og:image" content="{ORIGIN}/{e(image)}">
<meta property="og:locale" content="{LANGUAGES[language][1]}"><meta name="twitter:card" content="summary_large_image">"""

def page(title, description, path, body, data=None, image=default_image, noindex=False, language='ru', alternate_paths=None, studio_url=None, theme=None, schema=None):
    if schema is not None:
        data = schema
    image = image or default_image
    tag, _, _, catalog_label, showroom, _, _ = LANGUAGES[language]
    direction = 'rtl' if language == 'he' else 'ltr'
    home = studio_url or f'/?lang={language}'
    catalog_url = catalog_path(language)
    disclosure = DISCLOSURE.get(language, DISCLOSURE['ru'])
    meta = metadata(title, description, path, image, language)
    if alternate_paths:
        meta += '\n' + alternates(ORIGIN, alternate_paths)
    if noindex:
        meta = meta.replace('index,follow,max-image-preview:large', 'noindex,follow')
    lang_dropdown = header_lang_select(language, alternate_paths)
    theme_attr = f' data-theme="{theme}"' if theme else ''
    rss_link = '<span>·</span><a href="/rss.xml">RSS</a>' if language == 'ru' else ''
    return f"""<!doctype html>
<html lang="{tag}" dir="{direction}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)}</title><meta name="description" content="{e(description)}"><meta http-equiv="content-language" content="{tag}">{meta}
<link rel="icon" href="/assets/favicon.svg?v=mira213-fluxixo-20261030"><link rel="icon" type="image/png" sizes="96x96" href="/favicon-96x96.png"><link rel="apple-touch-icon" href="/apple-touch-icon.png"><style>{INLINE_CSS}</style>
<script defer src="/js/search-nav.js?v=mira213-fluxixo-20261030"></script>
{structured(data) if data else ''}</head><body{theme_attr}>
<header><a class="brand" href="/?lang={language}">FLUXIXO</a><nav>{lang_dropdown}<a class="nav-pill" href="{catalog_url}">{e(catalog_label)}</a><a class="nav-pill showroom-pill" href="{home}">{e(showroom)}</a></nav></header>
<main>{body}</main><footer><p>{e(disclosure)}</p><div class="footer-links"><a href="{catalog_url}">{e(catalog_label)}</a><span>·</span><a href="{home}">{e(showroom)}</a><span>·</span><a href="{about_path(language)}">{e(ABOUT[language]['nav'])}</a>{rss_link}</div></footer></body></html>"""

# Group products by category slug
by_cat = {}
cat_titles = {}
for p in products:
    slug = cat_slug(p['category'])
    by_cat.setdefault(slug, []).append(p)
    if slug not in cat_titles:
        cat_titles[slug] = 'Питомцы' if slug == 'pitomcy' else p['category']

items = []
for idx, p in enumerate(products):
    path = route(p)
    slug = cat_slug(p['category'])
    c_path = cat_route(slug)
    title = fit_title(p['name'], 'ru')
    seo_desc = fit_description(p['description'], 'ru')
    items.append(
        f'<li><a class="card" href="{path}">'
        f'<div class="card-visual">{card_image(p["image"], p["name"], idx)}</div>'
        f'<p class="eyebrow">{e(p["category"])}</p><h2>{e(p["name"])}</h2><p>{e(p["description"])}</p></a></li>'
    )
    facts = ''.join(f'<dt>{e(f["label"])}</dt><dd>{e(f["value"])}</dd>' for f in public_facts(p))
    facts_block = f'<dl class="specs-grid">{facts}</dl>' if facts else ''
    source = (
        f'<details class="source-details"><summary>Посмотреть исходное фото продавца</summary>'
        f'<img src="/{e(p["original"])}" alt="Исходное фото: {e(p["name"])}" loading="lazy" width="460" height="420">'
        f'<p>Сравните студийную визуализацию с исходным фото. Актуальный вариант и комплектацию уточняйте у продавца.</p></details>'
        if p.get('original') else ''
    )

    same_cat = [other for other in by_cat.get(slug, []) if other['id'] != p['id']]
    if len(same_cat) < 4:
        others = [other for other in products if other['id'] != p['id'] and other not in same_cat]
        same_cat.extend(others[:4 - len(same_cat)])
    rel_cards = ''.join(
        f'<li><a class="card" href="{route(r)}">'
        f'<div class="card-visual">{card_image(r["image"], r["name"], width=300, height=225)}</div>'
        f'<p class="eyebrow">{e(r["category"])}</p><h3>{e(r["name"])}</h3><p>{e(r["description"])}</p></a></li>'
        for r in same_cat[:4]
    )
    related_section = f'<section class="related"><h2>Ещё в категории «<a href="{c_path}">{e(cat_titles[slug])}</a>»</h2><ul class="grid">{rel_cards}</ul></section>'
    headline_ru = ' '.join(p.get('headline', []))
    studio_ru = f"/?lang=ru#{e(p['id'])}"
    cta_ru = (
        f'<a class="button" href="{e(localize_affiliate_url(p["affiliateUrl"], "ru"))}" target="_blank" rel="sponsored noopener"><span>Посмотреть на AliExpress</span><span aria-hidden="true">↗</span></a>'
        if p.get('affiliateUrl') and not p.get('pendingLink')
        else '<p class="muted">Ссылка на продавца уточняется.</p>'
    )
    body = f"""<nav class="breadcrumb" aria-label="Навигационная цепочка"><a href="/?lang=ru">FLUXIXO</a><span class="breadcrumb-sep">/</span><a href="/catalog/">Каталог</a><span class="breadcrumb-sep">/</span><a href="{c_path}">{e(cat_titles[slug])}</a></nav>
<article><div class="product"><figure class="arcade-stage-card">{hero_image(p['image'], p['name'])}<div class="stage-podium-bar" aria-hidden="true"></div><figcaption>{e(STAGE_CAPTION['ru'])}</figcaption></figure><section><p class="eyebrow"><a href="{c_path}">{e(p['category'])}</a></p><h1>{e(p['name'])}</h1><p class="product-headline-sub">{e(headline_ru)}</p><p>{e(p['description'])}</p><div class="cta-row">{cta_ru}<a class="button secondary" href="{studio_ru}">Открыть в 3D-витрине</a></div><p class="affiliate-disclosure">Партнёрская ссылка. FLUXIXO может получить комиссию за покупку. Покупка оформляется на AliExpress.</p>{facts_block}</section></div>{source}{related_section}</article>"""
    # No Product/Offer markup: the catalog holds no verified price or stock, and invented values break search policy.
    data = item_page_schema(ORIGIN, path, title, seo_desc, p['image'], 'ru', f"{p['name']} — {p['description']}", [
        ('FLUXIXO', '/'), ('Каталог', '/catalog/'), (cat_titles[slug], c_path), (p['name'], path)
    ])
    variant_paths = {language: product_path(p, language) for language in ('ru', *translations(i18n, p))}
    body += language_links(variant_paths) + sticky_cta(cta_ru)
    write(path.strip('/')+'/index.html', page(title, seo_desc, path, body, data, p['image'], alternate_paths=variant_paths, studio_url=studio_ru, theme=p.get('theme')))

# Build category hub pages (/categories/<slug>/index.html)
cat_nav_links = []
cat_paths = []
for slug, c_prods in by_cat.items():
    c_name = cat_titles[slug]
    c_path = cat_route(slug)
    cat_paths.append(c_path)
    cat_nav_links.append(f'<a class="button secondary" href="{c_path}">{e(c_name)} ({len(c_prods)})</a>')

cat_bar = '<div class="cat-links">' + ''.join(cat_nav_links) + '</div>'

for slug, c_prods in by_cat.items():
    c_name = cat_titles[slug]
    c_path = cat_route(slug)
    c_cards = ''.join(
        f'<li><a class="card" href="{route(cp)}">'
        f'<div class="card-visual">{card_image(cp["image"], cp["name"], c_idx)}</div>'
        f'<p class="eyebrow">{e(cp["category"])}</p><h2>{e(cp["name"])}</h2><p>{e(cp["description"])}</p></a></li>'
        for c_idx, cp in enumerate(c_prods)
    )
    c_title = CATEGORY_TITLE['ru'].format(cat=c_name)
    c_desc = f"{cat_desc(c_name)}. {len(c_prods)} находок с фото и ссылками на AliExpress."
    c_listing = {
        '@context': 'https://schema.org',
        '@type': 'ItemList',
        'name': f'Категория {c_name} — FLUXIXO',
        'numberOfItems': len(c_prods),
        'itemListElement': [{'@type': 'ListItem', 'position': i+1, 'url': ORIGIN+route(cp), 'name': cp['name']} for i, cp in enumerate(c_prods)]
    }
    c_key = category_key(c_name)
    c_alternates = category_paths(c_key) if c_key else None
    c_locale_bar = language_links(c_alternates) if c_alternates else ''
    c_body = f"""<nav class="breadcrumb" aria-label="{e(BREADCRUMB_ARIA['ru'])}"><a href="/?lang=ru">FLUXIXO</a><span class="breadcrumb-sep">/</span><a href="/catalog/">Каталог</a><span class="breadcrumb-sep">/</span><span>{e(c_name)}</span></nav>
<p class="eyebrow">Рубрика каталога</p><h1>{e(c_name)} ({len(c_prods)})</h1><p>{e(c_desc)}</p>{cat_bar}<ul class="grid">{c_cards}</ul>{c_locale_bar}"""
    write(c_path.strip('/')+'/index.html', page(c_title, c_desc, c_path, c_body, c_listing, c_prods[0]['image'], alternate_paths=c_alternates))

catalog_paths = {language: catalog_path(language) for language in LANGUAGES}
lang_bar = language_links(catalog_paths)

listing = {'@context': 'https://schema.org', '@type': 'ItemList', 'name': 'Каталог FLUXIXO', 'numberOfItems': len(products), 'itemListElement': [{'@type': 'ListItem', 'position': i+1, 'url': ORIGIN+route(p), 'name': p['name']} for i, p in enumerate(products)]}
write('catalog/index.html', page(CATALOG_TITLE['ru'], f'{len(products)} товаров из подборки FLUXIXO: студийные фотографии, описания, рубрики и партнёрские ссылки на AliExpress.', '/catalog/', '<p class="eyebrow">Находки с другой стороны</p><h1>Коллекция FLUXIXO ('+str(len(products))+')</h1><p>Техника, инструменты, товары для дома, кухни, поездок и питомцев. Выберите язык, рубрику или рассмотрите все находки ниже.</p>'+cat_bar+'<ul class="grid">'+''.join(items)+'</ul>'+lang_bar, listing, alternate_paths=catalog_paths))

localized_paths = (
    generate(ORIGIN, i18n, products, page, write, default_image)
    + generate_about(page, write)
    + journal_pages.generate_journal_pages(ORIGIN, products, i18n, page, write, alternates)
)

index = (DIST/'index.html').read_text(encoding='utf-8')
title = 'FLUXIXO | Curated AliExpress Finds'
description = 'Explore gadgets, home and kitchen tools, and travel accessories in the interactive FLUXIXO showroom. Compare studio images with original seller photos.'
meta = metadata(title, description, '/', default_image, 'en')
# The showroom is not a translation of any catalog page, so it stays outside the hreflang clusters.
stage_small = thumb(default_image, 800)
# Phones and tablets get the 800px copy, matching the breakpoint app.js uses for the stage image.
meta += f'\n<link rel="preload" as="image" href="/{e(stage_small)}" media="(max-width: 1100px)" fetchpriority="high"><link rel="preload" as="image" href="/{e(default_image)}" media="(min-width: 1101px)" fetchpriority="high"><link rel="icon" type="image/png" sizes="96x96" href="/favicon-96x96.png"><link rel="apple-touch-icon" href="/apple-touch-icon.png">'
meta += f'\n<meta name="google-site-verification" content="{GOOGLE}"><meta name="msvalidate.01" content="{BING}">'
meta += structured({'@context': 'https://schema.org', '@graph': [
    {'@type': 'WebSite', 'name': 'FLUXIXO', 'url': ORIGIN+'/', 'inLanguage': 'en'},
    {'@type': 'Organization', 'name': 'FLUXIXO', 'url': ORIGIN+'/', 'logo': ORIGIN+'/apple-touch-icon.png'}
]})
block = '<!-- SEARCH START -->\n'+meta+'\n<!-- SEARCH END -->'
if '<!-- SEARCH START -->' in index:
    index = re.sub(r'<!-- SEARCH START -->.*?<!-- SEARCH END -->', lambda _: block, index, flags=re.S)
else:
    index = index.replace('</head>', block+'\n</head>')
index = re.sub(r'<title>.*?</title>', lambda _: f'<title>{e(title)}</title>', index, count=1)
index = re.sub(r'<meta name="description" content="[^"]*">', lambda _: f'<meta name="description" content="{e(description)}">', index, count=1)
first_p = dict(first_product)
first_p.update(translations(i18n, first_product).get('en', {}))
first_p['category'] = i18n['cats'].get(first_product['category'], {}).get('en', first_product['category'])
h1_spans = ' '.join(
    f'<span>{e(line[:-1])}<span class="accent-dot">.</span></span>' if line.endswith('.') else f'<span>{e(line)}</span>'
    for line in first_p['headline']
)
index = re.sub(r'<h1 id="product-heading">.*?</h1>', lambda _: f'<h1 id="product-heading">{h1_spans}</h1>', index, flags=re.S)
index = re.sub(r'<h2 id="product-name">.*?</h2>', lambda _: f'<h2 id="product-name">{e(first_p["name"])}</h2>', index, flags=re.S)
index = re.sub(r'<p id="product-description">.*?</p>', lambda _: f'<p id="product-description">{e(first_p["description"])}</p>', index, flags=re.S)
index = re.sub(r'<span id="product-category">.*?</span>', lambda _: f'<span id="product-category">{e(first_p["category"])}</span>', index)
index = re.sub(r'<span id="object-category">.*?</span>', lambda _: f'<span id="object-category">{e(first_p["category"])}</span>', index)
index = re.sub(r'<span id="collection-count">.*?</span>', lambda _: f'<span id="collection-count">{len(products):02d}</span>', index)
index = re.sub(r'<span id="large-total">.*?</span>', lambda _: f'<span id="large-total">{len(products):02d}</span>', index)
# The first product is in the markup itself, so it can paint before the scripts finish loading.
index = re.sub(r'<div class="product-plane"><img [^>]*fetchpriority="high"[^>]*>',
               lambda _: f'<div class="product-plane"><img src="{e(stage_small)}" alt="{e(first_p["name"])}" draggable="false" decoding="async" fetchpriority="high">',
               index, count=1)
write('index.html', index)

write('404.html', page('Page Not Found | FLUXIXO', 'The requested page was not found on FLUXIXO.', '/404.html', '<p class="eyebrow">404</p><h1>Page not found</h1><p>This link may have changed. Explore the full interactive showroom or browse the catalog below.</p><div class="cta-row"><a class="button" href="/">Open 3D Showroom</a><a class="button secondary" href="/en/">Browse Catalog</a></div>', noindex=True, language='en'))
def build_llms_txt(prods, i18n_data, origin=ORIGIN):
    """Generate GEO-friendly /llms.txt index following llmstxt.org conventions."""
    lines = [
        '# FLUXIXO',
        '',
        ('> Independent 6-language curated showcase of useful AliExpress finds for home, kitchen, workshop, '
         'tech, auto/travel, sports, outdoors, and pets. Every product page pairs transparent studio visuals and '
         'original seller photos with honest 4-block editorial notes (best fit, limitations, comparisons, and '
         'pre-order verification points). FLUXIXO is not a store and never lists static prices or stock; verify '
         'live options and shipping directly on AliExpress.'),
        '',
        '## Core Entry Pages',
        f'- [FLUXIXO English Home]({origin}/): Latest daily finds, 6 worlds, and editorial overview.',
        f'- [Full English Catalog ({len(prods)} items)]({origin}/en/): Complete English product directory.',
        f'- [Русский каталог]({origin}/catalog/): Полная коллекция и обзоры на русском языке.',
        f'- [Catálogo Português (Brasil)]({origin}/pt/): Achadinhos do AliExpress para o Brasil.',
        f'- [Catálogo Español (México)]({origin}/es/): Hallazgos útiles de AliExpress para México.',
        f'- [Catalogue Français]({origin}/fr/): Sélection de trouvailles AliExpress pour la France.',
        f'- [קטלוג בעברית (ישראל)]({origin}/he/): מציאות וגאדג׳טים נבחרים מ־AliExpress לישראל.',
        f'- [About & Affiliate Disclosure]({origin}/en/about/): Methodology, studio visuals, and privacy policy.',
        f'- [О проекте (RU)]({origin}/about/): Принципы отбора, конфиденциальность и контакты редакции.',
        '',
        '## Product Categories',
    ]
    for slug_ru, c_name in sorted(cat_titles.items()):
        c_key = category_key(c_name)
        cnt = len(by_cat.get(slug_ru, []))
        if c_key:
            en_slug = category_paths(c_key)['en']
            en_name = i18n_data.get('cats', {}).get(c_key, {}).get('en', c_name)
            lines.append(f'- [{en_name} ({cnt})]({origin}{en_slug}) · [RU: {c_name}]({origin}/categories/{slug_ru}/)')
        else:
            lines.append(f'- [{c_name} ({cnt})]({origin}/categories/{slug_ru}/)')

    lines.extend(['', '## Buying & Comparison Guides'])
    for art in journal_pages.all_articles():
        slug = art['slug']
        en_tr = art['translations'].get('en')
        ru_tr = art['translations'].get('ru')
        if en_tr:
            en_title = en_tr[0].removesuffix(' | FLUXIXO')
            lines.append(f'- [{en_title}]({origin}{journal_pages.article_path("en", slug)}): {en_tr[1]}')
        elif ru_tr:
            ru_title = ru_tr[0].removesuffix(' | FLUXIXO')
            lines.append(f'- [{ru_title}]({origin}{journal_pages.article_path("ru", slug)}): {ru_tr[1]}')

    lines.extend(['', '## Highlighted Product Reviews'])
    priority_ids = [
        'katord-wifi-repeater', 'find-001-neck-cooler', 'find-024-trekking-poles',
        'import-0024', 'find-008-jump-starter', 'find-055-lint-remover', 'import-0119',
    ]
    by_id = {p['id']: p for p in prods}
    chosen = []
    seen_ids = set()
    for pid in priority_ids + [p['id'] for p in prods]:
        if pid in by_id and pid not in seen_ids:
            chosen.append(by_id[pid])
            seen_ids.add(pid)
        if len(chosen) >= 24:
            break
    for prod in chosen:
        pid = prod['id']
        en_tr = i18n_data.get('products', {}).get(pid, {}).get('en', {})
        title = en_tr.get('name') or prod['name']
        desc = fit_description(en_tr.get('description') or prod['description'], 'en', limit=158)
        en_url = f'{origin}/en/products/{pid}/'
        ru_url = f'{origin}/products/{pid}/'
        lines.append(f'- [{title}]({en_url}) ([RU]({ru_url})): {desc}')

    lines.extend([
        '',
        '## Sitemaps & Machine-Readable Feeds',
        f'- [Sitemap Index]({origin}/sitemap-index.xml)',
        f'- [Master Sitemap]({origin}/sitemap.xml)',
        f'- [RSS Feed (EN)]({origin}/en/rss.xml)',
        f'- [Buying Guides RSS Feed (EN)]({origin}/en/journal/rss.xml)',
        f'- [RSS Feed (RU)]({origin}/rss.xml)',
        f'- [Social Catalog JSON]({origin}/social-feed.json)',
    ])
    return '\n'.join(lines) + '\n'


robots_txt = f"""User-agent: *
Allow: /

Sitemap: {ORIGIN}/sitemap-index.xml
Sitemap: {ORIGIN}/sitemap.xml
"""
write('robots.txt', robots_txt)
write('llms.txt', build_llms_txt(products, i18n))
write('BingSiteAuth.xml', f'<?xml version="1.0" encoding="UTF-8"?>\n<users><user>{BING}</user></users>\n')
keyfile = ROOT/'tools/indexnow-key.txt'
if not keyfile.exists():
    keyfile.write_text(secrets.token_hex(16), encoding='utf-8')
key = keyfile.read_text().strip()
write(key+'.txt', key)
write('indexnow.txt', key)
write('indexnow-key.txt', key)

# Generate Flipboard/Feedly-compliant multilingual RSS 2.0 feeds (/rss.xml, /{lang}/rss.xml, /en/journal/rss.xml)
now_dt = datetime.now(timezone.utc)
rss_feeds.write_all_rss_feeds(DIST, products, i18n, now=now_dt)

# Separate Pinterest subscription: baseline products are permanently excluded.
write('pinterest-new.xml', build_pinterest_feed(
    DIST, products, i18n, ROOT/'tools/pinterest-feed-state.json', now=now_dt))

# Generate Pinterest Bulk Create CSV (/pinterest-feed.csv) & Social feed (/social-feed.json)
from pinterest_feed import _render_pinterest_jpeg
csv_buf = io.StringIO()
writer = csv.writer(csv_buf)
writer.writerow(['Title', 'Media URL', 'Pinterest board', 'Thumbnail', 'Description', 'Link', 'Publish date', 'Keywords'])
social_posts = []
for p in products:
    p_link = f"{ORIGIN}{route(p)}?utm_source=pinterest&utm_medium=organic"
    src_img = DIST / p['image']
    pin_path = _render_pinterest_jpeg(DIST, src_img, p['id']) if src_img.is_file() else None
    img_url = f"{ORIGIN}/assets/pinterest/{p['id']}.jpg" if pin_path else f"{ORIGIN}/{p['image']}"
    writer.writerow([
        f"{p['name']} | Находки FLUXIXO",
        img_url,
        f"FLUXIXO — {p['category']}",
        '',
        f"{p['description']} Смотрите студийный 3D-обзор и сравнение с фото продавца на FLUXIXO.",
        p_link,
        '',
        f"AliExpress, {p['category']}, {p['name']}, находки для дома, гаджеты"
    ])
    en_tr = (i18n.get('products', {}).get(p['id'], {}).get('en') or {})
    en_name = (en_tr.get('name') or p['name']).strip()
    en_desc = (en_tr.get('description') or p['description']).strip()
    en_cat_key = category_key(p['category']) or p['category']
    en_cat = ((i18n.get('cats', {}).get(en_cat_key, {}) or {}).get('en') or en_cat_key).strip()
    en_page_url = f"{ORIGIN}{product_path(p, 'en')}"
    ru_page_url = f"{ORIGIN}{route(p)}"
    social_posts.append({
        'id': p['id'],
        'title': p['name'],
        'category': p['category'],
        'text': f"✨ {p['name']} ({p['category']})\n\n{p['description']}\n\n👉 Подробный обзор и замеры до заказа: {ru_page_url}?utm_source=social&utm_medium=organic\n\n{rss_feeds.AFFILIATE_NOTICE['ru']}",
        'en_title': en_name,
        'en_category': en_cat,
        'en_text': f"{en_name} ({en_cat})\n\n{en_desc}\n\nRead the 4-part review and pre-order checklist on FLUXIXO: {en_page_url}?utm_source=social&utm_medium=organic\n\n{rss_feeds.AFFILIATE_NOTICE['en']}",
        'en_page_url': en_page_url,
        'image_url': img_url,
        'page_url': ru_page_url,
        'affiliate_url': p['affiliateUrl'],
        'tags': [t for t in [en_cat, 'AliExpress Finds', 'Product Review', 'FLUXIXO'] if t],
    })
write('pinterest-feed.csv', csv_buf.getvalue())
write('social-feed.json', json.dumps(social_posts, ensure_ascii=False, indent=2))

all_routes = ['/', '/catalog/'] + localized_paths + sorted(cat_paths) + [route(p) for p in products]
# The storefront design rewrites these pages next, so the page fingerprints and lastmod dates are only
# recorded afterwards, by tools/write_sitemaps.py. The maps written here are an interim copy with stored dates.
write('../tools/sitemap-routes.json', json.dumps(all_routes, indent=1) + '\n')
from write_sitemaps import write_sitemaps
write_sitemaps(DIST, all_routes, update_state=False)
print(f'Built {len(products)} product pages, {len(cat_paths)} category hubs, catalog, rss.xml, pinterest-feed.csv, interim sitemap ({len(all_routes)} URLs), robots, verification and IndexNow files.')
