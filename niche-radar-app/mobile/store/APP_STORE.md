# Niche Radar в App Store: що зробити

Код iOS-версії готовий (`mobile/ios`). Збірка для App Store можлива лише на macOS: локально в Xcode
або через GitHub Actions (`niche-radar-ios`). Нижче кроки, які може зробити лише власник акаунта.

## 1. Сервер
Той самий, що й для Android: публічна https-адреса в змінній репозиторію `NR_API_URL`,
сторінки `/privacy` і `/terms` на ній.

## 2. Акаунт і застосунок
1. Apple Developer Program: 99 USD на рік. Для продажу потрібна підписана угода Paid Apps
   (App Store Connect → Business: банківські та податкові дані).
2. developer.apple.com → Identifiers: App ID з Bundle ID `team.mela.nicheradar`.
   Щоб змінити його, поправте `appId` у `mobile/capacitor.config.json`, `PRODUCT_BUNDLE_IDENTIFIER`
   у `mobile/ios/App/App.xcodeproj/project.pbxproj` і `APPLE_BUNDLE_ID` на сервері.
3. App Store Connect → Apps → New App: iOS, назва `Niche Radar`, основна мова, цей Bundle ID, SKU `nicheradar`.

## 3. Покупка
1. У застосунку → Monetization → In-App Purchases → Create: тип **Consumable**, Product ID `full_report`,
   ціна, назва й опис (uk/en), скриншот екрана оплати для рецензента.
   Перша покупка подається на перевірку разом із першою версією застосунку.
2. Перевірка покупок на сервері: Users and Access → Integrations → In-App Purchase → Generate key.
   На сервері (у секретах хостингу, не в репозиторії): `APPLE_ISSUER_ID`, `APPLE_KEY_ID`,
   `APPLE_PRIVATE_KEY` (вміст файла `.p8`).
3. Тестові покупки: Users and Access → Sandbox → тестовий Apple ID.

## 4. Збірка й завантаження
**Через GitHub Actions.** Users and Access → Integrations → App Store Connect API → ключ із роллю Admin.
Секрети репозиторію: `APPSTORE_PRIVATE_KEY` (вміст `.p8`), `APPSTORE_KEY_ID`, `APPSTORE_ISSUER_ID`,
`APPLE_TEAM_ID`. Далі Actions → `niche-radar-ios` → Run workflow: збірка підписується й потрапляє в TestFlight.
Без секретів workflow лише перевіряє, що застосунок компілюється. Хвилини macOS у GitHub дорожчі за Linux.

**На Mac.** `cd mobile && npm ci && NR_API_URL=https://ваш-сервер npm run ios && npx cap open ios`,
у Xcode обрати Team, Product → Archive → Distribute App.

## 5. Картка в магазині
- Іконка вже в проєкті. Скриншоти iPhone 6.9" (1320×2868) обов'язкові: зніміть у симуляторі з реального звіту.
  Застосунок лише для iPhone, тож скриншоти iPad не потрібні.
- Категорія: Business. Вік: анкета, без обмеженого контенту. Support URL і Privacy Policy URL: `<NR_API_URL>/privacy`.
- **Subtitle (30):** Аналіз конкурентів / Competitor analysis
- **Promotional text:** Знайдіть конкурентів у своїй ніші та отримайте план, як їх обійти. /
  Find competitors in your niche and get a plan to outperform them.
- **Description:** той самий текст, що в `GOOGLE_PLAY.md` (повний опис uk/en).
- **Keywords (100):** конкуренти,аналіз,ніша,бізнес,маркетинг,стратегія,ринок /
  competitors,analysis,niche,business,marketing,strategy,market,research

## 6. App Privacy
Data used to track you: немає. Data not linked to you: User Content → Other User Content (опис бізнесу,
App Functionality), Purchases → Purchase History (App Functionality). Акаунтів немає.
Опис бізнесу передається постачальнику ШІ (Anthropic) для підготовки звіту: це вказано в `/privacy`.

## 7. Нотатки для рецензента (App Review Information)
> No sign-in is required. Enter any business (for example niche "coffee shop", location "Trento, Italy")
> to get a free preview in 1–3 minutes. The full report is unlocked with the consumable in-app purchase
> `full_report`. Reports are AI-generated from public web pages; each report has a "Report a problem"
> button and can be deleted in the app.

## Ризики й неперевірене
- Apple інколи відхиляє застосунки-оболонки над сайтом (п. 4.2 Minimum Functionality). Аргументи на нашу
  користь: нативна покупка, список «Мої звіти», робота без браузера. Гарантії схвалення немає.
- Підписану збірку, завантаження в TestFlight і реальну покупку через StoreKit можна перевірити лише
  з вашим акаунтом Apple (кроки 2–4).
- Тексти `/privacy` і `/terms` є чернетками: покажіть їх юристу.
