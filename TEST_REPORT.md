# Отчёт проверки — 2026-12-01

## Расширение платформы: актуальный прогон

После добавления forge/OAuth/полных ограниченных снимков/итераций/артефактов общий прогон `pytest backend/tests scripts/tests` с `RUN_INTEGRATION=1` и `RUN_DOCKER_TESTS=1` дал **67 passed, 5 skipped**. Пять opt-in сценариев: Node/Go без env в этом прогоне, два внешних GitHub import и два прежних Gitea/broker теста. Node/Go отдельно повторены с runtime image IDs: **1 passed**. Оба настоящих import/mirror `octocat/Hello-World` отдельно прошли; временные репозитории удалены. Предупреждение Starlette/httpx остаётся.

Новые проверки включают настоящий broker snapshot и создание разрешённого нового файла → commit → PR, изоляцию скачивания артефактов, защищённые метрики, OAuth state/replay/refresh, защиту main с `mango/ci`. Многошаговое исправление и суммарная стоимость проверены фикстурой; настоящая модель не вызывалась. Полный контекст не расширяет разрешённые пути редактирования.

Реальный OAuth в Edge и refresh-токен Gitea проверены отдельно. UI forge на 1440/390 px: код, чтение на SHA и PR, без JS-ошибок/переполнения. Production build и 8 UI-тестов прошли. После финальной сборки API фоновый worker выполнил `frontend/e2e/ci-real.mjs`: постановка через браузер, реальный Docker CI, совпадение checked/source SHA, показ результата — PASS.

Операторские проверки: локальный экспорт существующего зашифрованного архива и идемпотентный повтор; отказ повреждённого restore до создания томов; CLI repos/settings/health. Probe вернул 100/100 HTTP200 (p95 около45 мс), измерял только health, не пропускную способность Git. `scripts/operations.py health` после запуска worker: ok=true, просроченных lease нет, свободное место и свежая копия обнаружены.

Текущие ограничения: [STATUS.md](STATUS.md). Ниже сохранены результаты предыдущих этапов; прежние утверждения об отсутствии OAuth/новых файлов/импорта заменены этим разделом. Внешний AI, отдельный production-сервер, off-host backup и длительная Git-нагрузка по-прежнему не проверены.

## Управление пользователями и ролями

`RUN_INTEGRATION=1 python -m pytest backend/tests/test_users_integration.py -q`: 7 passed, реальные Gitea/PostgreSQL. Проверены запрет обычному участнику администрировать аккаунты, запрет самоотключения/самопонижения, создание без утечки пароля, повышение/блокировка/разблокировка, завершение сессий, выдача read/write/admin и отзыв, запрет читателю повысить себя, защита владельца. `RUN_INTEGRATION=1 python -m pytest backend/tests/test_api_integration.py backend/tests/test_execution.py -q`: 27 passed. Существующие 8 frontend-тестов прошли.

`node e2e/users-real.mjs`: Edge1440/390, реальные создание/повышение/блокировка пользователей и выдача/смена/отзыв прав проекта прошли. Найденные во время проверки проблемы точного имени select и мобильного переполнения исправлены; мобильная таблица заменена карточками. `users-*.png` и `members-*.png` находятся в игнорируемом frontend/test-results; мобильный экран просмотрен. Тестовые созданные пользователи блокируются, временный прямой доступ fixture outsider отзывается. Новая функциональность проверена локально, не на staging/production.

## Проверки после редизайна

`npm run build` и `npm test`: успешно, 8/8. `MANGO_UI_URL=http://localhost:8088 node e2e/real.mjs`: реальные сценарии входа, создания/отмены и изоляции пользователя прошли на 1440 и390px. `node e2e/design.mjs`: поиск/сброс, фильтры задач и форма прошли на1440/768/390px, без JS-ошибок и горизонтального переполнения. Скриншоты `frontend/test-results/design-*.png` просмотрены; данные из настоящего API, секреты не выводились. Интерфейс собран в существующий frontend/dist, обслуживается локальным Caddy.

## Окружение

Windows, Python 3.12 в `.venv`, Docker Desktop с Linux-контейнерами, Edge. Отдельный проект `C:\dev\mango-code`; Cloudbox, Mango Messenger и SocialNet не изменялись. Gitea 28.4.0, PostgreSQL 17.12, Caddy 2.11.9 реально запущены. Изображения закреплены digest; Python и npm зависимости закреплены lock-файлами.

## Фактически выполнено

| Проверка | Результат |
|---|---|
| `.venv\Scripts\python.exe -m pytest backend\tests\test_api_integration.py -q` с `RUN_INTEGRATION=1` | Первые 12 сценариев прошли; после добавления проверки устаревшего SHA и конкурентного бюджета все 14 прошли в общем прогоне |
| Execution/provider unit tests | 13 прошли: stale/revoked source, patch restrictions, cancellation, provider errors, unknown/invalid usage и др. |
| Реальные Docker sandbox tests с `RUN_DOCKER_TESTS=1` | 4 прошли: непривилегированный UID, отсутствие socket/секретов, сеть недоступна, лимит tmpfs, таймаут, отмена, очистка своих осиротевших контейнеров |
| Реальная Gitea integration | Fix → ветка → commit → CI на result SHA → status → PR → review/comment; main не менялась |
| Реальный HTTP broker integration | Вход → PostgreSQL queue → claim без токена пользователя → worker → CI/fix/review → Gitea → успешный результат API |
| `npm test` | 8 компонентных тестов прошли, включая защиту от позднего ответа предыдущей сессии |
| `npm run build` | TypeScript и production-сборка Vite успешны |
| `npm audit --omit=dev` и `npm audit` | 0 известных уязвимостей на момент проверки |
| `python -m pip_audit -r backend/requirements-lock.txt --disable-pip --no-deps` | No known vulnerabilities found; lock пока без hashes |
| Compose development/server `config --quiet` | Успешно |
| Caddy validate | Успешно |
| Role isolation PostgreSQL | CONNECT роли Gitea к Mango и наоборот запрещён |
| `http://localhost:8088`, `/healthz` | HTTP200, database ok |
| Backup/restore | Новые тома, совпадение записей/хешей tasks+budgets, всех7 Git refs, успешный `git fsck --full` |

Общий backend-прогон с четырьмя RUN_* флагами первоначально дал **31 passed, 2 failed**: два теста Gitea использовали относительный путь к реквизитам, работавший только из backend. Путь исправлен на расположение относительно файла теста; повторный прогон именно этих двух сценариев дал **2 passed за14,81с**. Итого все33 backend-сценария прошли, проверки не отключались.

Остаётся предупреждение Starlette TestClient об устаревании адаптера httpx; оно не скрыто. Runtime использует httpx для внешних запросов. На успешность проверок предупреждение не повлияло.

## Браузер

Edge, 1440×1000 и390×844. `frontend/e2e/real.mjs` использует настоящий API/Gitea/PostgreSQL: вход владельца, приватный проект, создание и отмена задачи, вход постороннего пользователя, отсутствие чужого проекта и404 при чтении чужой задачи. Нет горизонтального переполнения/ошибок JS/browser storage токена.

`frontend/e2e/ci-real.mjs`: пользователь запускает `["python","app.py"]`, настоящий worker выполняет контейнер, UI показывает succeeded, `ci.passed=true`, `checked_sha==source_sha`. Отчёты/скриншоты находятся в игнорируемом `frontend/test-results/`. Отдельные fixture browser tests также существуют; они не выдаются за реальную интеграцию.

## Резервное восстановление

Зашифрованный архив `backups/integration.fernet` восстановлен в новый проект `mango-restore-check` без публикации портов. На момент снимка: 6 пользователей Gitea,1 репозиторий,3 issues/PR,7 задач Mango,29 записей аудита. Данные задач/бюджетов и7 Git refs совпали. HEAD `9b3e4590d8800d47804712ee606665d700d8635b`; `main:app.py` читается. Restore-контейнеры остановлены, тома сохранены. Последующие тесты добавили новые задачи/PR в рабочий стек; архив отражает согласованное состояние своего момента, не эти последующие записи.

## Что не доказано

- Вызов настоящей внешней модели: API-ключ отсутствует. В integration fix/review использована явно обозначенная TEST FIXTURE; production worker её не использует.
- Реальная оплата/биллинг модели; известны только проверенная логика резервирования и тесты HTTP-адаптера.
- Серверный Linux/systemd запуск на физически отдельном worker, публичные DNS/HTTPS, staging/production.
- Внешнее backup-хранилище, расписание, восстановление больших объёмов >512МиБ.
- Полный checkout/бинарные файлы/универсальные CI workflow, shared-kernel tenant isolation, общий лимит Git/LFS и автоматическое хранение/очистка артефактов.
- Живой импорт GitHub/миграция issues, PR и Actions: конфигурация допускает github.com, но действующие проекты не переносились.

Основной результат — локально проверенный пилот. Это не заключение о готовности к production.
