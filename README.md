# Mango Code

Закрытая Git-платформа на Gitea с собственным русскоязычным интерфейсом задач, PostgreSQL-очередью и отдельным Python worker. Код Gitea не изменяется. Репозитории, организации, команды, issues, PR и пакеты обслуживает Gitea; Mango Code добавляет задачи CI и ИИ.

**Статус: локальный пилот, не production-ready.** Реальные Gitea, PostgreSQL и Docker проверены. Внешняя модель не вызывалась: ключ не задан. Сценарии исправления и review проверены с тестовой моделью; фикстура существует только в тестах. Staging и production не развёрнуты.

## Быстрый запуск

Требуются Python 3.12, Node.js 22+ и работающий Docker с Compose. В Windows используйте Docker Desktop с Linux-контейнерами либо WSL2. Команды из корня проекта:

```sh
python scripts/setup.py
python -m venv .venv
# Linux/WSL2:
.venv/bin/python -m pip install -r backend/requirements-lock.txt
# Windows вместо .venv/bin/python используйте .venv\Scripts\python.exe
cd frontend
npm ci
npm run build
cd ..
docker compose -f compose.yml -f compose.development.yml up -d --build
python scripts/create_admin.py --username owner --email owner@example.org
```

`setup.py` создаёт уникальные секреты и отказывается перезаписывать существующий `.env`. Если файл уже создан, повторно запускать эту команду не нужно. Пароль первого администратора вводится скрыто. Публичная регистрация выключена.

- Интерфейс: http://localhost:8088
- Gitea: http://localhost:3300
- Git SSH: порт 2224
- API: http://localhost:8010/docs (development)

Создайте репозиторий и приглашённых пользователей через Gitea. Перед исправлениями защитите основную ветку: выключите прямой push и force push, задайте обязательное человеческое review. Mango Code проверяет защиту основной ветки при создании задачи исправления. Правила не меняются агентом; merge выполняется человеком.

В Gitea создайте персональный токен в Settings → Applications. Для чтения нужны `read:user`, `read:repository`; для исправлений и CI — `write:repository`; для комментариев review — также `write:issue`. Создание репозитория через Gitea API требует `write:user` — самому интерфейсу Mango Code это право не требуется. Токен вводится на странице входа; приложение сохраняет его зашифрованным на сервере и выдаёт HttpOnly-сессию на 12 часов. В browser storage токен не записывается. Отзыв токена или прав в Gitea прекращает доступ.

## Worker и модель

Для локальной проверки запустите вторым процессом:

```sh
# Windows
.venv\Scripts\python.exe scripts/start_local.py worker
# Linux/WSL2
.venv/bin/python scripts/start_local.py worker
```

На машине worker команда `docker` должна быть доступна. Если Docker Desktop установлен вне PATH, задайте `DOCKER_BIN` абсолютным путём к docker.exe. Worker обращается к API; база и пользовательские токены Gitea ему не выдаются. Для отдельного Linux-сервера подготовлены `deploy/mango-worker.service` и `deploy/worker.env.example`.

Для внешней модели настройте на worker `MODEL_ENDPOINT` (HTTPS OpenAI-совместимый `/v1`), `MODEL_NAME`, `MODEL_API_KEY`, `MODEL_INPUT_USD_PER_MILLION`, `MODEL_OUTPUT_USD_PER_MILLION`. Цены задаются как верхние оценки для выбранной модели. Без них платные вызовы блокируются. Публичные endpoint/model также задайте основному API, чтобы пользователь видел, куда уйдёт код. Перезапустите сервисы после изменения окружения. Ключ в frontend не передаётся.

Сценарий: выбрать репозиторий и ветку → указать файлы → выбрать вопрос, review, исправление либо CI → просмотреть состояние и результат. Для review нужен номер PR внутри того же репозитория. Для объяснения ошибки выберите ранее выполненную задачу CI. Команда CI задаётся JSON-массивом, например `["python", "app.py"]`.

**Ограничение CI:** в Python-контейнер передаются только явно выбранные текстовые файлы точного SHA. Это не полный checkout и не универсальная замена GitHub Actions. Сеть отключена, установка зависимостей из интернета не выполняется. Для полноценного проекта нужны заранее подготовленный доверенный образ и явная поддержка полного снимка репозитория. В PR это ограничение указано, AI-review не объявляется независимым CI.

Исправление меняет только выбранные существующие файлы. Новые файлы, бинарные данные, workflow и секретные пути исключены. Получаются отдельная ветка и PR; автоматического merge нет. Если исходная ветка изменилась, результат отклоняется. После неопределённого сбоя публикации автоматический повтор выключен: проверьте ветку `mango/task-<id>` и аудит перед новым заданием.

## Проверки

```sh
.venv/bin/python -m pytest
cd frontend
npm test
npm run build
npm audit
```

Windows использует `.venv\Scripts\python.exe`. Без специальных флагов интеграционные тесты пропускаются с причиной. Реальная интеграция требует локального стека и изолированных тестовых пользователей:

```sh
.venv/bin/python scripts/integration_seed.py
RUN_INTEGRATION=1 .venv/bin/python -m pytest backend/tests/test_api_integration.py
RUN_DOCKER_TESTS=1 .venv/bin/python -m pytest backend/tests/test_sandbox_integration.py
RUN_GITEA_TESTS=1 RUN_BROKER_TESTS=1 .venv/bin/python -m pytest backend/tests/test_gitea_integration.py
```

В PowerShell задайте переменные через `$env:RUN_INTEGRATION='1'` и аналогично. Тестовый seed создаёт отдельные приватные репозитории/пользователей и хранит реквизиты только в игнорируемом `.runtime/integration.json`. Не запускайте seed на публичном production. Тесты не расходуют бюджет внешней модели. API-тесты используют временную схему PostgreSQL и удаляют только её.

См. [TEST_REPORT.md](TEST_REPORT.md) для фактически выполненных команд и результатов, [STATUS.md](STATUS.md) для оставшихся работ. Архитектура — [ARCHITECTURE.md](ARCHITECTURE.md), ограничения безопасности — [SECURITY.md](SECURITY.md), эксплуатация — [DEPLOYMENT.md](DEPLOYMENT.md), копии — [BACKUP_RESTORE.md](BACKUP_RESTORE.md). Лицензии компонентов перечислены в [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
