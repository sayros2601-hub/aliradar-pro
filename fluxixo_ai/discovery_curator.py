"""Rare-gadget discovery, anti-commodity stoplists, pre-search exclusivity, and 6-market verification."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

from .policy import DETAIL, MARKET_CONFIG, MARKETS, QUERY, market_currency, normalize_product, price_to_usd
from .search import HOT, _rows

ALL_MARKETS: tuple[str, ...] = MARKETS  # ('RU', 'US', 'BR', 'MX', 'IL', 'FR')
LANG_TO_MARKET: dict[str, str] = {
    'ru': 'RU',
    'en': 'US',
    'pt': 'BR',
    'es': 'MX',
    'fr': 'FR',
    'he': 'IL',
}

# Commodity household items, replacement parts, and generic clutter buyers already have everywhere.
COMMODITY_STOPLIST: frozenset[str] = frozenset({
    'cable', 'cables', 'charger', 'charging cable', 'usb cable', 'phone case', 'case',
    'cover', 'screen protector', 'tempered glass', 'adapter', 'plug adapter', 'extension cord',
    'earpads', 'watch band', 'strap', 'replacement', 'refill', 'spare', 'part', 'parts',
    'accessory', 'accessories', 'sleeve', 'casing', 'attachment', 'battery', 'batteries',
    'sticker', 'stickers', 'decal', 'decals', 'screw', 'screws', 'bolt', 'bolts', 'nut', 'nuts',
    'washer', 'gasket', 'o-ring', 'oring', 'sponge', 'towel', 'cloth', 'rag', 'hook', 'hooks',
    'keychain', 'keyring', 'pouch', 'bag', 'socks', 'apron', 'notebook', 'ballpoint',
    'lightbulb', 'bulb', 'fuse', 'filter cartridge', 'filter', 'filters', 'brush head', 'refills',
    'shoe lace', 'shoelace', 'hanger', 'hangers', 'toothpaste', 'cotton swab', 'cotton',
    'incontinence', 'ostomy', 'catheter', 'colostomy', 'elderly', 'arthritis',
    'calibrator', 'collet',
})

COMMODITY_PHRASE_RE = re.compile(
    r'\b(?:'
    r'phone\s+case|screen\s+protector|tempered\s+glass|'
    r'watch\s+band|watch\s+strap|ear\s*pads?|'
    r'replacement\s+(?:part|head|filter|blade|pad|tips?|brush|battery)|'
    r'spare\s+parts?|adhesive\s+hook|wall\s+sticker|cleaning\s+cloth|'
    r'microfiber\s+towel|garbage\s+bag|trash\s+bag|ziplock|hair\s+tie|rubber\s+band|'
    r'calibration\s+ring|ring\s+gauge|plug\s+gauge|'
    r'lathe\s+chuck|milling\s+cutter|'
    r'tapping\s+collet|wimshurst|elderly\s+dressing|'
    r'orthopedic\s+brace|dental\s+impression|surgical\s+forceps|lab\s+centrifuge|'
    r'lint\s+roller|soap\s+dish|dish\s+rack'
    r')\b',
    re.IGNORECASE,
)

# Standalone cords/adapters/chargers banned unless bundled inside a full specialty machine or diagnostic kit.
ACCESSORY_PHRASE_RE = re.compile(
    r'\b(?:'
    r'charging\s+cable|usb\s+cable|data\s+cable|power\s+cord|'
    r'plug\s+adapter|power\s+adapter|universal\s+adapter|travel\s+adapter|extension\s+cord|power\s+strip'
    r')\b',
    re.IGNORECASE,
)

# High-curiosity, unusual gadgets ("things people do not already own at home") rotating across all 9 worlds & 6 markets.
CURATED_RARE_QUERIES: list[dict[str, Any]] = [
    {'key': 'rare_stirling_stove_fan', 'query': 'heat powered wood stove fan thermal', 'groups': (('stove', 'fireplace'), ('fan',)), 'category': 'Дом', 'market': 'RU', 'theme': 'coral'},
    {'key': 'rare_endoscope_borescope', 'query': 'articulated usb borescope inspection camera', 'groups': (('borescope', 'endoscope'), ('camera',)), 'category': 'Техника', 'market': 'IL', 'theme': 'blue'},
    {'key': 'rare_ultrasonic_cleaner_pod', 'query': 'ultrasonic jewelry denture retainer cleaner pod', 'groups': (('ultrasonic',), ('cleaner',)), 'category': 'Уход', 'market': 'US', 'theme': 'lavender'},
    {'key': 'rare_gyro_powerball', 'query': 'auto start gyroscopic wrist ball exerciser', 'groups': (('gyro', 'gyroscopic', 'wrist'), ('ball',)), 'category': 'Спорт', 'market': 'FR', 'theme': 'blue'},
    {'key': 'rare_gravity_spice_mill', 'query': 'gravity induction electric pepper grinder', 'groups': (('gravity',), ('grinder', 'mill')), 'category': 'Кухня', 'market': 'BR', 'theme': 'sand'},
    {'key': 'rare_obd_windshield_hud', 'query': 'car obd2 windshield head up display hud', 'groups': (('hud', 'head up'), ('car', 'obd', 'windshield')), 'category': 'В дороге', 'market': 'MX', 'theme': 'rose'},
    {'key': 'rare_contour_profile_gauge', 'query': 'contour gauge duplicator lock', 'groups': (('contour', 'profile'), ('gauge',)), 'category': 'Инструменты', 'market': 'RU', 'theme': 'coral'},
    {'key': 'rare_plasma_arc_lighter', 'query': 'waterproof dual arc plasma lighter usb outdoor', 'groups': (('plasma', 'arc'), ('lighter',)), 'category': 'На природе', 'market': 'US', 'theme': 'blue'},
    {'key': 'rare_auto_rolling_pet_ball', 'query': 'smart automatic rolling interactive cat dog ball', 'groups': (('automatic', 'smart', 'interactive'), ('ball',)), 'category': 'Питомцы', 'market': 'IL', 'theme': 'lavender'},
    {'key': 'rare_laser_level_inclinometer', 'query': 'digital magnetic inclinometer angle cube gauge', 'groups': (('angle', 'inclinometer'), ('digital', 'gauge')), 'category': 'Инструменты', 'market': 'FR', 'theme': 'sand'},
    {'key': 'rare_vacuum_wine_preserver', 'query': 'electric vacuum wine bottle stopper preserver', 'groups': (('vacuum',), ('wine',)), 'category': 'Кухня', 'market': 'MX', 'theme': 'rose'},
    {'key': 'rare_uv_toothbrush_pod', 'query': 'portable uv toothbrush sanitizer travel case', 'groups': (('uv', 'uvc'), ('toothbrush',)), 'category': 'Уход', 'market': 'BR', 'theme': 'lavender'},
    {'key': 'rare_solar_crank_beacon', 'query': 'hand crank solar emergency weather radio lantern', 'groups': (('crank', 'solar'), ('radio', 'lantern')), 'category': 'На природе', 'market': 'RU', 'theme': 'coral'},
    {'key': 'rare_pixel_desk_clock', 'query': 'smart pixel art desk clock ambient weather display', 'groups': (('pixel',), ('clock', 'display')), 'category': 'Техника', 'market': 'US', 'theme': 'blue'},
    {'key': 'rare_rapid_defrost_tray', 'query': 'defrosting tray thawing plate', 'groups': (('defrost', 'defrosting', 'thaw', 'thawing'), ('tray', 'plate', 'board')), 'category': 'Кухня', 'market': 'IL', 'theme': 'sand'},
    {'key': 'rare_turbine_air_duster', 'query': 'jet dry compressed air blower turbo duster fan', 'groups': (('turbo', 'jet'), ('duster', 'blower')), 'category': 'Техника', 'market': 'FR', 'theme': 'blue'},
    {'key': 'rare_magnetic_vortex_mug', 'query': 'automatic magnetic self stirring insulated coffee mug', 'groups': (('magnetic', 'self stirring'), ('mug', 'cup')), 'category': 'Кухня', 'market': 'US', 'theme': 'rose'},
    {'key': 'rare_folding_camping_shower', 'query': 'rechargeable portable outdoor electric camping shower', 'groups': (('portable', 'electric'), ('shower',)), 'category': 'На природе', 'market': 'BR', 'theme': 'blue'},
    {'key': 'rare_tennis_ball_pressurizer', 'query': 'tennis padel ball pressurizer saver canister', 'groups': (('pressurizer', 'pressure'), ('tennis', 'padel')), 'category': 'Спорт', 'market': 'MX', 'theme': 'sand'},
    {'key': 'rare_digital_spoon_scale', 'query': 'digital gram measuring spoon lcd scale coffee', 'groups': (('spoon',), ('scale',)), 'category': 'Кухня', 'market': 'RU', 'theme': 'coral'},
    {'key': 'rare_mini_thermal_printer', 'query': 'pocket inkless thermal bluetooth note printer', 'groups': (('thermal',), ('printer',)), 'category': 'Техника', 'market': 'BR', 'theme': 'lavender'},
    {'key': 'rare_timed_lock_vault', 'query': 'phone timer lock box', 'groups': (('timer', 'time'), ('lock', 'box')), 'category': 'Дом', 'market': 'IL', 'theme': 'rose'},
    {'key': 'rare_bike_laser_lane_light', 'query': 'bicycle rear taillight laser lane safety signal', 'groups': (('laser',), ('bicycle', 'bike', 'taillight')), 'category': 'Спорт', 'market': 'FR', 'theme': 'blue'},
    {'key': 'rare_pet_grooming_vacuum', 'query': 'low noise pet nail grinder clipper led light', 'groups': (('nail', 'claw'), ('grinder',)), 'category': 'Питомцы', 'market': 'US', 'theme': 'sand'},
    {'key': 'rare_usb_voltage_analyzer', 'query': 'usb c digital power meter tester ammeter screen', 'groups': (('usb', 'type c'), ('tester', 'meter')), 'category': 'Техника', 'market': 'RU', 'theme': 'blue'},
    {'key': 'rare_auto_soap_foamer', 'query': 'touchless automatic infrared foaming soap dispenser', 'groups': (('touchless', 'automatic', 'sensor'), ('dispenser',)), 'category': 'Дом', 'market': 'MX', 'theme': 'coral'},
    {'key': 'rare_portable_tire_compressor', 'query': 'cordless digital air compressor car tire inflator', 'groups': (('inflator', 'compressor'), ('tire',)), 'category': 'В дороге', 'market': 'IL', 'theme': 'blue'},
    {'key': 'rare_infrared_pizza_thermometer', 'query': 'non contact infrared laser surface thermometer gun', 'groups': (('infrared',), ('thermometer',)), 'category': 'Кухня', 'market': 'FR', 'theme': 'sand'},
    {'key': 'rare_survival_filter_straw', 'query': 'personal hollow fiber emergency water filter straw', 'groups': (('water',), ('filter', 'straw')), 'category': 'На природе', 'market': 'MX', 'theme': 'coral'},
    {'key': 'rare_cordless_precision_driver', 'query': 'electric precision micro screwdriver magnetic bit set', 'groups': (('electric',), ('screwdriver',)), 'category': 'Инструменты', 'market': 'US', 'theme': 'lavender'},
    {'key': 'rare_hydroponic_herb_pod', 'query': 'smart indoor desktop hydroponic grow garden led', 'groups': (('hydroponic',), ('garden', 'grow')), 'category': 'Дом', 'market': 'FR', 'theme': 'blue'},
    {'key': 'rare_sonic_brush_spinner', 'query': 'electric makeup brush cleaner spinner dryer', 'groups': (('makeup', 'brush'), ('cleaner', 'spinner')), 'category': 'Уход', 'market': 'RU', 'theme': 'rose'},
    {'key': 'rare_car_gap_caddy', 'query': 'car seat gap console organizer pocket usb', 'groups': (('gap',), ('seat', 'car', 'organizer')), 'category': 'В дороге', 'market': 'BR', 'theme': 'sand'},
    {'key': 'rare_visual_ear_otoscope', 'query': 'wifi visual ear cleaner camera led otoscope', 'groups': (('camera', 'visual', 'otoscope'), ('ear',)), 'category': 'Уход', 'market': 'IL', 'theme': 'lavender'},
    {'key': 'rare_cordless_electric_scissors', 'query': 'rechargeable electric rotary fabric cardboard scissors', 'groups': (('electric', 'cordless'), ('scissors', 'cutter')), 'category': 'Инструменты', 'market': 'BR', 'theme': 'coral'},
    {'key': 'rare_leakproof_dog_flask', 'query': 'portable dog water bottle dispenser outdoor cup', 'groups': (('dog', 'pet'), ('bottle', 'water')), 'category': 'Питомцы', 'market': 'MX', 'theme': 'blue'},
    # Expanded evergreen rare-gadget pool (weighted toward underrepresented worlds: Outdoors, Care, Sports, Pets)
    {'key': 'rare_pocket_fire_bellows', 'query': 'collapsible stainless pocket fire bellows camping blowpipe', 'groups': (('bellows', 'blowpipe', 'blow'), ('fire', 'camping')), 'category': 'На природе', 'market': 'RU', 'theme': 'coral'},
    {'key': 'rare_folding_titanium_stove', 'query': 'folding ultralight titanium wood burning camping stove', 'groups': (('folding', 'ultralight', 'portable'), ('stove', 'wood')), 'category': 'На природе', 'market': 'US', 'theme': 'sand'},
    {'key': 'rare_magnetic_hand_warmer', 'query': 'magnetic split rechargeable electric hand warmer pocket', 'groups': (('hand',), ('warmer',)), 'category': 'На природе', 'market': 'FR', 'theme': 'coral'},
    {'key': 'rare_folding_solar_panel', 'query': 'foldable portable waterproof solar power panel hiking', 'groups': (('solar',), ('panel', 'power')), 'category': 'На природе', 'market': 'IL', 'theme': 'blue'},
    {'key': 'rare_hanging_tent_fan', 'query': 'rechargeable camping tent ceiling fan led lantern hook', 'groups': (('tent', 'camping'), ('fan',)), 'category': 'На природе', 'market': 'BR', 'theme': 'blue'},
    {'key': 'rare_dry_bag_compression', 'query': 'waterproof roll top dry bag kayak hiking pack', 'groups': (('dry', 'waterproof'), ('bag', 'sack')), 'category': 'На природе', 'market': 'MX', 'theme': 'sand'},
    {'key': 'rare_ultralight_camp_pillow', 'query': 'ultralight inflatable ergonomic camping travel air pillow', 'groups': (('inflatable', 'camping'), ('pillow',)), 'category': 'На природе', 'market': 'RU', 'theme': 'lavender'},
    {'key': 'rare_flint_compass_whistle', 'query': 'titanium emergency survival whistle compass flint tool', 'groups': (('survival', 'emergency'), ('whistle', 'flint')), 'category': 'На природе', 'market': 'US', 'theme': 'coral'},
    {'key': 'rare_cordless_water_flosser', 'query': 'portable cordless oral irrigator water flosser telescopic', 'groups': (('water', 'oral'), ('flosser', 'irrigator')), 'category': 'Уход', 'market': 'IL', 'theme': 'lavender'},
    {'key': 'rare_cryo_ice_roller', 'query': 'stainless steel cryo facial ice roller cooling massager', 'groups': (('ice', 'cryo'), ('roller', 'globe')), 'category': 'Уход', 'market': 'FR', 'theme': 'rose'},
    {'key': 'rare_heated_eyelash_curler', 'query': 'rechargeable heated electric eyelash curler temperature display', 'groups': (('heated', 'electric'), ('eyelash', 'lash')), 'category': 'Уход', 'market': 'BR', 'theme': 'rose'},
    {'key': 'rare_scalp_oil_applicator', 'query': 'liquid scalp oil applicator comb rolling ball dispenser', 'groups': (('scalp', 'oil'), ('applicator', 'comb')), 'category': 'Уход', 'market': 'MX', 'theme': 'lavender'},
    {'key': 'rare_electric_nasal_rinse', 'query': 'electric nasal irrigator sinus cleaner gentle mist', 'groups': (('nasal', 'sinus'), ('irrigator', 'cleaner')), 'category': 'Уход', 'market': 'RU', 'theme': 'blue'},
    {'key': 'rare_grip_dynamometer', 'query': 'digital electronic hand grip strength dynamometer lcd', 'groups': (('grip', 'hand'), ('dynamometer', 'strength')), 'category': 'Спорт', 'market': 'US', 'theme': 'blue'},
    {'key': 'rare_agility_reaction_ball', 'query': 'silicone hexagon agility reaction reflex training ball', 'groups': (('reaction', 'reflex', 'agility'), ('ball',)), 'category': 'Спорт', 'market': 'FR', 'theme': 'coral'},
    {'key': 'rare_wooden_balance_board', 'query': 'wooden wobble balance board core stability trainer', 'groups': (('balance', 'wobble'), ('board',)), 'category': 'Спорт', 'market': 'IL', 'theme': 'sand'},
    {'key': 'rare_forearm_wrist_roller', 'query': 'forearm wrist roller blaster weight strength trainer', 'groups': (('forearm', 'wrist'), ('roller', 'blaster')), 'category': 'Спорт', 'market': 'BR', 'theme': 'blue'},
    {'key': 'rare_foldable_pushup_board', 'query': 'foldable color coded multi position push up board', 'groups': (('push', 'pushup'), ('board', 'stand')), 'category': 'Спорт', 'market': 'MX', 'theme': 'coral'},
    {'key': 'rare_electrostatic_pet_roller', 'query': 'reusable electrostatic pet fur hair remover roller self cleaning', 'groups': (('pet', 'fur', 'hair'), ('roller', 'remover')), 'category': 'Питомцы', 'market': 'RU', 'theme': 'lavender'},
    {'key': 'rare_dog_puzzle_feeder', 'query': 'interactive sliding dog treat puzzle slow feeder board', 'groups': (('puzzle', 'interactive'), ('feeder', 'dog')), 'category': 'Питомцы', 'market': 'US', 'theme': 'sand'},
    {'key': 'rare_cat_window_hammock', 'query': 'suction cup cat window perch hammock seat', 'groups': (('cat',), ('hammock', 'perch')), 'category': 'Питомцы', 'market': 'FR', 'theme': 'rose'},
    {'key': 'rare_led_dog_collar', 'query': 'rechargeable waterproof led glowing safety dog collar', 'groups': (('led', 'glowing'), ('collar',)), 'category': 'Питомцы', 'market': 'IL', 'theme': 'blue'},
    {'key': 'rare_digital_torque_adapter', 'query': 'digital electronic torque wrench meter buzzer lcd', 'groups': (('digital', 'electronic'), ('torque',)), 'category': 'Инструменты', 'market': 'BR', 'theme': 'coral'},
    {'key': 'rare_ratchet_finger_wrench', 'query': 'mini thumb finger ratchet socket wrench tight space', 'groups': (('finger', 'thumb', 'mini'), ('ratchet', 'wrench')), 'category': 'Инструменты', 'market': 'MX', 'theme': 'sand'},
    {'key': 'rare_mezzaluna_herb_chopper', 'query': 'double blade stainless steel mezzaluna herb chopper rocking', 'groups': (('mezzaluna', 'rocking', 'herb'), ('chopper', 'knife')), 'category': 'Кухня', 'market': 'RU', 'theme': 'sand'},
    {'key': 'rare_collapsible_sink_colander', 'query': 'expandable collapsible silicone over sink strainer colander', 'groups': (('collapsible', 'expandable'), ('colander', 'strainer')), 'category': 'Кухня', 'market': 'US', 'theme': 'coral'},
    {'key': 'rare_flame_mist_diffuser', 'query': 'ultrasonic realistic flame effect essential oil air diffuser', 'groups': (('flame', 'fire'), ('diffuser', 'humidifier')), 'category': 'Дом', 'market': 'FR', 'theme': 'rose'},
    {'key': 'rare_car_escape_hammer', 'query': 'tungsten car window breaker seatbelt cutter safety hammer', 'groups': (('window', 'seatbelt'), ('breaker', 'hammer')), 'category': 'В дороге', 'market': 'IL', 'theme': 'coral'},
    {'key': 'rare_luggage_cup_holder', 'query': 'travel suitcase handle drink cup holder luggage caddy', 'groups': (('luggage', 'suitcase'), ('cup', 'drink')), 'category': 'В дороге', 'market': 'BR', 'theme': 'sand'},
    {'key': 'rare_pocket_thermal_camera', 'query': 'handheld infrared thermal imaging camera screen pcb', 'groups': (('thermal', 'infrared'), ('imaging', 'camera')), 'category': 'Техника', 'market': 'MX', 'theme': 'blue'},
    # Fresh high-wow collector & lifestyle gadget wave (skewed to Outdoors, Home, Pets, Sports, Care)
    {'key': 'rare_ferrofluid_desk_toy', 'query': 'magnetic ferrofluid sound reactive display bottle toy', 'groups': (('ferrofluid',), ('magnetic', 'bottle', 'display')), 'category': 'Дом', 'market': 'US', 'theme': 'blue'},
    {'key': 'rare_levitating_bonsai_pot', 'query': 'magnetic levitating floating bonsai planter pot', 'groups': (('levitating', 'floating'), ('bonsai', 'planter', 'pot')), 'category': 'Дом', 'market': 'FR', 'theme': 'sand'},
    {'key': 'rare_tensegrity_desk_stand', 'query': 'anti gravity tensegrity floating structure balance sculpture', 'groups': (('tensegrity',), ('gravity', 'floating', 'balance')), 'category': 'Дом', 'market': 'IL', 'theme': 'lavender'},
    {'key': 'rare_kinetic_helix_spinner', 'query': 'kinetic desk metal optical illusion spinning sphere toy', 'groups': (('kinetic',), ('illusion', 'spinning', 'desk')), 'category': 'Дом', 'market': 'MX', 'theme': 'coral'},
    {'key': 'rare_portable_hand_espresso', 'query': 'manual portable hand pressure espresso coffee maker camping', 'groups': (('portable', 'manual'), ('espresso',)), 'category': 'На природе', 'market': 'RU', 'theme': 'coral'},
    {'key': 'rare_solar_inflatable_lantern', 'query': 'inflatable collapsible waterproof solar led camping lantern', 'groups': (('inflatable', 'collapsible'), ('lantern',)), 'category': 'На природе', 'market': 'BR', 'theme': 'sand'},
    {'key': 'rare_camping_water_faucet_pump', 'query': 'folding rechargeable portable camping water pump dispenser', 'groups': (('portable', 'folding'), ('pump', 'dispenser'), ('water',)), 'category': 'На природе', 'market': 'US', 'theme': 'blue'},
    {'key': 'rare_pocket_titanium_stove', 'query': 'folding pocket titanium spirit alcohol camping stove', 'groups': (('alcohol', 'spirit'), ('stove',)), 'category': 'На природе', 'market': 'FR', 'theme': 'sand'},
    {'key': 'rare_auto_pet_paw_washer', 'query': 'electric automatic dog paw cleaner washer cup', 'groups': (('paw',), ('cleaner', 'washer')), 'category': 'Питомцы', 'market': 'BR', 'theme': 'lavender'},
    {'key': 'rare_pet_water_fountain_wireless', 'query': 'cordless wireless stainless steel cat water fountain pump', 'groups': (('wireless', 'cordless'), ('fountain',)), 'category': 'Питомцы', 'market': 'US', 'theme': 'blue'},
    {'key': 'rare_cordless_smart_jump_rope', 'query': 'digital cordless weighted smart counting jump rope', 'groups': (('cordless',), ('jump',), ('rope',)), 'category': 'Спорт', 'market': 'IL', 'theme': 'coral'},
    {'key': 'rare_pocket_fascia_gun', 'query': 'mini aluminum percussion pocket fascia massage gun', 'groups': (('fascia', 'percussion'), ('massage',)), 'category': 'Спорт', 'market': 'MX', 'theme': 'blue'},
    {'key': 'rare_ultrasonic_skin_spatula', 'query': 'ultrasonic ion facial pore skin scrubber spatula', 'groups': (('ultrasonic',), ('scrubber', 'spatula')), 'category': 'Уход', 'market': 'RU', 'theme': 'rose'},
    {'key': 'rare_smart_posture_trainer', 'query': 'smart vibrating posture corrector trainer back sensor', 'groups': (('posture',), ('vibrating', 'sensor', 'smart')), 'category': 'Уход', 'market': 'US', 'theme': 'lavender'},
    {'key': 'rare_electric_wine_aerator', 'query': 'electric instant wine aerator pourer dispenser rechargeable', 'groups': (('aerator',), ('wine',)), 'category': 'Кухня', 'market': 'FR', 'theme': 'rose'},
    {'key': 'rare_rolling_diamond_sharpener', 'query': 'magnetic rolling diamond knife sharpener angle block', 'groups': (('rolling',), ('sharpener',), ('knife',)), 'category': 'Кухня', 'market': 'RU', 'theme': 'sand'},
    {'key': 'rare_ips_nixie_clock', 'query': 'retro ips digital nixie tube glow desk clock', 'groups': (('nixie',), ('clock',)), 'category': 'Техника', 'market': 'IL', 'theme': 'coral'},
    {'key': 'rare_solar_car_inclinometer', 'query': 'solar digital car inclinometer pitch roll slope meter', 'groups': (('inclinometer', 'slope'), ('car', 'solar')), 'category': 'В дороге', 'market': 'MX', 'theme': 'blue'},
    # High-value rare gear & benchtop/workshop machines wave (all 6 markets & 9 worlds)
    {'key': 'rare_desktop_cnc_router', 'query': 'desktop cnc router engraving machine', 'groups': (('cnc',), ('router', 'engraving', 'machine')), 'category': 'Инструменты', 'market': 'US', 'theme': 'blue'},
    {'key': 'rare_mini_metal_lathe', 'query': 'mini metal lathe benchtop variable speed', 'groups': (('lathe',), ('metal', 'benchtop', 'mini')), 'category': 'Инструменты', 'market': 'RU', 'theme': 'coral'},
    {'key': 'rare_diode_laser_engraver', 'query': 'diode laser engraver cutter machine', 'groups': (('laser',), ('engraver', 'cutter')), 'category': 'Инструменты', 'market': 'MX', 'theme': 'sand'},
    {'key': 'rare_handheld_3d_scanner', 'query': 'handheld 3d scanner color laser', 'groups': (('3d',), ('scanner',)), 'category': 'Техника', 'market': 'IL', 'theme': 'blue'},
    {'key': 'rare_lifepo4_power_station', 'query': 'portable power station lifepo4 solar generator', 'groups': (('power',), ('station',), ('lifepo4', 'solar', 'portable')), 'category': 'На природе', 'market': 'US', 'theme': 'coral'},
    {'key': 'rare_window_cleaning_robot', 'query': 'robot window cleaner automatic water spray', 'groups': (('window',), ('robot', 'cleaner')), 'category': 'Дом', 'market': 'FR', 'theme': 'lavender'},
    {'key': 'rare_portable_espresso_machine', 'query': 'portable electric espresso coffee machine bar', 'groups': (('espresso',), ('machine', 'maker')), 'category': 'Кухня', 'market': 'BR', 'theme': 'rose'},
    {'key': 'rare_inverter_spot_welder', 'query': 'portable inverter welding machine handheld', 'groups': (('welding', 'welder'), ('machine', 'handheld', 'inverter')), 'category': 'Инструменты', 'market': 'RU', 'theme': 'coral'},
    {'key': 'rare_digital_oscilloscope_multimeter', 'query': 'handheld digital oscilloscope multimeter waveform', 'groups': (('oscilloscope',), ('digital', 'handheld')), 'category': 'Техника', 'market': 'IL', 'theme': 'blue'},
    {'key': 'rare_smart_laser_projector', 'query': 'mini portable projector autofocus 4k android', 'groups': (('projector',), ('portable', 'autofocus', 'smart')), 'category': 'Дом', 'market': 'FR', 'theme': 'lavender'},
    {'key': 'rare_ultrasonic_parts_washer', 'query': 'stainless steel ultrasonic cleaner heater machine', 'groups': (('ultrasonic',), ('heater', 'stainless', 'digital')), 'category': 'Инструменты', 'market': 'BR', 'theme': 'sand'},
    {'key': 'rare_vacuum_chamber_sealer', 'query': 'chamber vacuum sealer machine food commercial', 'groups': (('vacuum',), ('sealer',), ('chamber', 'machine')), 'category': 'Кухня', 'market': 'MX', 'theme': 'sand'},
    {'key': 'rare_smart_cat_litter_robot', 'query': 'automatic self cleaning smart cat litter box', 'groups': (('litter',), ('automatic', 'self', 'smart')), 'category': 'Питомцы', 'market': 'US', 'theme': 'lavender'},
    {'key': 'rare_smart_pet_feeder_camera', 'query': 'automatic smart pet feeder wifi camera', 'groups': (('feeder',), ('camera', 'wifi', 'smart')), 'category': 'Питомцы', 'market': 'BR', 'theme': 'blue'},
    {'key': 'rare_electric_hydrofoil_scooter', 'query': 'underwater sea scooter diving propulsion electric', 'groups': (('underwater', 'diving'), ('scooter',)), 'category': 'Спорт', 'market': 'FR', 'theme': 'blue'},
    {'key': 'rare_portable_car_fridge', 'query': 'portable car refrigerator compressor 12v freezer', 'groups': (('car', 'portable'), ('refrigerator', 'fridge', 'freezer')), 'category': 'В дороге', 'market': 'MX', 'theme': 'coral'},
    {'key': 'rare_led_light_therapy_mask', 'query': 'red light therapy led facial mask wireless', 'groups': (('light', 'led'), ('therapy', 'mask')), 'category': 'Уход', 'market': 'IL', 'theme': 'rose'},
    {'key': 'rare_home_cold_brew_roaster', 'query': 'electric coffee bean roaster home machine', 'groups': (('coffee',), ('roaster',)), 'category': 'Кухня', 'market': 'RU', 'theme': 'sand'},
    # Specialized diagnostics, precision benchtop instrumentation, and unusual single-purpose equipment
    {'key': 'rare_ultrasonic_thickness_gauge', 'query': 'digital ultrasonic wall thickness meter metal', 'groups': (('ultrasonic',), ('thickness',), ('meter',)), 'category': 'Техника', 'market': 'US', 'theme': 'blue'},
    {'key': 'rare_optical_brix_refractometer', 'query': 'digital optical brix refractometer sugar coffee fruit', 'groups': (('brix', 'refractometer'), ('digital', 'optical')), 'category': 'Кухня', 'market': 'BR', 'theme': 'sand'},
    {'key': 'rare_hot_air_rework_station', 'query': 'digital hot air rework soldering station bga smd', 'groups': (('rework', 'hot air'), ('station', 'soldering')), 'category': 'Инструменты', 'market': 'IL', 'theme': 'coral'},
    {'key': 'rare_stirling_engine_model', 'query': 'stirling engine metal mechanical physics generator model', 'groups': (('stirling',), ('engine', 'motor')), 'category': 'Дом', 'market': 'FR', 'theme': 'lavender'},
    {'key': 'rare_digital_anemometer_wind', 'query': 'digital anemometer wind speed air flow temperature meter', 'groups': (('anemometer',), ('wind', 'airflow', 'air')), 'category': 'На природе', 'market': 'RU', 'theme': 'blue'},
    {'key': 'rare_wood_moisture_meter', 'query': 'pinless digital wood wall moisture meter detector', 'groups': (('moisture',), ('wood', 'wall', 'pinless')), 'category': 'Инструменты', 'market': 'MX', 'theme': 'sand'},
    {'key': 'rare_battery_spot_welder_18650', 'query': 'portable digital 18650 lithium battery spot welder machine', 'groups': (('spot',), ('welder',), ('battery', '18650', 'lithium')), 'category': 'Инструменты', 'market': 'US', 'theme': 'coral'},
    {'key': 'rare_watch_timegrapher_tester', 'query': 'mechanical watch timegrapher timing tester machine', 'groups': (('timegrapher',), ('watch', 'timing')), 'category': 'Техника', 'market': 'FR', 'theme': 'blue'},
    {'key': 'rare_digital_sound_decibel_meter', 'query': 'digital sound level decibel spl noise meter lcd', 'groups': (('decibel', 'sound level', 'spl'), ('meter',)), 'category': 'Дом', 'market': 'IL', 'theme': 'rose'},
    {'key': 'rare_soil_npk_ph_tester', 'query': 'digital soil npk ph ec moisture fertility tester probe', 'groups': (('soil',), ('ph', 'npk', 'ec', 'fertility')), 'category': 'На природе', 'market': 'BR', 'theme': 'sand'},
    {'key': 'rare_fiber_visual_fault_locator', 'query': 'fiber optic power meter visual fault locator tester', 'groups': (('fiber',), ('fault', 'power', 'optic')), 'category': 'Техника', 'market': 'RU', 'theme': 'blue'},
    {'key': 'rare_piezo_turntable_stabilizer', 'query': 'vinyl record weight clamp turntable disc stabilizer', 'groups': (('turntable', 'vinyl', 'record'), ('stabilizer', 'clamp', 'weight')), 'category': 'Дом', 'market': 'US', 'theme': 'lavender'},
    {'key': 'rare_manual_lever_espresso_press', 'query': 'manual lever espresso coffee press maker brew', 'groups': (('lever',), ('espresso',)), 'category': 'Кухня', 'market': 'FR', 'theme': 'coral'},
    {'key': 'rare_vacuum_coffee_canister', 'query': 'electric vacuum sealed coffee bean storage canister', 'groups': (('vacuum',), ('coffee',), ('canister', 'jar')), 'category': 'Кухня', 'market': 'IL', 'theme': 'sand'},
    {'key': 'rare_underwater_fishing_camera', 'query': 'underwater fishing camera ice monitor infrared ips', 'groups': (('underwater',), ('fishing',), ('camera',)), 'category': 'На природе', 'market': 'MX', 'theme': 'blue'},
    {'key': 'rare_bone_conduction_swim_mp3', 'query': 'ipx8 waterproof bone conduction swimming headphones mp3', 'groups': (('bone', 'conduction'), ('swimming', 'ipx8', 'waterproof')), 'category': 'Спорт', 'market': 'BR', 'theme': 'blue'},
    {'key': 'rare_automotive_battery_analyzer', 'query': 'digital 12v 24v car battery conductance load analyzer', 'groups': (('battery',), ('analyzer', 'tester'), ('12v', 'car', 'automotive')), 'category': 'В дороге', 'market': 'RU', 'theme': 'coral'},
    {'key': 'rare_aquarium_auto_top_off', 'query': 'optical aquarium automatic water top off ato controller', 'groups': (('aquarium',), ('top off', 'ato', 'water')), 'category': 'Питомцы', 'market': 'MX', 'theme': 'lavender'},
]


def _tokens(text: str) -> set[str]:
    return set(re.findall(r'[a-z0-9а-яё]+', (text or '').casefold()))


# Curated product types that already have a product of the same kind on the site, or one so close that a visitor
# would see a repeat (owner, 2026-11-14: "даже похожее что-то с таким товаром не нужно никогда"). Audited by hand
# against the English names and seller titles of all 96 products; newer repeats are caught by type_already_listed().
RETIRED_TYPES = frozenset({
    'rare_ultrasonic_cleaner_pod',      # find-051 Ultrasonic Cleaner
    'rare_gravity_spice_mill',          # find-065 Electric Gravity Salt & Pepper Grinder
    'rare_obd_windshield_hud',          # find-042 Car GPS HUD Speedometer Display
    'rare_uv_toothbrush_pod',           # find-057 UV Toothbrush Holder & Sanitizer
    'rare_tennis_ball_pressurizer',     # find-018 Tennis & Padel Ball Pressurizer
    'rare_mini_thermal_printer',        # find-059 Bluetooth Thermal Label Printer
    'rare_auto_soap_foamer',            # auto-1005010357329711 Touchless Foam Soap Dispenser
    'rare_portable_tire_compressor',    # find-060 / import-0074 tire inflators
    'rare_cordless_electric_scissors',  # find-035 Cordless Electric Rotary Scissors
    'rare_turbine_air_duster',          # import-0119 Cordless Electric Air Duster Blower
    'rare_hydroponic_herb_pod',         # find-048 hydroponic garden
    'rare_infrared_pizza_thermometer',  # find-002 kitchen thermometer: a second one is a repeat
    'rare_digital_spoon_scale',         # find-062 kitchen scale: a second one is a repeat
    'rare_pixel_desk_clock',            # find-039 LED matrix pixel panel
    'rare_bike_laser_lane_light',       # find-028 LED Bicycle Tail Light
    'rare_usb_voltage_analyzer',        # USB dongle: close to the cable/charger junk the site never shows
    'rare_endoscope_borescope',         # USB camera wire/probe: cousin of find-040 microscope & cable-like
    'rare_pet_grooming_vacuum',         # rotary claw grinder: cousin of find-011 nail drill
    'rare_car_gap_caddy',               # car seat organizer with USB: cousin of existing car mounts/organizers
    'rare_magnetic_vortex_mug',         # drink mixer: cousin of find-056 milk frother
    'rare_laser_level_inclinometer',    # digital angle meter: cousin of find-052 laser distance meter
    # Low-value trinkets retired under owner's high-value / rare-item curation standard:
    'rare_dry_bag_compression',
    'rare_ultralight_camp_pillow',
    'rare_flint_compass_whistle',
    'rare_pocket_fire_bellows',
    'rare_cryo_ice_roller',
    'rare_scalp_oil_applicator',
    'rare_agility_reaction_ball',
    'rare_foldable_pushup_board',
    'rare_electrostatic_pet_roller',
    'rare_cat_window_hammock',
    'rare_led_dog_collar',
    'rare_ratchet_finger_wrench',
    'rare_mezzaluna_herb_chopper',
    'rare_collapsible_sink_colander',
    'rare_luggage_cup_holder',
    'rare_car_escape_hammer',
    'rare_leakproof_dog_flask',
    'rare_contour_profile_gauge',
    'rare_rapid_defrost_tray',
    'rare_survival_filter_straw',
    'rare_plasma_arc_lighter',
    # Retired ordinary personal care / pet trinkets & light household helpers:
    'rare_cordless_water_flosser',
    'rare_heated_eyelash_curler',
    'rare_electric_nasal_rinse',
    'rare_flame_mist_diffuser',
    'rare_auto_pet_paw_washer',
    'rare_cordless_precision_driver',
    'rare_dog_puzzle_feeder',
})
# Fallback seed types that must never run: cable junk and narrow orthopedic/machining tools.
EXCLUDED_SEED_TYPES = frozenset({
    'cable_fish_tape', 'button_hook', 'bearing_puller', 'screw_extractor', 'reed_trimmer',
    'sewing_seam_guide', 'bead_spinner', 'irrigation_punch', 'magnetic_pickup',
})
_STEM_SUFFIXES = ('ings', 'ing', 'ers', 'er', 'ies', 'es', 's', 'ed')


def _stem(word: str) -> str:
    for suffix in _STEM_SUFFIXES:
        if len(word) > len(suffix) + 2 and word.endswith(suffix):
            return word[: -len(suffix)] + ('y' if suffix == 'ies' else '')
    return word


def _stem_words(text: str) -> set[str]:
    return {_stem(w) for w in re.findall(r'[a-z0-9]+', (text or '').casefold())}


def type_already_listed(task: dict[str, Any], catalog_texts: list[str], used_task_keys: set[str]) -> bool:
    """True when this product type is already on the site: retired by hand, used before (sourceTask), or every word
    group of the task found (with plural/-ing forms folded) in an existing product's English name or seller title.
    Unlike matches_rare_query this ignores the commodity ban list, which made real repeats look new."""
    key = str(task.get('key') or '')
    if key in RETIRED_TYPES or key in EXCLUDED_SEED_TYPES or key in used_task_keys:
        return True
    groups = task.get('groups') or ()
    if not groups:
        return False
    stem_groups = [[[_stem(w) for w in str(term).casefold().split()] for term in group] for group in groups]
    for text in catalog_texts:
        words = _stem_words(text)
        if all(any(all(w in words for w in term) for term in group) for group in stem_groups):
            return True
    return False


def jaccard_similarity(text_a: str, text_b: str) -> float:
    """Normalized token overlap between two product titles or descriptions."""
    a = _tokens(text_a)
    b = _tokens(text_b)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def is_ordinary_or_banned_listing(title: str) -> tuple[bool, str | None]:
    """Reject everyday commodity basics, parts, cables, covers, and generic refill items."""
    clean = (title or '').strip()
    if len(clean) < 10:
        return True, 'title_too_short'
    if COMMODITY_PHRASE_RE.search(clean):
        return True, 'commodity_phrase'
    words = set(re.findall(r'[a-z0-9]+', clean.casefold()))
    # Single utility words like "replacement", "refill", "spare", "cable" disqualify non-complete items.
    strict_single_ban = {
        'replacement', 'refill', 'refills', 'spare', 'part', 'parts', 'accessory',
        'accessories', 'sticker', 'stickers', 'decal', 'decals', 'casing', 'sleeve',
        'earpads', 'shoelace', 'gasket', 'oring', 'o-ring', 'keychain', 'keyring',
        'socks', 'toothpaste', 'hanger', 'hangers', 'sponge', 'sponges', 'towel',
        'towels', 'rag', 'rags', 'ballpoint', 'notebook', 'apron', 'lightbulb',
        'incontinence', 'ostomy', 'catheter', 'arthritis', 'wimshurst', 'collet',
    }
    hit = words & strict_single_ban
    if hit:
        return True, f'banned_token:{sorted(hit)[0]}'
    # Reject B2B calibration metrology gauges unless clearly a consumer contour/carpentry tool.
    if 'calibration' in words or ('gauge' in words and not ({'contour', 'profile', 'angle', 'tire', 'depth'} & words)):
        return True, 'industrial_metrology_gauge'
    # Catch commodity cable/case/adapter listings unless paired with specialty diagnostic/machine hardware.
    diagnostic_whitelist = {
        'borescope', 'endoscope', 'tester', 'analyzer', 'otoscope', 'scanner',
        'thermal', 'laser', 'ultrasonic', 'gyroscopic', 'stirling', 'sanitizer',
        'uv', 'uvc', 'inclinometer', 'microscope', 'oscilloscope', 'soldering',
        'telemetry', 'hud', 'cnc', 'lathe', 'engraver', 'router', 'welder',
        'welding', 'plasma', 'espresso', 'robot', 'projector', 'roaster',
        'sealer', 'freezer', 'refrigerator', 'scooter', 'station', 'lifepo4',
        'feeder', 'litter', 'therapy', 'milling',
    }
    if {'cable', 'charger', 'adapter', 'case', 'cover'} & words and not (words & diagnostic_whitelist):
        return True, 'everyday_commodity_accessory'
    if ACCESSORY_PHRASE_RE.search(clean) and not (words & diagnostic_whitelist):
        return True, 'everyday_commodity_accessory'
    return False, None


def compatible_markets_for_title(title: str, candidate_markets: tuple[str, ...] | list[str] = ALL_MARKETS) -> list[str]:
    """Filter out countries whose mains voltage/plug standard conflicts with an explicit single-voltage title."""
    text = (title or '').casefold()
    markets = [m for m in candidate_markets if m in ALL_MARKETS]

    has_110 = bool(re.search(r'\b110\s*v\b|\b120\s*v\b|\bus\s+plug\b', text))
    has_220 = bool(re.search(r'\b220\s*v\b|\b230\s*v\b|\b240\s*v\b|\beu\s+plug\b', text))
    is_dual_voltage = any(tok in text for tok in (
        'bivolt', '100-240v', '100~240v', '110-240v', '110v-240v', '110-220v', '110v/220v',
    )) or (has_110 and has_220)

    if is_dual_voltage or (not has_110 and not has_220):
        return markets
    if has_110 and not has_220:
        # 110V-only mains device -> unsafe for 220V regions (RU, IL, FR) and mixed-grid BR.
        return [m for m in markets if m in ('US', 'MX')]
    if has_220 and not has_110:
        # 220V-only mains device -> unsuitable for 110-127V regions (US, MX) and 127V states in BR.
        return [m for m in markets if m in ('RU', 'IL', 'FR')]
    return markets


MIN_PRICE_USD = 30.0
MAX_PRICE_USD = 2500.0
HIGH_TICKET_PRICE_USD = 100.0
MIN_SELLER_RATING = 92.0
MIN_VOLUME = 5
MIN_VOLUME_HIGH_TICKET = 2
MAX_VOLUME = 5000
SWEET_SPOT_MIN_VOLUME = 15
SWEET_SPOT_MAX_VOLUME = 800


def parse_price(raw_val: Any) -> float | None:
    if raw_val is None or isinstance(raw_val, bool):
        return None
    if isinstance(raw_val, (int, float)):
        return float(raw_val) if raw_val > 0 else None
    match = re.search(r'(\d+(?:[.,]\d+)?)', str(raw_val))
    if not match:
        return None
    try:
        val = float(match.group(1).replace(',', '.'))
    except ValueError:
        return None
    return val if val > 0 else None


def parse_commission(raw_val: Any) -> float | None:
    if raw_val is None or isinstance(raw_val, bool):
        return None
    if isinstance(raw_val, (int, float)):
        return float(raw_val)
    match = re.search(r'(\d+(?:[.,]\d+)?)', str(raw_val))
    if not match:
        return None
    try:
        return float(match.group(1).replace(',', '.'))
    except ValueError:
        return None


def parse_evaluate_rate(raw_val: Any) -> float | None:
    if raw_val is None:
        return None
    if isinstance(raw_val, (int, float)):
        return float(raw_val)
    match = re.search(r'(\d+(?:[.,]\d+)?)', str(raw_val))
    if not match:
        return None
    return float(match.group(1).replace(',', '.'))


def parse_volume(raw_val: Any) -> int | None:
    if raw_val is None or isinstance(raw_val, bool):
        return None
    if isinstance(raw_val, (int, float)):
        return int(raw_val)
    digits = re.sub(r'[^\d]', '', str(raw_val))
    return int(digits) if digits else None


def seller_quality_check(
    raw: dict[str, Any],
    *,
    require_observed_metrics: bool = False,
    min_price: float = MIN_PRICE_USD,
    max_price: float = MAX_PRICE_USD,
) -> tuple[bool, str, float]:
    """Evaluate seller reliability, USD-normalized price window, media richness, and high-value niche fit."""
    rate = parse_evaluate_rate(
        raw.get('evaluate_rate')
        or (raw.get('seller_metrics', {}) or {}).get('evaluate_rate', {}).get('raw_value')
    )
    volume = parse_volume(
        raw.get('lastest_volume')
        or raw.get('orders_count')
        or (raw.get('seller_metrics', {}) or {}).get('lastest_volume', {}).get('raw_value')
    )
    price_usd = None
    for p_key, c_key in (
        ('target_sale_price', 'target_sale_price_currency'),
        ('sale_price', 'sale_price_currency'),
        ('app_sale_price', 'app_sale_price_currency'),
        ('price', 'price_currency'),
        ('target_original_price', 'target_original_price_currency'),
        ('original_price', 'original_price_currency'),
    ):
        if raw.get(p_key) is not None:
            parsed_val = parse_price(raw.get(p_key))
            if parsed_val is not None:
                cur_val = raw.get(c_key) or raw.get('currency') or 'USD'
                price_usd = price_to_usd(parsed_val, cur_val)
                if price_usd is not None:
                    break
    commission = None
    for c_key in ('commission_rate', 'hot_product_commission_rate'):
        if raw.get(c_key) is not None:
            commission = parse_commission(raw.get(c_key))
            if commission is not None:
                break

    is_high_ticket = price_usd is not None and price_usd >= HIGH_TICKET_PRICE_USD
    eff_min_vol = MIN_VOLUME_HIGH_TICKET if is_high_ticket else MIN_VOLUME
    eff_missing_rate_vol = 5 if is_high_ticket else 15

    if rate is not None and rate < MIN_SELLER_RATING:
        return False, f'low_seller_rating:{rate}', -100.0
    if require_observed_metrics and rate is None and (volume is None or volume < eff_missing_rate_vol):
        return False, 'missing_seller_rating', -100.0
    if volume is not None and volume > MAX_VOLUME:
        return False, f'mass_commodity_volume:{volume}', -50.0
    if require_observed_metrics and (volume is None or volume < eff_min_vol):
        return False, f'low_volume_unproven:{volume}', -50.0
    if price_usd is not None and price_usd < min_price:
        return False, f'price_below_floor:{price_usd:.2f}', -50.0
    if price_usd is not None and price_usd > max_price:
        return False, f'price_above_ceiling:{price_usd:.2f}', -50.0

    bonus = 0.0
    if rate is not None:
        bonus += min(10.0, max(0.0, (rate - 90.0) * 1.0))
    else:
        bonus -= 5.0
    if volume is not None:
        if (is_high_ticket and eff_min_vol <= volume <= SWEET_SPOT_MAX_VOLUME) or (
            SWEET_SPOT_MIN_VOLUME <= volume <= SWEET_SPOT_MAX_VOLUME
        ):
            bonus += 8.0
        elif SWEET_SPOT_MAX_VOLUME < volume <= 2500:
            bonus += 4.0
        elif eff_min_vol <= volume < SWEET_SPOT_MIN_VOLUME:
            bonus += 2.0 if is_high_ticket else 1.5
        elif volume == 0:
            bonus -= 6.0
    if price_usd is not None:
        if 60.0 <= price_usd <= 800.0:
            bonus += 5.0
        elif 800.0 < price_usd <= 2500.0:
            bonus += 4.0
        elif 30.0 <= price_usd < 60.0:
            bonus += 1.5
    video_url = str(raw.get('product_video_url') or '').strip()
    if video_url.startswith('https://'):
        bonus += 8.0
    images = raw.get('image_urls')
    if isinstance(images, list):
        if len(images) >= 4:
            bonus += 5.0
        elif len(images) == 3:
            bonus += 2.0
        elif len(images) <= 1:
            bonus -= 4.0
    if commission is not None:
        if commission >= 7.0:
            bonus += 4.0
        elif commission >= 5.0:
            bonus += 2.0
    return True, 'ok', bonus


def matches_rare_query(task: dict[str, Any], title: str) -> bool:
    banned, _ = is_ordinary_or_banned_listing(title)
    if banned:
        return False
    words = set(re.findall(r'[a-z0-9]+', (title or '').casefold()))
    return all(
        any(all(w in words for w in group_term.split()) for group_term in group)
        for group in task['groups']
    )


PEAK_PUBLISH_SLOTS: tuple[dict[str, Any], ...] = (
    {
        'id': 'americas_prime',
        'cron': '0 1 * * *',
        'utc_hour': 1,
        'slot_target': 1,
        'preferred_markets': ('US', 'MX'),
        'window_note': 'US (17:00-21:00) & Mexico (19:00 CST) evening prime',
    },
    {
        'id': 'eurasia_prime',
        'cron': '0 17 * * *',
        'utc_hour': 17,
        'slot_target': 2,
        'preferred_markets': ('RU', 'IL', 'FR'),
        'window_note': 'Russia (20:00 MSK), Israel (19:00 IST) & France (18:00 CET) evening prime',
    },
    {
        'id': 'brazil_latam_prime',
        'cron': '0 21 * * *',
        'utc_hour': 21,
        'slot_target': 3,
        'preferred_markets': ('BR', 'US', 'MX'),
        'window_note': 'Brazil (18:00-19:00 BRT) prime & US/MX late afternoon',
    },
    {
        'id': 'americas_catchup',
        'cron': '30 22 * * *',
        'utc_hour': 22,
        'slot_target': 3,
        'preferred_markets': ('BR', 'MX', 'US', 'RU', 'IL', 'FR'),
        'window_note': 'Catch-up slot (19:30 BRT / 17:30 EST / 16:30 CST) only when done < 3',
    },
)


def resolve_peak_slot(
    now_utc: datetime | None = None,
    *,
    cron_expr: str | None = None,
    done_today: int = 0,
    daily_max: int = 3,
) -> dict[str, Any]:
    """Map the current cron/UTC window to one target-country wave adding at most 1 product."""
    instant = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    clean_cron = (cron_expr or '').strip()
    matched = next((slot for slot in PEAK_PUBLISH_SLOTS if clean_cron and slot['cron'] == clean_cron), None)
    if matched is None:
        hour = instant.hour
        if hour < 14:
            matched = PEAK_PUBLISH_SLOTS[0]
        elif hour < 20:
            matched = PEAK_PUBLISH_SLOTS[1]
        elif hour < 22:
            matched = PEAK_PUBLISH_SLOTS[2]
        else:
            matched = PEAK_PUBLISH_SLOTS[3]

    done = max(0, int(done_today))
    cap = max(0, int(daily_max))
    remaining_cap = max(0, cap - done)
    should_publish = done < matched['slot_target'] and remaining_cap > 0
    return {
        **matched,
        'utc_day': instant.date().isoformat(),
        'done_today': done,
        'add_count': 1 if should_publish else 0,
        'skip': not should_publish,
    }


def select_rotating_queries(
    now_ordinal: int,
    target_markets: tuple[str, ...] = ALL_MARKETS,
    pool: list[dict[str, Any]] | None = None,
    preferred_markets: tuple[str, ...] | list[str] | None = None,
    category_counts: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Order curated queries so peak-window target markets and underrepresented categories come first."""
    # Types already on the site never enter the rotation (see RETIRED_TYPES).
    items = [q for q in (pool if pool is not None else CURATED_RARE_QUERIES) if q.get('key') not in RETIRED_TYPES]
    if not items:
        return []
    offset = now_ordinal % len(items)
    rotated = items[offset:] + items[:offset]
    buckets: dict[str, list[dict[str, Any]]] = {}
    for entry in rotated:
        mkt = entry.get('market', 'US')
        if mkt in target_markets:
            buckets.setdefault(mkt, []).append(entry)
    if category_counts is not None:
        for lst in buckets.values():
            lst.sort(key=lambda e: category_counts.get(str(e.get('category') or ''), 0))

    ordered: list[dict[str, Any]] = []
    pref = [m for m in (preferred_markets or ()) if m in target_markets]
    pref_set = set(pref)
    rotated_all = list(target_markets[now_ordinal % len(target_markets):] + target_markets[:now_ordinal % len(target_markets)])
    rest = [m for m in rotated_all if m not in pref_set]

    for wave in (pref, rest):
        if not wave:
            continue
        while any(buckets.get(m) for m in wave):
            for m in wave:
                lst = buckets.get(m)
                if lst:
                    ordered.append(lst.pop(0))
    if category_counts is not None:
        thin = [q for q in ordered if category_counts.get(str(q.get('category') or ''), 0) < 8]
        regular = [q for q in ordered if category_counts.get(str(q.get('category') or ''), 0) >= 8]
        return thin + regular
    return ordered


def fetch_hot_background_ids(call: Callable[[str, dict[str, str]], dict], query: str, market: str) -> tuple[set[str], list[str]]:
    """Pre-search check against AliExpress hot-products list to spot saturated commodity clones."""
    try:
        rows = _rows(
            call(
                HOT,
                {
                    'keywords': query.strip(),
                    'ship_to_country': market,
                    'target_currency': market_currency(market),
                    'target_language': 'EN',
                    'page_size': '20',
                    'tracking_id': 'default',
                },
            ),
            HOT,
        )
    except Exception:
        return set(), []
    hot_ids: set[str] = set()
    hot_titles: list[str] = []
    for r in rows[:20]:
        if isinstance(r, dict) and r.get('product_id'):
            hot_ids.add(str(r['product_id']))
            if r.get('product_title'):
                hot_titles.append(str(r['product_title']))
    return hot_ids, hot_titles


def default_web_presearch(query_title: str, *, timeout: float = 4.0) -> dict[str, Any]:
    """Optional lightweight web pre-search for market saturation check (non-blocking offline fallback)."""
    # Query DuckDuckGo Instant Answer JSON (public, zero-key) to verify if title matches common retail commodities.
    q = ' '.join(re.findall(r'[A-Za-z0-9]+', query_title)[:6])
    if not q:
        return {'checked': False, 'status': 'empty_query', 'saturated': False}
    url = 'https://api.duckduckgo.com/?q=' + urllib.parse.quote_plus(q) + '&format=json&no_redirect=1&no_html=1'
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'fluxixo-presearch/1.0'})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = resp.read(200_000).decode('utf-8', 'replace')
        import json
        data = json.loads(payload)
        heading = str(data.get('Heading') or '')
        abstract = str(data.get('AbstractText') or '')
        # Note: a generic Wikipedia entry directly matching an everyday staple indicates mundane commodity rather than novel gadget.
        generic_signals = ('basic tool', 'everyday object', 'common household', 'stationery')
        saturated = any(sig in abstract.casefold() for sig in generic_signals)
        return {'checked': True, 'status': 'ok', 'heading': heading[:80], 'saturated': saturated}
    except Exception as exc:
        return {'checked': False, 'status': f'unavailable:{type(exc).__name__}', 'saturated': False}


def presearch_exclusivity_check(
    candidate: dict[str, Any],
    existing_items: list[dict[str, Any]],
    *,
    hot_ids: set[str] | None = None,
    hot_titles: list[str] | None = None,
    presearch_fn: Callable[[str], dict[str, Any]] | None = None,
    require_observed_metrics: bool = False,
    known_shop_ids: set[str] | None = None,
    min_price: float = MIN_PRICE_USD,
    max_price: float = MAX_PRICE_USD,
) -> tuple[bool, str, dict[str, Any]]:
    """Run pre-publication uniqueness and non-commodity screening before downloading media."""
    title = str(candidate.get('title') or candidate.get('product_title') or '').strip()
    pid = str(candidate.get('product_id') or '')

    banned, ban_reason = is_ordinary_or_banned_listing(title)
    if banned:
        return False, f'rejected:{ban_reason}', {'stage': 'stoplist', 'reason': ban_reason}

    q_ok, q_reason, q_bonus = seller_quality_check(
        candidate,
        require_observed_metrics=require_observed_metrics,
        min_price=min_price,
        max_price=max_price,
    )
    if not q_ok:
        return False, f'rejected:{q_reason}', {'stage': 'seller_quality', 'reason': q_reason}

    shop_id = str(candidate.get('shop_id') or '').strip()
    if shop_id and known_shop_ids and shop_id in known_shop_ids:
        return False, f'rejected:duplicate_shop_id:{shop_id}', {'stage': 'shop_dedup', 'shop_id': shop_id}

    # Check semantic overlap against existing published catalog so we avoid clones of similar gadgets.
    for existing in existing_items:
        if not isinstance(existing, dict):
            continue
        for field in ('sourceTitle', 'name_en', 'name'):
            other = str(existing.get(field) or '').strip()
            if not other:
                continue
            sim = jaccard_similarity(title, other)
            if sim >= 0.50:
                return False, f'rejected:catalog_concept_duplicate:{existing.get("id", "")}', {
                    'stage': 'catalog_overlap',
                    'similarity': round(sim, 3),
                    'matched_id': existing.get('id', ''),
                }

    # Check AliExpress Hot Product flood: exact ID inside top commodity spam OR >=3 clones.
    hot_penalty = 0.0
    if hot_ids and pid in hot_ids:
        hot_penalty -= 8.0
    clone_hits = sum(1 for ht in (hot_titles or ()) if jaccard_similarity(title, ht) >= 0.60)
    if clone_hits >= 3:
        return False, 'rejected:hotproduct_commodity_saturation', {
            'stage': 'hot_saturation',
            'clone_hits': clone_hits,
        }

    presearch_info: dict[str, Any] = {'checked': False, 'status': 'not_run', 'saturated': False}
    if presearch_fn is not None:
        try:
            res = presearch_fn(title)
            if isinstance(res, dict):
                presearch_info = res
                if res.get('saturated'):
                    return False, 'rejected:web_presearch_ordinary', {'stage': 'web_presearch', **res}
        except Exception as exc:
            presearch_info = {'checked': False, 'status': f'error:{type(exc).__name__}', 'saturated': False}

    thin_cat_bonus = 0.0
    cand_cat = str(candidate.get('category') or '').strip()
    if cand_cat and existing_items:
        cat_count = sum(
            1 for existing in existing_items
            if isinstance(existing, dict) and str(existing.get('category') or '').strip() == cand_cat
        )
        if cat_count < 8:
            thin_cat_bonus = (8 - cat_count) * 1.5

    score = 10.0 + q_bonus + thin_cat_bonus + hot_penalty - (clone_hits * 1.5)
    return True, 'passed', {'score': round(score, 2), 'presearch': presearch_info}


def verify_markets_for_candidate(
    call: Callable[[str, dict[str, str]], dict],
    candidate: dict[str, Any],
    markets_to_check: tuple[str, ...] | list[str],
    utc_iso: str,
    *,
    min_markets: int = 0,
    required_markets: tuple[str, ...] | list[str] = (),
) -> dict[str, Any]:
    """Query AliExpress productdetail.get per market and enforce regional voltage/plug compatibility."""
    pid = str(candidate['product_id'])
    title = str(candidate.get('title') or '')
    primary_market = candidate.get('source', {}).get('queried_market') or candidate.get('market')
    voltage_ok = set(compatible_markets_for_title(title, tuple(markets_to_check)))
    req_must = set(required_markets or ()) & voltage_ok

    confirmed: list[str] = []
    market_states = dict(candidate.get('markets') or {})
    if primary_market and market_states.get(primary_market, {}).get('sellable') == 'confirmed':
        if primary_market in voltage_ok:
            confirmed.append(primary_market)

    pending_markets = [
        market for market in markets_to_check
        if market in ALL_MARKETS and not (market == primary_market and market in market_states)
    ]
    for idx, market in enumerate(pending_markets):
        if min_markets:
            possible_remaining = sum(
                1 for m in pending_markets[idx:]
                if m in voltage_ok and m not in confirmed
            )
            if len(confirmed) + possible_remaining < min_markets:
                break
        # One more try when the API errors: a country that did not answer is not a country that does not sell it
        # (2026-11-15: a cat ball sold in France was first recorded without France).
        for attempt in range(2):
            try:
                rows = _rows(
                    call(
                        DETAIL,
                        {
                            'product_ids': pid,
                            'country': market,
                            'target_currency': market_currency(market),
                            'target_language': 'EN',
                            'tracking_id': 'default',
                        },
                    ),
                    DETAIL,
                )
            except Exception:
                if attempt == 0:
                    time.sleep(1.0)
                    continue
                break
            try:
                matched = [r for r in rows[:20] if isinstance(r, dict) and str(r.get('product_id')) == pid]
                if matched:
                    norm = normalize_product(matched[0], market, DETAIL, utc_iso)
                    market_states[market] = norm['markets'][market]
                    if market in voltage_ok and market not in confirmed:
                        confirmed.append(market)
            except Exception:
                pass
            break
        if market in req_must and market not in confirmed:
            break

    # Preserve canonical order from ALL_MARKETS.
    ordered_confirmed = [m for m in ALL_MARKETS if m in confirmed]
    candidate['markets'] = market_states
    candidate['availableMarkets'] = ordered_confirmed
    return candidate


def _complete_json_with_wait(ai_seo_mod, sys_prompt: str, user_prompt: str) -> dict[str, Any] | None:
    """Invoke complete_json gracefully, respecting Gemini's short inter-call rate limit."""
    for attempt in range(2):
        try:
            raw_obj, _ = ai_seo_mod.complete_json(sys_prompt, user_prompt)
            return raw_obj if isinstance(raw_obj, dict) else None
        except Exception as exc:
            code = getattr(exc, 'code', '')
            retry_at = getattr(exc, 'retry_at', None)
            if attempt == 0 and code == 'gemini_rate_wait' and retry_at is not None:
                delay = max(0.5, min(6.5, float(retry_at) - time.time() + 0.15))
                time.sleep(delay)
                continue
            return None
    return None


def _ai_credentials_configured(ai_seo_mod) -> bool:
    """True when an explicit provider credential is set (or complete_json is monkeypatched)."""
    if os.environ.get('FLUXIXO_OFFLINE') == '1':
        return False
    try:
        if not ai_seo_mod.has_ai_provider():
            return False
    except Exception:
        return False
    try:
        keys = ai_seo_mod.load_ai_keys(local=False)
    except Exception:
        keys = {}
    if str(keys.get('FLUXIXO_AI_TRANSPORT', '')).lower() in ('disabled', 'none', 'off'):
        return False
    if str(keys.get('FLUXIXO_TEXT_PROVIDER', '')).lower() == 'gemini':
        if keys.get('FLUXIXO_TEXT_GEMINI_API_KEY'):
            return True
    if any(keys.get(k) for k in ('AUTOPILOT_SYNC_TOKEN', 'CLOUDFLARE_API_TOKEN', 'GITHUB_TOKEN', 'GROQ_API_KEY', 'OPENROUTER_API_KEY')):
        return True
    # Allow unit tests that patch ai_seo.complete_json without setting dummy API tokens.
    return getattr(type(ai_seo_mod.complete_json), '__name__', '') != 'function'


def generate_ai_discovery_queries(
    existing_items: list[dict[str, Any]],
    *,
    target_markets: tuple[str, ...] = ALL_MARKETS,
    limit: int = 6,
) -> list[dict[str, Any]]:
    """Optionally brainstorm fresh rare-gadget searches via Gemini / Worker AI."""
    if limit <= 0 or not target_markets:
        return []
    try:
        from fluxixo_site.tools import ai_seo
    except Exception:
        return []
    if not _ai_credentials_configured(ai_seo):
        return []

    categories_order = ('Техника', 'Дом', 'Кухня', 'В дороге', 'Инструменты', 'Уход', 'Спорт', 'На природе', 'Питомцы')
    cat_counts: dict[str, int] = {c: 0 for c in categories_order}
    seen_sample: set[str] = set()
    recent_names: list[str] = []
    catalog_texts: list[str] = []
    used_task_keys: set[str] = set()
    for p in existing_items:
        if not isinstance(p, dict):
            continue
        c = str(p.get('category') or '').strip()
        if c in cat_counts:
            cat_counts[c] += 1
        tk = str(p.get('sourceTask') or '').strip()
        if tk:
            used_task_keys.add(tk)
        for field in ('name_en', 'sourceTitle', 'name'):
            val = str(p.get(field) or '').strip()
            if val:
                catalog_texts.append(val)
        label = str(p.get('name_en') or p.get('sourceTitle') or p.get('name') or '').strip()
        if label and label.casefold() not in seen_sample:
            seen_sample.add(label.casefold())
            recent_names.append(label[:65])

    # Keep prompt bounded regardless of catalog size (works at 100 or 5,000+ products) and steer toward sparse worlds.
    underrepresented = sorted(categories_order, key=lambda c: (cat_counts[c], c))[:4]
    bounded_recent = recent_names[:35]
    keyword_freq: dict[str, int] = {}
    stop_kw = {'with', 'for', 'and', 'the', 'mini', 'smart', 'portable', 'electric', 'digital', 'wireless', 'usb', 'led', 'auto', 'tool', 'kit', 'set'}
    for name in recent_names:
        for tok in re.findall(r'[a-z]{4,}', name.casefold()):
            if tok not in stop_kw:
                keyword_freq[tok] = keyword_freq.get(tok, 0) + 1
    top_existing_kw = [k for k, _ in sorted(keyword_freq.items(), key=lambda kv: (-kv[1], kv[0]))[:30]]

    market_profiles = [
        f"{m} ({MARKET_CONFIG[m]['currency']}, {MARKET_CONFIG[m]['voltage']}): {MARKET_CONFIG[m]['market_taste']}"
        for m in target_markets if m in MARKET_CONFIG
    ]
    sys_prompt = (
        'You curate rare, high-desire, non-everyday consumer gadgets AND serious benchtop/workshop machines ($30-$2,500 USD) '
        'on AliExpress that people do NOT already own at home and genuinely want to buy (desktop CNC routers, mini metal/wood lathes, '
        'diode laser engravers, 3D scanners, thermal imaging cameras, LiFePO4 solar power stations, robotic window cleaners, '
        'portable electric/automatic espresso machines, 12V compressor car fridges, underwater sea scooters, handheld inverter welders, '
        'chamber vacuum sealers, autofocus smart projectors, LED skincare/wellness devices, and smart pet robotics). '
        'Paid shipping and premium pricing are completely fine; NEVER suggest cheap trinkets (<$30), everyday household clutter, '
        'cables, phone cases, stickers, replacement spare parts, calibration ring/plug gauges, or medical/rehab/mobility aids. '
        'Each query must specify TWO distinct required English title anchor words ("required_words") that a matching consumer listing contains. '
        'Reply strictly with JSON: '
        '{"queries":[{"query":"english 4-6 word query","required_words":["word1","word2"],"category":"Техника|Дом|Кухня|В дороге|Инструменты|Уход|Спорт|На природе|Питомцы"}]}'
    )
    user_prompt = (
        f'Catalog has {len(recent_names)} items. Prioritize these underrepresented categories: {underrepresented}. '
        f'Target market currency/voltage/demand profiles: {market_profiles}. '
        f'Recent items to avoid repeating: {bounded_recent}. '
        f'Overused topics to skip: {top_existing_kw}. '
        f'Propose {limit} completely distinct high-desire rare gadget or workshop machine ideas tailored to those markets.'
    )
    raw_obj = _complete_json_with_wait(ai_seo, sys_prompt, user_prompt)
    if not isinstance(raw_obj, dict) or not isinstance(raw_obj.get('queries'), list):
        return []

    categories = set(categories_order)
    themes = ('blue', 'coral', 'sand', 'lavender', 'rose')
    out: list[dict[str, Any]] = []
    seen_req: set[tuple[str, ...]] = set()
    for q in raw_obj['queries'][: max(limit * 2, limit)]:
        if len(out) >= limit:
            break
        if not isinstance(q, dict):
            continue
        text = str(q.get('query') or '').strip()
        raw_req = q.get('required_words')
        req_words: list[str] = []
        if isinstance(raw_req, list):
            for rw in raw_req:
                cw = re.sub(r'[^a-z0-9]', '', str(rw or '').casefold())
                if len(cw) >= 3 and cw not in req_words:
                    req_words.append(cw)
                if len(req_words) >= 2:
                    break
        if not req_words and q.get('keyword_required'):
            cw = re.sub(r'[^a-z0-9]', '', str(q.get('keyword_required') or '').casefold())
            if len(cw) >= 3:
                req_words.append(cw)
        cat = str(q.get('category') or 'Техника').strip()
        req_sig = tuple(sorted(req_words))
        if not text or not req_words or req_sig in seen_req or cat not in categories:
            continue
        banned, _ = is_ordinary_or_banned_listing(text)
        if banned:
            continue
        cand_task = {
            'key': 'ai_rare_' + '_'.join(req_words),
            'query': text[:100],
            'groups': tuple((w,) for w in req_words),
            'category': cat,
            'market': target_markets[len(out) % len(target_markets)],
            'theme': themes[len(out) % len(themes)],
        }
        # Programmatic dedup against 100% of existing catalog (never relies solely on LLM memory).
        if type_already_listed(cand_task, catalog_texts, used_task_keys):
            continue
        if any(jaccard_similarity(text, prev) >= 0.45 for prev in recent_names):
            continue
        seen_req.add(req_sig)
        out.append(cand_task)
    return out


def judge_candidates_uniqueness(
    candidates: list[dict[str, Any]],
    existing_items: list[dict[str, Any]],
    *,
    min_score: float = 7.5,
) -> list[dict[str, Any]]:
    """Pre-screen discovered API candidates via LLM curator for wow-factor, novelty, and photogenicity before media work."""
    if not candidates:
        return []
    try:
        from fluxixo_site.tools import ai_seo
    except Exception:
        return list(candidates)
    if not _ai_credentials_configured(ai_seo):
        return list(candidates)

    pool = candidates[:12]
    existing_labels: list[str] = []
    seen_l: set[str] = set()
    for p in existing_items:
        if not isinstance(p, dict):
            continue
        lbl = str(p.get('name_en') or p.get('sourceTitle') or p.get('name') or '').strip()
        if lbl and lbl.casefold() not in seen_l:
            seen_l.add(lbl.casefold())
            existing_labels.append(lbl[:60])

    cand_rows = []
    for item in pool:
        metrics = item.get('seller_metrics') or {}
        vol = item.get('lastest_volume')
        if vol is None:
            vol = (metrics.get('lastest_volume') or {}).get('raw_value')
        raw_p = parse_price(item.get('target_sale_price') or item.get('sale_price'))
        cur_p = item.get('target_sale_price_currency') or item.get('sale_price_currency') or 'USD'
        norm_usd = price_to_usd(raw_p, cur_p)
        cand_rows.append({
            'product_id': str(item.get('product_id') or ''),
            'title': str(item.get('title') or '')[:140],
            'price_usd': round(norm_usd, 2) if norm_usd is not None else None,
            'orders': vol,
            'has_video': bool(item.get('product_video_url')),
        })

    sys_prompt = (
        'You are the chief curator for a 3D showroom of genuinely rare, high-desire finds & serious personal equipment ($30-$2,500 USD). '
        'Score each candidate from 1 to 10 for wow-factor / craftsmanship / photogenic silhouette and '
        '"something most households do NOT already own and immediately want to buy". '
        'High-value hobby/workshop machines (mini metal lathes, desktop CNC routers, diode laser engravers, handheld welders, '
        '3D scanners, thermal imagers, LiFePO4 stations, smart appliances, espresso machines) are WELCOMED even at higher prices and paid shipping. '
        'Reject (set not_commodity=false or low wow_score): cheap low-value trinkets or clutter (<$30 feel), everyday staples, '
        'cables/adapters/cases/spare parts, calibration ring/plug gauges, medical/orthopedic/rehab aids, or near-duplicates of existing catalog items. '
        'Reply strictly with JSON: '
        '{"verdicts":[{"product_id":"id","wow_score":8.5,"not_commodity":true,"photogenic":true,"reason":"short reason"}]}'
    )
    user_prompt = (
        f'Existing catalog sample (avoid similar items): {existing_labels[:30]}\n'
        f'Candidates to judge: {json.dumps(cand_rows, ensure_ascii=False)}'
    )
    raw_obj = _complete_json_with_wait(ai_seo, sys_prompt, user_prompt)
    if not isinstance(raw_obj, dict) or not isinstance(raw_obj.get('verdicts'), list):
        return list(candidates)

    verdicts_by_id: dict[str, dict[str, Any]] = {}
    for row in raw_obj['verdicts']:
        if isinstance(row, dict) and row.get('product_id'):
            verdicts_by_id[str(row['product_id'])] = row
    if not verdicts_by_id:
        return list(candidates)

    approved: list[dict[str, Any]] = []
    for item in pool:
        pid = str(item.get('product_id') or '')
        verdict = verdicts_by_id.get(pid)
        if not verdict:
            continue
        try:
            score = float(verdict.get('wow_score', 0))
        except (TypeError, ValueError):
            score = 0.0
        not_comm = verdict.get('not_commodity') is True
        photogenic = verdict.get('photogenic', True) is True
        if not_comm and photogenic and score >= min_score:
            item['_curator_wow_score'] = round(score, 2)
            item['_curator_judge_bonus'] = round((score - 6.0) * 4.0, 2)
            item['_curator_judge_reason'] = str(verdict.get('reason') or '')[:120]
            approved.append(item)
    return approved


def _lazy_check_texts():
    try:
        from fluxixo_site.tools import check_texts
        return check_texts
    except ImportError:
        tools_dir = str((__import__('pathlib').Path(__file__).resolve().parents[1] / 'fluxixo_site/tools'))
        import sys
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        import check_texts  # noqa: E402
        return check_texts


def _lazy_ai_seo():
    try:
        from fluxixo_site.tools import ai_seo
        return ai_seo
    except ImportError:
        tools_dir = str((__import__('pathlib').Path(__file__).resolve().parents[1] / 'fluxixo_site/tools'))
        import sys
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        import ai_seo  # noqa: E402
        return ai_seo


def pre_deploy_catalog_gate(
    prepared_items: list[dict[str, Any]],
    existing_catalog: list[dict[str, Any]],
    *,
    require_markets: bool = True,
    translations: dict[str, dict[str, Any]] | None = None,
    require_editorial: bool = False,
) -> tuple[bool, list[str]]:
    """Final strict pre-publication audit before any newly prepared item can be committed/deployed."""
    errors: list[str] = []
    check_texts = _lazy_check_texts()
    seen_ids = {str(p.get('id') or '') for p in existing_catalog if isinstance(p, dict)}
    seen_source_ids = {str(p.get('sourceProductId') or '') for p in existing_catalog if isinstance(p, dict) and p.get('sourceProductId')}

    for item in prepared_items:
        pid = str(item.get('id') or '')
        spid = str(item.get('sourceProductId') or '')
        src_title = str(item.get('sourceTitle') or item.get('name') or '')
        name = str(item.get('name') or '')
        desc = str(item.get('description') or '')
        details = str(item.get('details') or '')
        if not pid or pid in seen_ids:
            errors.append(f'{pid}:duplicate_catalog_id')
        if spid and spid in seen_source_ids:
            errors.append(f'{pid}:duplicate_source_product_id')
        seen_ids.add(pid)
        if spid:
            seen_source_ids.add(spid)

        if len(name) > 62:
            errors.append(f'{pid}:title_too_long:{len(name)}')
        if any(check_texts.has_placeholder_copy(text) for text in (name, desc, details)):
            errors.append(f'{pid}:placeholder_copy_forbidden')

        banned, reason = is_ordinary_or_banned_listing(src_title)
        if banned:
            errors.append(f'{pid}:ordinary_or_banned:{reason}')

        avail = item.get('availableMarkets')
        if require_markets:
            if not isinstance(avail, list) or not avail or any(m not in ALL_MARKETS for m in avail):
                errors.append(f'{pid}:missing_verified_availableMarkets')
            else:
                compat = set(compatible_markets_for_title(src_title, tuple(avail)))
                if not compat or set(avail) - compat:
                    errors.append(f'{pid}:voltage_incompatible_market')

        if item.get('imageQualityVerified') is False:
            errors.append(f'{pid}:image_quality_not_verified')

        if desc and item.get('headline'):
            if translations is not None and pid in translations:
                lint_errs = check_texts.lint_product_bundle(pid, item, translations[pid], reject_placeholders=True)
            else:
                lint_errs = check_texts.lint_ru_product(item, reject_placeholders=True)
            for err in lint_errs:
                errors.append(f'{pid}:text_lint:{err}')

        if require_editorial or '_product_editorial' in item:
            ed_entry = item.get('_product_editorial')
            if not isinstance(ed_entry, dict):
                errors.append(f'{pid}:missing_product_editorial')
            else:
                ed_errs = _lazy_ai_seo().validate_product_editorial(ed_entry, grounding_text=src_title)
                for err in ed_errs:
                    errors.append(f'{pid}:editorial:{err}')

    return not errors, errors
