# jobtrack

Локальный трекер поиска работы: канбан-доска вакансий с автоматическим сбором
из Telegram-каналов и ручным импортом. Всё хранится в CSV-файлах в `data/`,
сервер слушает только `127.0.0.1`.

## Быстрый старт

```bash
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev]"

# демо-данные, чтобы доска не была пустой
.venv/bin/python scripts/seed.py

./run.sh
```

Либо просто `./run.sh` — он сам создаст venv и установит зависимости.
Доска: http://127.0.0.1:8777

## Настройка Telegram (опционально)

1. Получите `api_id` и `api_hash` на https://my.telegram.org
   (раздел «API development tools»).
2. Скопируйте `.env.example` в `.env` и заполните `TG_API_ID`, `TG_API_HASH`.
3. Выполните одноразовый логин (создаст `data/telegram.session`):

   ```bash
   .venv/bin/python scripts/tg_login_qr.py
   ```

4. В `config.yaml` пропишите каналы с вакансиями вместо плейсхолдера:

   ```yaml
   telegram:
     channels: ["@channel_placeholder"]
   ```

Без session-файла Telegram-источник просто пропускается с предупреждением
в логе — остальное приложение работает.

## Конфигурация (`config.yaml`)

| Ключ | Что делает |
|---|---|
| `schedule.cron` | расписание автодампа (cron-формат, по умолчанию 09:00) |
| `telegram.channels` | список каналов для сбора |
| `telegram.lookback_days` | окно выборки сообщений в днях |
| `telegram.keywords` | фильтр постов по ключевым словам |
| `sources.*` | включение/выключение источников |

При старте сервера, если последний дамп был больше 20 часов назад (или его
не было), дамп запускается сразу (catch-up).

## Источники

- **telegram** — сбор постов из каналов через Telethon.
- **manual** — ручной импорт через кнопку «+ Вакансия» (URL + текст).
- **linkedin** — заглушка, точка расширения (`app/sources/linkedin.py`).

## Данные

- `data/vacancies.csv` — собранные вакансии (перезаписывается дампом).
- `data/statuses.csv` — статусы и заметки пользователя (дамп их не трогает).
- `data/status_history.csv` — история смен статусов (append-only).
- `data/dump_log.csv` — журнал запусков дампа.

## Тесты

```bash
.venv/bin/pytest
```
