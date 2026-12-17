# Что искать и когда слать уведомление.
# Цены везде в евро (динары переводятся по курсу RSD_PER_EUR).

RSD_PER_EUR = 117.0

# Расходы при перепродаже
SHIPPING_EUR = 5.0        # доставка / упаковка
SELL_FEE_PCT = 0.0        # комиссия площадки
RISK_BUFFER_PCT = 0.07    # 7% на торг и скрытые недочёты

# Батарея (только iPhone): ниже порога — вычитаем стоимость замены из прибыли
BATTERY_MIN_PCT = 80
BATTERY_REPLACE_EUR = 35.0

# Медиана считается по ЗАПРАШИВАЕМЫМ ценам на KP. Реально продают дешевле,
# поэтому цену продажи берём как медиану * MARKET_HAIRCUT.
MARKET_HAIRCUT = 0.92

# Для медианы нужно столько объявлений той же модели (копятся между запусками)
MIN_SAMPLE = 6
HISTORY_PER_MODEL = 80    # сколько последних цен хранить по каждой модели

# Пауза между запросами к KP, секунд (не нагружаем сайт)
REQUEST_PAUSE = 1.5

# Слова в заголовке, после которых объявление — не сам товар
# Объявление об аксессуаре, а не о самом товаре: заголовок начинается со слова
# из списка («Maska za iPhone 13») или содержит «<слово> za» («staklo za iPad»)
_ACC_WORDS = (r"maska|maske|futrol\w*|staklo|stakla|folij\w*|kabl\w*|punjac\w*|adapter\w*|torb\w*|"
              r"kutij\w*|postolj\w*|stalak|nosac\w*|drzac\w*|skin\w*|navlak\w*|olovk\w*|pencil|"
              r"tastatur\w*|keyboard|remen\w*|narukvic\w*|kais\w*|delovi|deo|displej|ekran|"
              r"baterij\w*|kucist\w*|kamera|zadnje\s+staklo|otkup|kupujem|trazim")
ACCESSORY = rf"^\W*(?:{_ACC_WORDS})\b|\b(?:{_ACC_WORDS})\s+(?:za|for)\b"

# Группы KP: (categoryId, groupId)
IPHONE = (23, 489)
IPAD = (1221, 893)
MAC = (1221, 1250)
HEADPHONES = (1, 616)
WATCH = (2755, 2011)
DYSON_HAIR = (20, 2182)
DYSON_VACUUM = (15, 195)
PS = (1036, 1037)
PS_ACC = (1036, 1038)
XBOX = (1036, 1040)
XBOX_ACC = (1036, 1041)
NINTENDO = (1036, 1043)
NINTENDO_ACC = (1036, 1044)
OTHER_CONSOLES = (1036, 2768)

# Семейства товаров.
#   kind        — функция из variants.py, определяющая точную модель
#   queries     — (поисковый запрос, группа KP, сколько страниц по 30 объявлений)
#   min_profit  — минимальная чистая прибыль, €
#   min_discount— насколько дешевле медианы, %
#   min_ratio   — дешевле этой доли медианы не верим (запчасти, подделки, мошенники)
#   exclude     — доп. слова-исключения для этого семейства
FAMILIES = [
    {
        "name": "iPhone", "kind": "iphone", "battery": True,
        "queries": [(f"iphone {n}", IPHONE, 3) for n in range(13, 19)] + [("iphone air", IPHONE, 1)],
        "min_profit": 30, "min_discount": 15, "min_ratio": 0.5,
    },
    {
        "name": "iPad", "kind": "ipad",
        "queries": [("ipad", IPAD, 4)],
        "min_profit": 30, "min_discount": 18, "min_ratio": 0.5,
    },
    {
        "name": "MacBook", "kind": "macbook",
        "queries": [("macbook", MAC, 4)],
        # RAM и SSD не различаем, поэтому разброс цен больше — порог скидки выше
        "min_profit": 50, "min_discount": 20, "min_ratio": 0.5,
    },
    {
        "name": "AirPods", "kind": "airpods",
        "queries": [("airpods", HEADPHONES, 3)],
        # Очень много подделок по 20–40 €: дешевле 60% медианы не верим
        "min_profit": 20, "min_discount": 20, "min_ratio": 0.6,
        "exclude": r"\b(?:levi|leva|desni|desna|jedna|samo\s+kutij\w*|case)\b",
    },
    {
        "name": "Apple Watch", "kind": "apple_watch",
        "queries": [("apple watch", WATCH, 3)],
        "min_profit": 25, "min_discount": 18, "min_ratio": 0.5,
    },
    {
        "name": "Dyson", "kind": "dyson",
        "queries": [("dyson", DYSON_HAIR, 2), ("dyson", DYSON_VACUUM, 2)],
        # Много китайских копий Airwrap/Supersonic
        "min_profit": 30, "min_discount": 20, "min_ratio": 0.55,
        "exclude": r"\b(?:nastav\w*|dodat\w*|filter\w*|cetk\w*|glav\w*\s+za|motor|stil\b)\b",
    },
    {
        "name": "PlayStation", "kind": "playstation",
        "queries": [("ps5", PS, 3), ("ps4", PS, 2)],
        "min_profit": 30, "min_discount": 15, "min_ratio": 0.5,
        "exclude": r"\b(?:ventilator\w*|hladnjak\w*|vr\b|portal|kamera|cipovan\w*|jailbreak\w*|"
                   r"cip\b|modovan\w*)\b",
    },
    {
        "name": "Xbox", "kind": "xbox",
        "exclude": r"\b(?:cipovan\w*|rgh|jtag|360)\b",
        "queries": [("xbox", XBOX, 2)],
        "min_profit": 30, "min_discount": 15, "min_ratio": 0.5,
    },
    {
        "name": "Nintendo Switch", "kind": "nintendo",
        "exclude": r"\b(?:cipovan\w*|modovan\w*|hekovan\w*|picofly|rcm)\b",
        "queries": [("nintendo switch", NINTENDO, 3)],
        "min_profit": 25, "min_discount": 15, "min_ratio": 0.5,
    },
    {
        "name": "Steam Deck", "kind": "steam_deck",
        "queries": [("steam deck", OTHER_CONSOLES, 1)],
        "min_profit": 30, "min_discount": 15, "min_ratio": 0.5,
    },
    {
        "name": "Джойстики", "kind": "controller",
        "queries": [("dualsense", PS_ACC, 2), ("dzojstik", PS_ACC, 1),
                    ("xbox kontroler", XBOX_ACC, 1), ("joy con", NINTENDO_ACC, 1)],
        # Цены 30–60 €: абсолютная прибыль меньше, скидка нужна больше
        "min_profit": 12, "min_discount": 25, "min_ratio": 0.5,
        "accessory_ok": True,  # для джойстиков общий список аксессуаров не применяем
        "exclude": r"\b(?:maska|futrol\w*|silikon\w*|grip\w*|punjac\w*|stanic\w*|kabl\w*|"
                   r"analog\w*\s+za|deo\b|delov\w*|igric\w*)\b",
    },
]
