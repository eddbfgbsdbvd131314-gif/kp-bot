# Что искать и когда слать уведомление.
# Цены везде в евро (динары переводятся по курсу RSD_PER_EUR).

RSD_PER_EUR = 117.0

# Расходы при перепродаже
SHIPPING_EUR = 5.0        # доставка / упаковка
SELL_FEE_PCT = 0.0        # комиссия площадки
RISK_BUFFER_PCT = 0.07    # 7% на торг и скрытые недочёты

# Батарея: если здоровье ниже порога — вычитаем стоимость замены из прибыли
BATTERY_MIN_PCT = 80
BATTERY_REPLACE_EUR = 35.0

# Медиана считается по ЗАПРАШИВАЕМЫМ ценам на KP. Реально продают дешевле,
# поэтому цену продажи берём как медиану * MARKET_HAIRCUT.
MARKET_HAIRCUT = 0.92

# Пороги для уведомления
MIN_DISCOUNT_PCT = 15.0   # цена хотя бы на 15% ниже медианы
MIN_PROFIT_EUR = 30.0     # чистая прибыль после расходов
MIN_SAMPLE = 8            # минимум «чистых» объявлений для расчёта медианы

# Поиски. include / exclude — регулярные выражения по заголовку
# (заголовок приводится к латинице в нижнем регистре).
# min_eur / max_eur отсекают чехлы, стекла и откровенный бред.
SEARCHES = [
    {
        "name": "iPhone 13 128GB",
        "query": "iphone 13 128gb",
        "include": r"iphone\s*13\b.*128",
        "exclude": r"\b(?:pro|max|mini|maska|futrola|staklo|kabl|punjac)\b",
        "min_eur": 150, "max_eur": 600,
    },
    {
        "name": "iPhone 14 128GB",
        "query": "iphone 14 128gb",
        "include": r"iphone\s*14\b.*128",
        "exclude": r"\b(?:pro|max|plus|maska|futrola|staklo|kabl|punjac)\b",
        "min_eur": 200, "max_eur": 750,
    },
    {
        "name": "iPhone 13 Pro 128GB",
        "query": "iphone 13 pro 128gb",
        "pages": 4,  # много Pro Max в выдаче — берём больше страниц
        "include": r"iphone\s*13\s*pro\b.*128",
        "exclude": r"\b(?:max|maska|futrola|staklo|kabl|punjac)\b",
        "min_eur": 200, "max_eur": 800,
    },
]
