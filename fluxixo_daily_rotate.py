#!/usr/bin/env python3
"""
Daily Catalog Accumulator, Builder & Release Runner for FLUXIXO (https://www.fluxixo.shop/).
- NEVER deletes any existing products, images, or HTML pages from the catalog.
- Adds +3 new unique studio products every day at the front of the collection, continuously growing the catalog.
- Routes ALL copy/vision/image generation strictly via Cloudflare Workers AI + GitHub (rembg Slots 1-2 +
  FLUX.2 Klein 9B/4B Slot 3 active effect in hybrid mode; zero Google/Gemini dependency).
- Uses Cloudflare Autopilot Worker (`CLOUDFLARE_AUTOPILOT_URL`), Workers AI (`env.AI`), GitHub Models/Actions,
  and Cloudflare Pages (`dealvault` -> https://www.fluxixo.shop/).
- Rebuilds SEO pages, sitemap.xml, and hashed release bundle.
"""
import argparse
from contextlib import contextmanager
import hashlib
import hmac
import json
import os
import re
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
import requests

REPO_ROOT = Path(__file__).resolve().parent
SITE_ROOT = REPO_ROOT / "fluxixo_site" if (REPO_ROOT / "fluxixo_site").exists() else REPO_ROOT
DIST = SITE_ROOT / "dist"
RELEASE = SITE_ROOT / "release"
RELEASE_PAGES = SITE_ROOT / "release_pages"
RESERVE_DIR = SITE_ROOT / "reserve"
RESERVE_IMAGES = RESERVE_DIR / "images"
RESERVE_ORIGINALS = RESERVE_DIR / "originals"
LEDGER_PATH = REPO_ROOT / "data" / "fluxixo_daily_ledger.json"

ACCOUNT_ID = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "a4be28e05f73ad2b3939d364ea8b2817")
PROJECT_NAME = "dealvault"
SITE_ORIGIN = "https://www.fluxixo.shop"
BRAND_ACCENT = "#e4007c"
DEFAULT_IMAGE_MODE = "generate"  # Cloudflare FLUX.2 generates all 3 studio views on neutral backdrop, then extracts transparent RGBA cutouts
DEFAULT_IMAGE_PROVIDER = "cloudflare"
DEFAULT_CF_TEXT_MODEL = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"
DEFAULT_CF_IMAGE_MODEL = "@cf/black-forest-labs/flux-2-klein-9b"
DEFAULT_CF_VISION_MODEL = "@cf/meta/llama-4-scout-17b-16e-instruct"
DEFAULT_AUTOPILOT_URL = "https://fluxixo-autopilot.sayros2601.workers.dev"
API_URL = "https://api-sg.aliexpress.com/sync"

# Unique product discovery pool for automatic cloud replenishment when reserve_pool runs low
CLOUD_DISCOVERY_POOL = [
    ("find-060-tire-inflator", "portable cordless car tire inflator digital air compressor", "BR", "Бразилия", "Аккумуляторный компрессор", ["Воздух", "в дороге."], "В дороге", "Портативный компрессор с цифровым манометром и автостопом для подкачки шин автомобиля, мотоцикла или велосипеда.", "blue"),
    ("find-061-neck-massager", "smart pulse neck massager heating wireless portable", "ES", "Испания", "Импульсный массажёр шеи", ["Отдых", "для шеи."], "Уход", "Лёгкий дугообразный массажёр с прогревом и импульсными электродами для расслабления мышц шеи.", "coral"),
    ("find-062-coffee-scale", "digital espresso coffee scale timer pour over led", "FR", "Франция", "Кофейные весы с таймером", ["Точный", "пролив."], "Кухня", "Кухонные весы с секундомером и скрытым LED-экраном для заваривания фильтр-кофе и эспрессо.", "sand"),
    ("find-063-cable-tester", "network cable tester rj45 rj11 lan wire tracker", "BR", "Бразилия", "Тестер сетевого кабеля", ["Проверка", "линии."], "Инструменты", "Двухблочный прибор со светодиодной индикацией для быстрой прозвонки витой пары и патч-кордов.", "lavender"),
    ("find-064-book-light", "rechargeable amber book reading light clip on led", "ES", "Испания", "Клипса-фонарик для чтения", ["Тёплый", "свет страницы."], "Дом", "Миниатюрная лампа на гибкой ножке с прищепкой для чтения бумажных книг без нагрузки на глаза.", "rose"),
    ("find-065-spice-grinder", "electric gravity salt pepper grinder adjustable coarseness", "FR", "Франция", "Гравитационная мельница", ["Свежий", "помол."], "Кухня", "Электрическая мельница для соли и перца с керамическими жерновами и автоматическим включением при наклоне.", "blue"),
    ("find-066-shoe-dryer", "portable electric shoe dryer warmer sterilization folding", "BR", "Бразилия", "Сушилка для обуви", ["Сухая", "пара."], "Дом", "Складная электрическая сушилка с таймером и мягким обдувом для бережного ухода за обувью.", "coral"),
    ("find-067-pill-organizer", "weekly travel metal pill organizer waterproof case", "ES", "Испания", "Дорожный органайзер капсул", ["Порядок", "в мелочах."], "В дороге", "Герметичный секционный пенал из анодированного сплава для удобного хранения витаминов в поездке.", "sand"),
    ("find-068-screen-cleaner", "2 in 1 screen cleaner spray microfiber block phone laptop", "FR", "Франция", "Спрей-брусок для экранов", ["Чистый", "дисплей."], "Техника", "Компактный флакон-пульверизатор в оболочке из микрофибры для быстрой очистки экрана смартфона и ноутбука.", "lavender"),
    ("find-069-luggage-scale", "digital hanging luggage scale portable travel suitcase", "BR", "Бразилия", "Дорожный безмен для багажа", ["Точный", "вес чемодана."], "В дороге", "Карманные подвесные весы на прочном ремешке с ЖК-экраном для взвешивания чемоданов перед вылетом.", "rose"),
    ("find-070-milk-thermometer", "digital kitchen probe thermometer cooking liquid candy", "ES", "Испания", "Кулинарный щуп-термометр", ["Контроль", "градуса."], "Кухня", "Тонкий стальной термощуп с мгновенным откликом на цифровом дисплее для напитков, сиропов и выпечки.", "blue"),
    ("find-071-key-safe", "wall mounted combination key lock box weatherproof", "FR", "Франция", "Кодовый мини-сейф для ключей", ["Доступ", "по коду."], "Дом", "Настенный металлический бокс с кодовым замком и защитной крышкой для безопасного хранения запасных ключей.", "coral"),
    ("find-072-usb-tester", "usb c tester digital voltmeter ammeter power meter", "BR", "Бразилия", "USB-тестер тока и напряжения", ["Замер", "заряда."], "Техника", "Компактный прибор с цветным экраном показывает напряжение, ток и мощность зарядки через порт USB-C.", "sand"),
    ("find-073-cabinet-light", "rechargeable motion sensor under cabinet led light bar magnetic", "MX", "Мексика", "Светильник с датчиком движения", ["Свет", "по шагу."], "Дом", "Тонкая аккумуляторная LED-планка на магнитном креплении включается при движении в шкафу, на кухне или в коридоре.", "lavender"),
    ("find-074-oil-sprayer", "glass olive oil sprayer bottle kitchen cooking mister", "BR", "Бразилия", "Распылитель масла для кухни", ["Тонкий", "слой масла."], "Кухня", "Стеклянная бутылка с помпой распыляет масло мелким облаком для сковороды, салата, гриля и аэрогриля.", "rose"),
    ("find-075-seat-gap-organizer", "car seat gap filler organizer storage box cup holder", "MX", "Мексика", "Органайзер в щель у сиденья", ["Всё", "под рукой."], "В дороге", "Узкий карман-вставка между сиденьем и консолью автомобиля удерживает телефон, ключи, карты и мелочи.", "blue"),
    ("find-076-digital-caliper", "digital vernier caliper 150mm stainless steel lcd measuring tool", "BR", "Бразилия", "Цифровой штангенциркуль", ["Точность", "до сотых."], "Инструменты", "Стальной измерительный инструмент с ЖК-экраном для замера наружных и внутренних размеров и глубины деталей.", "coral"),
    ("find-077-scalp-massager", "electric scalp massager rechargeable head kneading waterproof", "MX", "Мексика", "Электрический массажёр для головы", ["Отдых", "для головы."], "Уход", "Беспроводной массажёр с вращающимися силиконовыми насадками мягко разминает кожу головы дома и в душе.", "sand"),
    ("find-078-hand-gripper", "adjustable hand grip strengthener counter forearm trainer", "BR", "Бразилия", "Кистевой эспандер со счётчиком", ["Крепкий", "хват."], "Спорт", "Пружинный тренажёр для кисти и предплечья с регулировкой нагрузки и механическим счётчиком сжатий.", "lavender"),
    ("find-079-camping-lantern", "rechargeable led camping lantern magnetic hook tent light", "MX", "Мексика", "Аккумуляторный кемпинговый фонарь", ["Свет", "в палатке."], "На природе", "Подвесной светодиодный фонарь с крючком, магнитом и несколькими режимами яркости для палатки и стоянки.", "rose"),
    ("find-080-paw-cleaner", "dog paw cleaner cup silicone portable pet foot washer", "BR", "Бразилия", "Лапомойка для собак", ["Чистые", "лапы."], "Питомцы", "Стакан с мягкими силиконовыми щетинками внутри помогает смыть грязь с лап собаки после прогулки.", "blue"),
    ("find-081-presenter-remote", "wireless presenter remote clicker usb powerpoint slide pointer", "MX", "Мексика", "Беспроводной пульт для презентаций", ["Слайды", "одним нажатием."], "Техника", "Компактный кликер с USB-приёмником переключает слайды и управляет показом презентации на расстоянии.", "coral"),
    ("find-082-soap-dispenser", "automatic touchless foaming soap dispenser rechargeable sensor", "BR", "Бразилия", "Сенсорный дозатор мыла", ["Пена", "без касаний."], "Дом", "Аккумуляторный диспенсер с инфракрасным датчиком выдаёт порцию мыльной пены, когда подносишь ладонь.", "sand"),
    ("find-083-spoon-scale", "digital measuring spoon scale kitchen gram electronic lcd", "MX", "Мексика", "Мерная ложка-весы", ["Грамм", "в ложке."], "Кухня", "Электронная ложка с ЖК-экраном на ручке взвешивает специи, муку, чай и другие сыпучие продукты.", "lavender"),
    ("find-084-sunshade-umbrella", "car windshield sun shade umbrella foldable front window", "BR", "Бразилия", "Зонт-шторка на лобовое стекло", ["Тень", "в салоне."], "В дороге", "Складной солнцезащитный экран раскрывается как зонт и закрывает лобовое стекло автомобиля на стоянке.", "rose"),
    ("find-085-magnetic-wristband", "magnetic wristband tool holder screws nails drill bits", "MX", "Мексика", "Магнитный браслет для крепежа", ["Винты", "на запястье."], "Инструменты", "Тканевый напульсник со встроенными магнитами удерживает саморезы, гвозди, биты и свёрла во время работы.", "blue"),
    ("find-086-makeup-mirror", "rechargeable led travel makeup mirror foldable lighted vanity", "BR", "Бразилия", "Складное зеркало с подсветкой", ["Ровный", "свет."], "Уход", "Компактное аккумуляторное зеркало со светодиодной рамкой и регулировкой яркости для макияжа в поездке.", "coral"),
    ("find-087-ab-roller", "ab roller wheel automatic rebound elbow support core trainer", "MX", "Мексика", "Ролик для пресса с возвратом", ["Сильный", "кор."], "Спорт", "Широкое колесо с пружинным возвратом и упорами для локтей для тренировки мышц пресса и спины дома.", "sand"),
    ("find-088-camping-hammock", "camping hammock with mosquito net portable nylon tree straps", "BR", "Бразилия", "Гамак с москитной сеткой", ["Сон", "под кронами."], "На природе", "Лёгкий нейлоновый гамак со встроенной сеткой от насекомых и стропами для крепления между деревьями.", "lavender"),
    ("find-089-lick-mat", "silicone pet lick mat suction cup slow feeder dog", "MX", "Мексика", "Коврик для слизывания", ["Вкусная", "пауза."], "Питомцы", "Силиконовый рельефный коврик на присосках занимает питомца лакомством во время купания или стрижки когтей.", "rose"),
    ("find-090-endoscope-camera", "usb c endoscope inspection camera waterproof led borescope cable", "BR", "Бразилия", "Гибкая камера-эндоскоп", ["Взгляд", "внутрь."], "Техника", "Тонкая водозащищённая камера на гибком кабеле с подсветкой для осмотра труб, моторов и узких полостей.", "blue"),
    ("find-091-sunrise-alarm", "sunrise alarm clock wake up light bedside nature sounds", "MX", "Мексика", "Будильник с имитацией рассвета", ["Мягкое", "утро."], "Дом", "Прикроватная лампа-будильник постепенно прибавляет яркость перед сигналом и проигрывает звуки природы.", "coral"),
    ("find-092-garlic-chopper", "mini electric garlic chopper usb rechargeable food processor", "BR", "Бразилия", "Мини-измельчитель чеснока", ["Быстрая", "нарезка."], "Кухня", "Компактный аккумуляторный чоппер с чашей и стальными ножами для чеснока, зелени, орехов и перца чили.", "sand"),
    ("find-093-travel-adapter", "universal travel adapter worldwide plug usb c charger international", "MX", "Мексика", "Универсальный дорожный адаптер", ["Розетка", "в любой стране."], "В дороге", "Переходник с выдвижными вилками разных стандартов и портами USB для зарядки устройств в путешествии.", "lavender"),
    ("find-094-electric-screwdriver", "mini electric precision screwdriver set rechargeable magnetic bits", "BR", "Бразилия", "Электрическая отвёртка для точных работ", ["Тонкая", "работа."], "Инструменты", "Аккумуляторная отвёртка-ручка с набором магнитных бит для ремонта телефонов, ноутбуков и мелкой техники.", "rose"),
    ("find-095-brush-cleaner", "electric makeup brush cleaner spinner dryer usb", "MX", "Мексика", "Очиститель кистей для макияжа", ["Чистые", "кисти."], "Уход", "Электрическое устройство с чашей и вращающейся насадкой промывает и подсушивает косметические кисти.", "blue"),
    ("find-096-weighted-hoop", "smart weighted hula hoop detachable links counter fitness", "BR", "Бразилия", "Обруч с грузом и счётчиком", ["Талия", "в движении."], "Спорт", "Разборный обруч из звеньев с грузиком на тросе и счётчиком оборотов для домашних кардиотренировок.", "coral"),
    ("find-097-camp-shower", "portable rechargeable camping shower pump outdoor handheld", "MX", "Мексика", "Портативный походный душ", ["Душ", "без водопровода."], "На природе", "Аккумуляторная помпа с лейкой и шлангом подаёт воду из ведра или канистры на даче, в кемпинге и на пляже.", "sand"),
    ("find-098-pet-water-bottle", "portable dog water bottle travel leak proof drinking cup", "BR", "Бразилия", "Дорожная поилка для собак", ["Вода", "на прогулке."], "Питомцы", "Бутылка с откидной чашей и кнопкой-клапаном позволяет напоить питомца на прогулке и слить остаток обратно.", "lavender"),
    ("find-099-mini-keyboard", "mini wireless keyboard touchpad 2.4g backlit handheld tv box", "MX", "Мексика", "Мини-клавиатура с тачпадом", ["Пульт", "с клавишами."], "Техника", "Карманная беспроводная клавиатура с сенсорной панелью и подсветкой для ТВ-приставок, ПК и проекторов.", "rose"),
    ("find-100-kinetic-doorbell", "wireless doorbell self powered no battery waterproof kinetic", "BR", "Бразилия", "Беспроводной звонок без батареек", ["Гость", "у двери."], "Дом", "Уличная кнопка вырабатывает энергию от нажатия и передаёт сигнал на приёмник в розетке с выбором мелодий.", "blue"),
    ("find-101-cold-brew-maker", "cold brew coffee maker glass pitcher mesh filter", "MX", "Мексика", "Кувшин для колд-брю", ["Холодный", "настой."], "Кухня", "Стеклянный кувшин с мелким сетчатым фильтром для приготовления холодного кофе и чая в холодильнике.", "coral"),
]


def call_ae_api(method: str, extra_params: dict, app_key: str, app_secret: str) -> dict:
    for attempt in range(4):
        time.sleep(1.5 + attempt)
        params = {
            "app_key": app_key,
            "method": method,
            "sign_method": "sha256",
            "timestamp": str(int(time.time() * 1000)),
            **extra_params,
        }
        sorted_str = "".join(f"{k}{v}" for k, v in sorted(params.items()))
        sign = hmac.new(app_secret.encode("utf-8"), sorted_str.encode("utf-8"), hashlib.sha256).hexdigest().upper()
        params["sign"] = sign
        data = urllib.parse.urlencode(params).encode("utf-8")
        req = urllib.request.Request(API_URL, data=data)
        res = json.loads(urllib.request.urlopen(req, timeout=20).read().decode("utf-8"))
        if "error_response" in res and res["error_response"].get("code") == "ApiCallLimit":
            time.sleep(2.5)
            continue
        return res
    return {}


from fluxixo_ai.autonomous import DailyError
from fluxixo_site.tools import yandex_indexnow


def resolve_image_mode() -> str:
    """Return active studio image mode ('hybrid' by default, or 'generate'/'cut' when configured)."""
    raw = (os.environ.get("FLUXIXO_IMAGE_MODE") or "").strip().lower()
    return raw or DEFAULT_IMAGE_MODE


def _load_dpapi_secret(dpapi_name: str) -> str:
    """Load an optional local Windows DPAPI credential without failing in CI or non-Windows hosts."""
    for mod_name in ("fluxixo_site.tools.dpapi_store", "dpapi_store"):
        try:
            mod = __import__(mod_name, fromlist=["load_credential"])
            return (mod.load_credential(dpapi_name) or "").strip()
        except Exception:
            continue
    return ""


def _resolve_cloudflare_token(*, optional: bool = False) -> str:
    """Read CLOUDFLARE_API_TOKEN for Pages release deployment transport only."""
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip() or os.environ.get("CLOUDFLARE_AI_TOKEN", "").strip()
    if token:
        return token
    try:
        from deploy_to_cloudflare import get_token
        token = (get_token() or "").strip()
    except Exception:
        token = ""
    if not token:
        try:
            from fluxixo_ai.image_studio import resolve_cloudflare_ai_token
            token, _ = resolve_cloudflare_ai_token()
            token = (token or "").strip()
        except Exception:
            token = ""
    if not token and not optional:
        raise RuntimeError("CLOUDFLARE_API_TOKEN is missing")
    return token


@contextmanager
def _runtime_cloudflare_env(*, needs_token: bool = False):
    """Temporarily ensure Cloudflare Workers AI + GitHub hybrid defaults without Google/Gemini credentials."""
    defaults = {
        "FLUXIXO_IMAGE_MODE": resolve_image_mode(),
        "FLUXIXO_IMAGE_PROVIDER": DEFAULT_IMAGE_PROVIDER,
        "FLUXIXO_DIRECT_STUDIO_BG": os.environ.get("FLUXIXO_DIRECT_STUDIO_BG", "").strip() or "0",
        "CLOUDFLARE_AUTOPILOT_URL": os.environ.get("CLOUDFLARE_AUTOPILOT_URL", "").strip() or DEFAULT_AUTOPILOT_URL,
        "CLOUDFLARE_ACCOUNT_ID": os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip() or ACCOUNT_ID,
        "FLUXIXO_CF_TEXT_MODEL": os.environ.get("FLUXIXO_CF_TEXT_MODEL", "").strip() or DEFAULT_CF_TEXT_MODEL,
        "FLUXIXO_CF_IMAGE_MODEL": os.environ.get("FLUXIXO_CF_IMAGE_MODEL", "").strip() or DEFAULT_CF_IMAGE_MODEL,
        "FLUXIXO_CF_VISION_MODEL": os.environ.get("FLUXIXO_CF_VISION_MODEL", "").strip() or DEFAULT_CF_VISION_MODEL,
    }
    for env_name, dpapi_name in (
        ("AUTOPILOT_SYNC_TOKEN", "autopilot-sync-token.dpapi"),
    ):
        if not os.environ.get(env_name, "").strip():
            secret_val = _load_dpapi_secret(dpapi_name)
            if secret_val:
                defaults[env_name] = secret_val
    if needs_token and not os.environ.get("CLOUDFLARE_API_TOKEN", "").strip():
        tok = _resolve_cloudflare_token(optional=True)
        if tok:
            defaults["CLOUDFLARE_API_TOKEN"] = tok

    added_keys = []
    prior_provider = os.environ.get("FLUXIXO_IMAGE_PROVIDER")
    changed_provider = False
    try:
        for key, value in defaults.items():
            if not os.environ.get(key, "").strip():
                os.environ[key] = value
                added_keys.append(key)
        if os.environ.get("FLUXIXO_IMAGE_PROVIDER", "").strip().lower() not in ("cloudflare", "cf", "workers_ai", "workers-ai"):
            os.environ["FLUXIXO_IMAGE_PROVIDER"] = DEFAULT_IMAGE_PROVIDER
            changed_provider = True
        yield
    finally:
        if changed_provider:
            if prior_provider is None:
                os.environ.pop("FLUXIXO_IMAGE_PROVIDER", None)
            else:
                os.environ["FLUXIXO_IMAGE_PROVIDER"] = prior_provider
        for key in added_keys:
            os.environ.pop(key, None)


def report_autopilot_sync(event: str, details: dict | None = None) -> bool:
    """Non-blocking telemetry sync to Cloudflare Autopilot Worker when CLOUDFLARE_AUTOPILOT_URL is configured."""
    base_url = (os.environ.get("CLOUDFLARE_AUTOPILOT_URL") or DEFAULT_AUTOPILOT_URL).strip().rstrip("/")
    if not base_url:
        return False
    parsed = urllib.parse.urlsplit(base_url)
    if parsed.scheme not in ("https", "http") or not parsed.netloc:
        print(f"Autopilot sync warning ({event}): invalid CLOUDFLARE_AUTOPILOT_URL")
        return False
    target_url = f"{base_url}/api/catalog-sync" if parsed.path in ("", "/") else base_url
    sync_token = (
        os.environ.get("AUTOPILOT_SYNC_TOKEN", "").strip()
        or _load_dpapi_secret("autopilot-sync-token.dpapi")
    )
    if not sync_token:
        print(f"Autopilot sync skipped ({event}): no configured sync credential")
        return False
    text_model = (
        os.environ.get("FLUXIXO_CF_TEXT_MODEL", "").strip()
        or DEFAULT_CF_TEXT_MODEL
    )
    image_model = (
        os.environ.get("FLUXIXO_CF_IMAGE_MODEL", "").strip()
        or DEFAULT_CF_IMAGE_MODEL
    )
    vision_model = (
        os.environ.get("FLUXIXO_CF_VISION_MODEL", "").strip()
        or DEFAULT_CF_VISION_MODEL
    )
    sync_payload = dict(details or {})
    publish_state_path = REPO_ROOT / "data" / "fluxixo_publish_state.json"
    if "publish_state" not in sync_payload and publish_state_path.is_file():
        try:
            sync_payload["publish_state"] = json.loads(publish_state_path.read_text(encoding="utf-8"))
        except Exception:
            pass
    if "ledger_days" not in sync_payload and LEDGER_PATH.is_file():
        try:
            ledger_data = json.loads(LEDGER_PATH.read_text(encoding="utf-8"))
            days = ledger_data.get("days") if isinstance(ledger_data, dict) else None
            if isinstance(days, dict):
                recent_days = sorted(days)[-5:]
                sync_payload["ledger_days"] = {d: days[d] for d in recent_days}
        except Exception:
            pass
    payload = {
        "event": event,
        "project": PROJECT_NAME,
        "site": SITE_ORIGIN,
        "brandColor": BRAND_ACCENT,
        "aiProvider": "cloudflare-workers-ai",
        "imageMode": resolve_image_mode(),
        "imageProvider": DEFAULT_IMAGE_PROVIDER,
        "textModel": text_model,
        "imageModel": image_model,
        "visionModel": vision_model,
        "accountId": os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip() or ACCOUNT_ID,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        **sync_payload,
    }
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "User-Agent": "FLUXIXO-Daily-Rotate/2.0",
        "Authorization": f"Bearer {sync_token}",
    }
    try:
        req = urllib.request.Request(
            target_url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            print(f"Autopilot sync ({event}): HTTP {resp.status}")
            return 200 <= resp.status < 300
    except Exception as exc:
        print(f"Autopilot sync warning ({event}): {exc}")
        return False


def accumulate_catalog(count: int, *, now=None, discover_fn=None, media_fn=None, validation_run_id=None, queue_store=None, refresh_fn=None, preferred_markets=None) -> dict:
    """Add only source-grounded, quality-checked items under the UTC ledger."""
    from fluxixo_ai.autonomous import accumulate
    with _runtime_cloudflare_env(needs_token=False):
        return accumulate(count=count, site_root=SITE_ROOT, dist=DIST, reserve_dir=RESERVE_DIR,
                          ledger_path=LEDGER_PATH, now=now, discover_fn=discover_fn,
                          media_fn=media_fn, validation_run_id=validation_run_id, queue_store=queue_store,
                          refresh_fn=refresh_fn, preferred_markets=preferred_markets)


def deploy_release() -> None:
    token = _resolve_cloudflare_token(optional=False)
    account_id = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip() or ACCOUNT_ID

    env = os.environ.copy()
    env["CLOUDFLARE_API_TOKEN"] = token
    env["CLOUDFLARE_ACCOUNT_ID"] = account_id
    sync_token = (
        os.environ.get("AUTOPILOT_SYNC_TOKEN", "").strip()
        or _load_dpapi_secret("autopilot-sync-token.dpapi")
    )
    if sync_token and not env.get("AUTOPILOT_SYNC_TOKEN"):
        env["AUTOPILOT_SYNC_TOKEN"] = sync_token

    deploy_dir = RELEASE
    if env.get("FLUXIXO_R2_MEDIA_OFFLOAD", "1").strip() != "0":
        try:
            tools_dir = str(SITE_ROOT / "tools")
            if tools_dir not in sys.path:
                sys.path.insert(0, tools_dir)
            import r2_media_sync
            prev_token = os.environ.get("CLOUDFLARE_API_TOKEN")
            prev_sync = os.environ.get("AUTOPILOT_SYNC_TOKEN")
            os.environ["CLOUDFLARE_API_TOKEN"] = token
            if sync_token:
                os.environ["AUTOPILOT_SYNC_TOKEN"] = sync_token
            try:
                sync_res = r2_media_sync.sync_media_to_r2(RELEASE)
                orig_res = r2_media_sync.sync_originals_to_r2(DIST / "assets" / "originals")
                pack_res = r2_media_sync.pack_pages_bundle(RELEASE, RELEASE_PAGES)
                deploy_dir = RELEASE_PAGES
                print(f"[R2 offload] sync={sync_res} originals={orig_res} pack={pack_res}")
                try:
                    from fluxixo_ai import state_checkpoint
                    r2_state_res = state_checkpoint.sync_state_to_r2(root=REPO_ROOT)
                    print(f"[R2 state sync] {r2_state_res}")
                except Exception as st_exc:
                    print(f"[R2 state sync] warning: {st_exc}", file=sys.stderr)
            finally:
                if prev_token is None:
                    os.environ.pop("CLOUDFLARE_API_TOKEN", None)
                else:
                    os.environ["CLOUDFLARE_API_TOKEN"] = prev_token
                if prev_sync is None:
                    os.environ.pop("AUTOPILOT_SYNC_TOKEN", None)
                else:
                    os.environ["AUTOPILOT_SYNC_TOKEN"] = prev_sync
        except Exception as exc:
            print(f"[R2 offload] warning, deploying full release folder: {exc}", file=sys.stderr)
            deploy_dir = RELEASE

    cmd = "npx.cmd" if os.name == "nt" else "npx"
    subprocess.run(
        [
            cmd,
            "wrangler",
            "pages",
            "deploy",
            str(deploy_dir),
            f"--project-name={PROJECT_NAME}",
            "--branch=main",
            "--commit-dirty=true",
            "--commit-message=Deploy FLUXIXO release",
        ],
        env=env,
        check=True,
    )

    zone_id = (os.environ.get("CLOUDFLARE_ZONE_ID") or "0a749e16dd703e724d26aab01f7ca58a").strip()
    if token and zone_id:
        try:
            purge_req = urllib.request.Request(
                f"https://api.cloudflare.com/client/v4/zones/{zone_id}/purge_cache",
                data=json.dumps({"purge_everything": True}).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                    "User-Agent": "FLUXIXO-Daily-Rotate/2.0",
                },
                method="POST",
            )
            with urllib.request.urlopen(purge_req, timeout=15) as resp:
                print(f"[Cloudflare purge] HTTP {resp.status}")
        except Exception as exc:
            print(f"[Cloudflare purge] warning: {exc}", file=sys.stderr)



def _submit_global_indexnow() -> None:
    """Keep the existing multilingual global-hub payload and version state."""
    key_file = SITE_ROOT / "tools" / "indexnow-key.txt"
    sitemap_file = DIST / "sitemap.xml"
    if not key_file.exists() or not sitemap_file.exists():
        return
    key = key_file.read_text(encoding="utf-8").strip()
    urls = [loc.text for loc in ET.parse(sitemap_file).findall(".//{*}loc") if loc.text]
    # Search engines ask for changed pages only; resubmitting the whole site every run gets the signal ignored.
    # A page is sent once per version: its fingerprint is remembered after a successful submission,
    # so a rebuild, a retry or a second deploy on the same day sends nothing new.
    state_file = SITE_ROOT / "tools" / "search-build-state.json"
    sent_file = SITE_ROOT / "tools" / "indexnow-submitted.json"
    origin = "https://www.fluxixo.shop"
    fingerprints = {}
    if state_file.exists():
        state = json.loads(state_file.read_text(encoding="utf-8"))
        fingerprints = {origin + path: entry["sha256"] for path, entry in state.items()}
    sent = json.loads(sent_file.read_text(encoding="utf-8")) if sent_file.exists() else {}
    urls = [url for url in urls if url not in fingerprints or sent.get(url) != fingerprints[url]]
    if not urls:
        print("IndexNow: no pages changed, nothing to submit.")
        return
    payload = {
        "host": "www.fluxixo.shop",
        "key": key,
        "keyLocation": f"https://www.fluxixo.shop/{key}.txt",
        "urlList": urls,
    }
    data = json.dumps(payload).encode("utf-8")
    accepted = False
    for endpoint in ["https://api.indexnow.org/indexnow"]:
        try:
            req = urllib.request.Request(
                endpoint,
                data=data,
                headers={"Content-Type": "application/json; charset=utf-8", "User-Agent": "FLUXIXO-SEO-Bot/2.0"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                print(f"IndexNow ({endpoint}): HTTP {resp.status} for {len(urls)} URLs")
                accepted = accepted or resp.status in (200, 202)
        except urllib.error.HTTPError as e:
            print(f"IndexNow ({endpoint}): HTTP {e.code} for {len(urls)} URLs")
        except Exception as e:
            print(f"IndexNow ({endpoint}) warning: {e}")
    if accepted:
        sent.update({url: fingerprints[url] for url in urls if url in fingerprints})
        sent_file.write_text(json.dumps(dict(sorted(sent.items())), indent=1) + "\n", encoding="utf-8", newline="\n")


def submit_indexnow() -> None:
    # Capture the migration baseline before global success can change its state.
    yandex_indexnow.prepare(SITE_ROOT, DIST)
    _submit_global_indexnow()
    # A global no-op or success must never suppress an independent Yandex retry.
    yandex_indexnow.submit_pending(SITE_ROOT, DIST)


def refresh_clean_affiliate_links(*, limit: int = 0) -> int:
    """Regenerate legacy s.click links that baked pdp_npi currency/region params using AliExpress API."""
    app_key = os.environ.get("ALI_APP_KEY", "").strip()
    app_secret = os.environ.get("ALI_APP_SECRET", "").strip()
    if not app_key or not app_secret:
        print("Affiliate link refresh skipped: ALI_APP_KEY/ALI_APP_SECRET not set.")
        return 0

    from fluxixo_ai.search import AliClient, ApiError, generate_affiliate

    cat_path = DIST / "js" / "catalog.js"
    if not cat_path.is_file():
        return 0
    raw = cat_path.read_text(encoding="utf-8")
    head, body = raw.split("=", 1)
    catalog = json.loads(body.strip().rstrip(";"))
    client = AliClient()
    updated = 0

    for item in catalog.get("products", []):
        if item.get("demo") or item.get("id") == "import-0024":
            continue
        aff_url = item.get("affiliateUrl") or ""
        if not aff_url:
            continue
        try:
            resp = requests.get(
                aff_url,
                allow_redirects=False,
                timeout=10,
                headers={"User-Agent": "Mozilla/5.0"},
            )
            loc = resp.headers.get("Location", "")
        except requests.RequestException as exc:
            print(f"Link check warning ({item.get('id')}): {exc}")
            continue

        if "pdp_npi=" not in loc:
            continue

        pid = str(item.get("sourceProductId") or "").strip()
        if not re.fullmatch(r"[1-9][0-9]{0,31}", pid):
            match = re.search(r"/item/([1-9][0-9]*)\.html", loc)
            if not match:
                print(f"Link refresh skip ({item.get('id')}): unresolved product ID")
                continue
            pid = match.group(1)

        canonical_detail = f"https://www.aliexpress.com/item/{pid}.html"
        for attempt in range(3):
            try:
                clean_url = generate_affiliate(client, {"product_id": pid, "detail_url": canonical_detail})
                verify_resp = requests.get(
                    clean_url,
                    allow_redirects=False,
                    timeout=10,
                    headers={"User-Agent": "Mozilla/5.0"},
                )
                if "pdp_npi=" in verify_resp.headers.get("Location", ""):
                    print(f"Link refresh skip ({item.get('id')}): regenerated URL still contains pdp_npi")
                    break
                item["affiliateUrl"] = clean_url
                item["sourceProductId"] = pid
                item["sourceUrl"] = canonical_detail
                item["sourceDetailUrl"] = canonical_detail
                updated += 1
                print(f"Cleaned affiliate link ({item.get('id')}): {clean_url}")
                break
            except (ApiError, requests.RequestException, ValueError) as exc:
                if attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
                else:
                    print(f"Link refresh warning ({item.get('id')}): {exc}")

        time.sleep(0.35)
        if limit and updated >= limit:
            break

    if updated:
        cat_path.write_text(
            head.rstrip() + " = " + json.dumps(catalog, ensure_ascii=False, indent=2) + ";\n",
            encoding="utf-8",
            newline="\n",
        )
    print(f"Affiliate link refresh complete: {updated} link(s) updated.")
    return updated


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rotate", "--add", dest="add_count", type=int, default=1, help="Number of new products to add (0 to rebuild only)")
    parser.add_argument("--markets", default="", help="Comma-separated preferred target markets for this peak slot (e.g. RU,IL,FR)")
    parser.add_argument("--deploy", action="store_true", help="Deploy an already committed release; requires --add 0")
    parser.add_argument("--validation-run-id", help="One specifically authorized one-item validation run")
    parser.add_argument("--deploy-existing", action="store_true", help="Deploy the previously built and verified release")
    parser.add_argument("--skip-indexnow", action="store_true", help="Do not submit URLs to search engines")
    parser.add_argument("--prepare-only", action="store_true", help="Prepare the catalog batch without building or deploying, so it can be committed first")
    parser.add_argument("--refresh-clean-links", action="store_true", help="Regenerate legacy pdp_npi-polluted affiliate links via AliExpress API")
    args = parser.parse_args()

    preferred_markets = None
    if getattr(args, "markets", ""):
        from fluxixo_ai.discovery_curator import ALL_MARKETS
        parsed = [m.strip().upper() for m in args.markets.split(",") if m.strip()]
        preferred_markets = [m for m in parsed if m in ALL_MARKETS] or None

    if not 0 <= args.add_count <= 3:
        parser.error("--add must be between 0 and 3")
    if args.deploy and args.add_count != 0:
        parser.error("commit and push additions first; deploy separately with --add 0")
    if args.validation_run_id and (args.add_count != 1 or args.deploy):
        parser.error("validation requires --add 1 and no --deploy")
    if args.deploy_existing and (args.add_count != 0 or not args.deploy):
        parser.error("--deploy-existing requires --add 0 --deploy")
    if args.prepare_only and (args.add_count == 0 or args.deploy or args.deploy_existing):
        parser.error("--prepare-only requires --add 1..3 and no deployment flags")
    if args.add_count > 0:
        outcome = accumulate_catalog(args.add_count, validation_run_id=args.validation_run_id, preferred_markets=preferred_markets)
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
                stream.write(f"added={outcome['added']}\n")
                stream.write(f"ids={','.join(outcome.get('ids', []))}\n")
                stream.write(f"deploy={'1' if outcome['added'] or outcome.get('validation_existing') else '0'}\n")
        report_autopilot_sync(
            "prepare" if args.prepare_only else "accumulate",
            {"added": outcome.get("added", 0), "ids": outcome.get("ids", [])},
        )
        if args.validation_run_id and outcome["added"] == 0:
            print("Validation already recorded; rebuild for deployment retry without another product.")

    if args.prepare_only:
        return

    if args.refresh_clean_links and not args.deploy_existing:
        refresh_clean_affiliate_links()

    if not args.deploy_existing:
        # Proofreading corrections and house text rules (French title case, "LED" in Hebrew) for old and new items.
        subprocess.run([sys.executable, str(SITE_ROOT / "tools" / "apply_text_fixes.py")], check=True)
        subprocess.run([sys.executable, str(SITE_ROOT / "tools" / "build_search.py")], check=True)
        # Keep the existing hanging transparent-object design and current routes.
        subprocess.run([sys.executable, str(SITE_ROOT / "redesign" / "build_redesign.py"), "--production"], check=True)
        # Sitemap dates and page fingerprints come from the finished pages, after the design is applied.
        subprocess.run([sys.executable, str(SITE_ROOT / "tools" / "write_sitemaps.py")], check=True)
        yandex_indexnow.prepare(SITE_ROOT, DIST)
        subprocess.run([sys.executable, str(SITE_ROOT / "build_release.py")], check=True)
    # A release with broken pages stops here instead of reaching the live site.
    subprocess.run([sys.executable, str(SITE_ROOT / "tools" / "verify_release.py"), str(RELEASE)], check=True)

    if args.deploy:
        deploy_release()
        if not args.skip_indexnow:
            submit_indexnow()
        for script_name, label in (("tumblr_autopost.py", "Tumblr"), ("wpcom_autopost.py", "WordPress.com")):
            try:
                subprocess.run(
                    [sys.executable, str(SITE_ROOT / "tools" / script_name), "--max-posts", "1"],
                    check=False,
                )
            except Exception as exc:
                print(f"{label} autopost warning: {exc}")
        report_autopilot_sync(
            "deploy",
            {"addCount": args.add_count, "deployExisting": bool(args.deploy_existing)},
        )


if __name__ == "__main__":
    main()
