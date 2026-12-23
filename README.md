# Lust & Love Master

Приватная гибридная LLM-платформа (FastAPI + SQLite + нативные ES-модули) с двумя глобальными режимами — **Обычный чат** и **Интерактивная история** — формальным движком состояния мира (**World State Engine**), связкой локальной `.gguf`-модели (`llama-server.exe`) с **5 бесплатными облачными API**, локальной генерацией иллюстраций (**ComfyUI + Qwen-Image 2.1**) и прозрачным шифрованием данных на диске (**AES-256-GCM**).

Актуальная версия платформы: **`v5.17.25`**.

Архитектура гибридного сюжетного режима описана в [docs/HYBRID_STORY_ARCHITECTURE.md](docs/HYBRID_STORY_ARCHITECTURE.md).

---

## Ключевые возможности

### 1. Гибридный AI-шлюз (Local LLM + 5 Cloud API)
- **Локальный инференс (`llama.cpp`):** автозапуск, остановка и переключение `.gguf`-моделей прямо из веб-интерфейса (`llama-server.exe`), индивидуальные профили аргументов запуска и GBNF-фильтр `RU_EN_GBNF_GRAMMAR` (RU/EN без мусорных алфавитов).
- **Облачные провайдеры (`ModelRouter` + `GeminiCLIManager`):**
  1. **Google Gemini (AI Studio)** — 1M контекст, каскад моделей.
  2. **Groq (LPU Cloud)** — сверхбыстрый вывод.
  3. **Mistral AI (La Plateforme)** — сильный русский язык.
  4. **OpenRouter (`:free`)** — каталог бесплатных моделей.
  5. **NVIDIA NIM (Build)** — кредиты разработчика.
- **Серверное и Личное API («Секреты»):** изоляция статусов здоровья, кулдаунов `429/503/504`, `runtime_engine`, `last_error` и статистики по SHA-256-отпечатку ключа (`Credential Scope`, без записи сырых ключей на диск), плюс фоновый умный пинг только активных ключей.
- **Умная очередь GPU (`GenerationQueue`):** облачный API и фоновый анализ мира через облако не занимают слот видеокарты; слот освобождается сразу после стриминга текста.

### 2. Два глобальных режима
- **Обычный чат:** стриминг с облака или локальной модели, сворачиваемые размышления (`<think>`), Markdown + KaTeX, веб-поиск (**Офлайн / Авто / Всегда**), загрузка вложений (текст/код на обоих движках; изображения, PDF, аудио/видео — через API) и режим прямой генерации картинок (**T2I / I2I** с батчами `1–8`).
- **Интерактивная история (`Сюжет`):**
  - **3 режима генерации текста (`story_engine_mode`):**
    - `auto` (*Авто: API + Лок.*) — обычные сцены ведёт облачный API; при `18+`-контексте или перехвате отказа в раннем буфере управление бесшовно уходит локальной модели без цензуры;
    - `local_director` (*Лок. + Режиссёр*) — API формирует короткий план хода (`plan_story_turn`), а художественный текст пишет локальная модель;
    - `local_only` (*Только лок.*) — полностью локальная работа.
  - **Составные ходы:** `*действие или мысли*`, `"реплика"`, `(указание режиссёру)` с разделением субъектов (NPC не слышат внутренние мысли ГГ).
  - **Мастер завязки** (включая веб-досье по каноничному произведению-источнику) и **импорт из ChatGPT** (`conversations.json`, `chat.html`, ссылки share, `.json`, `.txt`, `.md`).
  - **Вспомогательные задачи через `logic_llm`:** сжатие хроники (`append_story_summary` с дедупликацией и скользящим окном по хвосту `5500` символов), описание правок графа и ИИ-анализ импорта автоматически используют облачный API с откатом на локальную модель.

### 3. World State Engine и визуальные студии
- Фоновый асинхронный воркер **`WorldStateWorker`** с початковой сериализацией (`asyncio.Lock`), передачей контекста API пользователя и атомарным обновлением состояния чата.
- **Граф отношений и локаций (`graph_studio.js`):** связи `NPC↔ГГ` и `NPC↔NPC`, живые атрибуты персонажей (внешность, одежда, причёска, состояние, жив/погиб) и маршруты.
- **Structure Studio (`structure_studio.js`):** внутренние структуры, зоны/комнаты, односторонние и запертые проходы, библиотека переиспользуемых типов и авто-очистка уничтоженных объектов.
- **Формальная память мира:** игровые часы/погода/сезон, матрица секретов `known_by` (против метагейминга NPC), сюжетные линии, единый владелец предметов, эпизодическая память (SQL-RAG), снимки состояния (`story_snapshots`) и создание развилок сюжета.

### 4. Локальная генерация изображений (ComfyUI + Qwen-Image 2.1)
- Управление headless-процессом ComfyUI (`qwen_image_2.1_int8_convrot` + `qwen3vl_8b_int8_convrot_heretic` + `vae_bf16`) с нодой `PreviewImage`.
- Поддержка **T2I и I2I** (до 4 референсных изображений), батчей `1–8` и индивидуального тумблера **«Автоиллюстрации сцен»** для каждой истории.
- Аппаратная защита видеокарты: мониторинг температуры через `nvidia-smi`, пауза охлаждения, автоматический **VRAM-swap** (остановка `llama-server` на время рендера и возврат после завершения) и лайтбокс с зумом/панорамированием.

### 5. Безопасность, дизайн и мобильный доступ
- **Шифрование at-rest (`backend/crypto.py`):** **AES-256-GCM** для текстовых полей в SQLite (`enc:v1:`) и всех изображений/референсов на диске (`LLMENC01`), ключ из `DATA_ENCRYPTION_KEY` или автосозданный `data/.encryption_key`.
- **Авторизация:** email + 6-значные коды подтверждения (SMTP или dev-вывод в консоль), 2FA, восстановление пароля, перепривязка почты и изоляция чатов по пользователям.
- **Два стиля оформления:** **Apple Liquid Glass** (`liquid_glass.css`) и классическая тема (`styles.css`), полная адаптация под **iPhone Safari / iOS PWA** и HTTPS-туннели (**Tuna**, **Cloudflare**, **Tailscale**).

---

## Структура проекта

```text
local-llm-chat/
├── run.py                          # Точка входа (uvicorn, порт из PORT)
├── install.bat / start.bat         # Установка в 1 клик и запуск с Tuna-туннелем
├── setup_config.json               # Конфигурация установщика моделей и ComfyUI
├── pytest.ini                      # Конфигурация тестов (изоляция от comfyui/)
├── .env.example                    # Шаблон настроек окружения
├── data/chats.db                   # SQLite база (создаётся и мигрируется автоматически)
├── backend/
│   ├── main.py                     # Сборка FastAPI-приложения и lifespan (v5.14.0)
│   ├── config.py                   # Загрузка .env в Settings
│   ├── crypto.py                   # Шифрование AES-256-GCM (текст и файлы)
│   ├── database.py                 # ChatDatabase (миксины из repos/)
│   ├── auth.py / mailer.py         # scrypt-хеширование, токены и SMTP-коды
│   ├── llama_manager.py            # Менеджер процессов llama-server.exe
│   ├── llm_engine.py               # Локальные движки + OpenAI-compat + GBNF-фильтр
│   ├── gemini_cli_engine.py        # 5 Cloud API + скоупы ключей + HybridLogicEngine
│   ├── queue_manager.py            # Очередь GPU (FIFO + лимиты)
│   ├── schemas.py                  # Pydantic-схемы запросов
│   ├── story_importer.py           # Парсер ChatGPT JSON/HTML/Share/TXT/MD
│   ├── web_search.py               # Веб-поиск (DuckDuckGo / Tavily)
│   ├── story_engine/               # Модульный пакет логики историй
│   │   ├── __init__.py             # Единые реэкспорты (100% совместимость)
│   │   ├── json_utils.py           # Устойчивый парсинг и восстановление JSON
│   │   ├── characters.py           # Теги, ориентация, имена, атрибуты, шкала отношений
│   │   ├── turns.py                # Составные ходы, 18+-роутинг, анти-утечка, валидатор
│   │   ├── prompts.py              # Бюджетный системный промпт и промпты иллюстраций
│   │   ├── world_state.py          # Режиссёр, анализатор хода, часы, сводка хроники
│   │   └── wizard.py               # Мастер завязки, импорт, генерация графов и структур
│   ├── repos/                      # Репозитории SQLite (users, chats, world_graph, structures)
│   ├── routers/                    # FastAPI-роутеры (deps, auth, models, chats, world_graph, story)
│   └── services/                   # ModelRouter, WorldStateWorker, ImageGenManager (ComfyUI)
├── frontend/
│   ├── index.html                  # Разметка приложения
│   ├── styles.css / liquid_glass.css
│   ├── app.js                      # Основной клиент (ES-модуль)
│   ├── changelog.js                # История релизов и «Что нового»
│   ├── graph_studio.js             # Студия графов отношений и локаций
│   ├── structure_studio.js         # Студия внутренних структур и зон
│   ├── tutorial.js / custom_select.js
│   └── js/
│       ├── main.js                 # Инициализация и window.LLMApp
│       ├── core/                   # constants.js, api.js
│       └── ui/                     # toast, splash, viewport, theme, markdown, dialogs, lightbox, changelog_modal
├── scripts/                        # setup.ps1, tuna/cloudflare/tailscale, encrypt_existing_data.py
└── tests/                          # Автоматические unit/integration тесты (pytest)
```

---

## Быстрый старт (Windows)

### Вариант 1: Установка в 1 клик
1. Запустите `install.bat` — скрипт создаст `.venv`, установит зависимости, скачает `llama-server.exe`, стартовую `.gguf`-модель, при желании ComfyUI и веса **Qwen-Image 2.1** (настройки в `setup_config.json`).
2. Скопируйте `.env.example` в `.env` и проверьте нужные параметры (SMTP, ключи облачных API, прокси).
3. Запустите `start.bat` (или `start.bat ваш-поддомен` для Tuna).

### Вариант 2: Ручной запуск
```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
python run.py
```

Откройте адрес из сообщения о запуске. По умолчанию это `http://127.0.0.1:8000`.
Если порт занят, замените строку `PORT=8000` в локальном `.env` на свободный порт, например `PORT=8765`, и снова выполните `python run.py`.
Переменная `PORT` в окружении имеет приоритет над файлом `.env`. Для запуска без туннеля достаточно `python run.py`.
Для шифрования уже существующих незашифрованных данных выполните `.\.venv\Scripts\python.exe scripts\encrypt_existing_data.py`.

---

## Удалённый доступ с iPhone

- **Tuna (рекомендуется для РФ):** `powershell -ExecutionPolicy Bypass -File .\scripts\tuna_tunnel.ps1 -Subdomain ваш-поддомен`.
- **Cloudflare Tunnel:** `powershell -ExecutionPolicy Bypass -File .\scripts\cloudflare_tunnel.ps1`.
- **Tailscale:** `powershell -ExecutionPolicy Bypass -File .\scripts\tailscale_setup.ps1`.
- **Локальный Wi-Fi:** запустите с `$env:HOST="0.0.0.0"; python run.py`.

В Safari на iPhone откройте HTTPS-ссылку и нажмите **Поделиться → На экран «Домой»**.

---

## Тестирование и проверки

```powershell
# Запуск всех unit- и интеграционных тестов бэкенда
.\.venv\Scripts\python.exe -m pytest -v

# Проверка синтаксиса JS/ES-модулей (Node.js)
node --check frontend\changelog.js
Get-Content -Raw -Encoding UTF8 frontend\app.js | node --input-type=module --check
```

---

## Ключевые переменные `.env`

- `LLM_BACKEND=openai_compat`, `OPENAI_BASE_URL=http://127.0.0.1:8080/v1`, `LLAMA_AUTOSTART=true`
- `LLAMA_DEFAULT_ARGS=-ngl 99 -c 8192 -ctk q8_0 -ctv q8_0` *(для 12 ГБ VRAM можно `-c 16384`)*
- `ENFORCE_RU_EN_ONLY=true` — GBNF-блокировка лишних алфавитов
- `ENCRYPT_DATA_AT_REST=true` и опционально `DATA_ENCRYPTION_KEY=...`
- `ALLOW_REGISTRATION=true` *(поставьте `false`, когда все нужные аккаунты созданы)*
- `SMTP_HOST` / `SMTP_PORT` / `SMTP_USER` / `SMTP_PASSWORD` / `SMTP_FROM` — отправка 6-значных кодов (пока пусто, коды печатаются в консоль `[MAIL DEV]`)
- `SERVER_GEMINI_API_KEY` / `SERVER_GROQ_API_KEY` / `SERVER_MISTRAL_API_KEY` / `SERVER_OPENROUTER_API_KEY` / `SERVER_NVIDIA_API_KEY` *(плюс соответствующие `SERVER_*_PROXY`)*
