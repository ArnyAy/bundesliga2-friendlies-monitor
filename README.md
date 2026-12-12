# 2. Bundesliga Friendlies Monitor

Ежедневный автоматический мониторинг всех товарищеских матчей клубов **2. Бундеслиги** (сезон 2026/27) с учётом немецкой футбольной терминологии (`Testspiel`, `Freundschaftsspiel`, `Winterfahrplan`, `Sommerfahrplan`, `abgesagt`, `verlegt`, `unter Ausschluss der Öffentlichkeit`), дедупликацией и публикацией полной таблицы.

## Возможности
- **Запуск по расписанию на GitHub Actions:** ежедневно в **11:00 по времени Еревана (UTC+4)** (`0 7 * * *` UTC), плюс ручной запуск через `workflow_dispatch`.
- **Покрытие всех 18 клубов и ключевых источников:** поиск через **Firecrawl API** с немецкой и международной лексикой, приоритет официальных сайтов клубов над агрегаторами (`kicker.de`, `fussball.de`, `transfermarkt.de`).
- **Умная фильтрация через Gemini:** отсекает прошедшие матчи, молодёжные/резервные команды (`U23`, `U21`, `U19`, `II`), женские команды и дубли.
- **Полная таблица:** сохраняется в [`matches.md`](matches.md) и [`data/matches.json`](data/matches.json), а при наличии настроек — отправляется в Telegram-канал/чат.

## Настройка GitHub Actions

1. Создайте репозиторий на GitHub и загрузите туда содержимое этой папки.
2. Откройте **Settings → Secrets and variables → Actions → New repository secret** и добавьте:
   - `FIRECRAWL_API_KEY` — ключ от [Firecrawl](https://firecrawl.dev)
   - `GEMINI_API_KEY` — ключ от [Google AI Studio (Gemini API)](https://aistudio.google.com/)
   - `TELEGRAM_BOT_TOKEN` *(опционально)* — токен бота от `@BotFather`
   - `TELEGRAM_CHAT_ID` *(опционально)* — `@username` канала или числовой `chat_id` (бот должен быть администратором канала с правом публикации)
3. Перейдите во вкладку **Actions → Daily 2. Bundesliga Friendlies Monitor → Run workflow**, чтобы сделать первый тестовый запуск вручную.

## Локальный запуск

```bash
python -m venv .venv
source .venv/bin/activate  # или .venv\Scripts\activate на Windows
pip install -r requirements.txt
cp .env.example .env       # заполните ключи
python -m src.main
```

## Тесты

```bash
pytest -v
```
