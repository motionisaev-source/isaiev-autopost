# Niche Radar: платний аналіз конкурентів для будь-якої ніші

Користувач описує свій бізнес, агент шукає реальних конкурентів у вебі, розбирає їхні переваги та слабкі місця і дає рекомендації з першим кроком.

## Як це працює

1. Форма: ніша, де продає, сайт, опис, ціль, мова звіту.
2. Безкоштовний огляд: неглибокий запуск агента (4 пошуки), показуємо 3 конкурентів і 1 рекомендацію.
3. Оплата через Stripe Checkout (разовий платіж, ціна в `PRICE_CENTS`).
4. Повний звіт: глибокий запуск (14 пошуків, до 8 конкурентів, до 10 рекомендацій, прогалини ринку, джерела).

Звіт доступний за посиланням `/r/<id>`; id випадковий, тож посилання і є ключем доступу. Облікових записів немає.

## Агент

`app/agent.py`, два виклики Claude API:

- **Дослідження**: модель `claude-opus-5-5` з серверними інструментами `web_search` і `web_fetch`. Правила в промпті: лише реальні компанії зі знайденими URL, жодних вигаданих цін чи цифр.
- **Оформлення**: нотатки перетворюються на JSON за схемою (`output_config.format`), мовою, яку обрав користувач.

Увімкнено серверний fallback: якщо модель відмовить через перевірку безпеки, запит автоматично піде на запасну модель. Модель можна змінити змінною `RADAR_MODEL`.

## Запуск локально

```bash
pip install -r requirements.txt
cp .env.example .env   # заповнити ключі
set -a; . ./.env; set +a
uvicorn app.main:app --port 8000
```

Без ключів, для перевірки інтерфейсу: `MOCK_AI=1 DEV_PAY=1 uvicorn app.main:app` (зразкові дані, оплата без Stripe). На проді ці дві змінні мають бути вимкнені.

## Що потрібно для запуску на проді

| Що | Де взяти |
| --- | --- |
| `ANTHROPIC_API_KEY` | console.anthropic.com |
| `STRIPE_SECRET_KEY` | Stripe Dashboard, Developers, API keys |
| `STRIPE_WEBHOOK_SECRET` | Stripe, Webhooks: endpoint `https://<домен>/api/stripe/webhook`, події `checkout.session.completed` і `checkout.session.async_payment_succeeded` |
| `BASE_URL` | публічна адреса сайту |
| Хостинг | будь-який із Docker і постійним диском для `/data` (Render, Fly.io, Railway, VPS) |

```bash
docker build -t niche-radar . && docker run -p 8000:8000 -v radar:/data --env-file .env niche-radar
```

За проксі хостингу постав `TRUST_PROXY=1`, інакше ліміт безкоштовних оглядів рахуватиметься на всіх разом.

## Тести

```bash
pip install pytest httpx && python -m pytest tests
```

## Чого ще немає

- Підписки з регулярним повторним сканом (зараз разовий звіт).
- Листа з посиланням на звіт після оплати.
- Сторінок «Умови» та «Конфіденційність»: потрібні перед прийомом платежів.
- Обліку витрат на API за звіт.

## Мобільні застосунки

`mobile/` містить оболонку Capacitor над тим самим інтерфейсом. Покупка всередині застосунку (продукт `full_report`) йде через
Google Play Billing на Android і StoreKit на iOS; сервер перевіряє її в Google (`POST /api/play/verify`)
або в Apple (`POST /api/apple/verify`).

```
cd mobile && npm ci
NR_API_URL=https://ваш-сервер npm run android   # збирає www і синхронізує android/
```

Збірка `.aab`/`.apk`: GitHub Actions, workflow `niche-radar-android`. Потрібні Node 24 і Java 21.
Покрокова інструкція для Play Console, тексти картки й відповіді на анкети: `mobile/store/GOOGLE_PLAY.md`.

iOS: `NR_API_URL=https://ваш-сервер npm run ios`, збірка лише на macOS (workflow `niche-radar-ios` або Xcode).
Інструкція для App Store Connect: `mobile/store/APP_STORE.md`.
