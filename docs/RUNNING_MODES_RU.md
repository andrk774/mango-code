# Mango Code: отдельно и рядом с Mango Ecosystem

![Проекты Mango Code](screenshots/02-projects.png)

Скриншот существующего демонстрационного стенда из руководства проекта. Это не новая проверка рабочего сервера.

Проверено по файлам проекта 3 декабря 2026. Команды рассчитаны на PowerShell, если явно не указан Linux. Docker-команды запускаются из корня соответствующего проекта. Для контейнерной сборки нужны Git и Docker Engine/Compose v2; Windows — Docker Desktop с Linux containers. `docker compose config --quiet` проверяет конфигурацию, не выводя секреты.


## Самостоятельный запуск

Нужны Python 3.12, Node.js 22+, Docker Compose и Git. Команды из нового checkout:

```powershell
git clone https://github.com/andrk774/mango-code.git
cd mango-code
python scripts/setup.py
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes -r backend/requirements-lock.txt
Push-Location frontend
npm ci
npm run build
Pop-Location
docker compose -f compose.yml -f compose.development.yml config --quiet
docker compose -f compose.yml -f compose.development.yml up -d --build
.\.venv\Scripts\python.exe scripts/build_ci_images.py --configure
.\.venv\Scripts\python.exe scripts/create_admin.py --username owner --email owner@example.org
```

`setup.py` создаёт секреты и отказывается затирать существующий `.env`; при обновлении его пропускают. Пароль администратора вводится скрыто. Адрес UI — `http://localhost:8088`, Gitea — `http://localhost:3300`, development API — `http://localhost:8010/docs`, Git SSH — порт 2224.

Worker запускается отдельным процессом:

```powershell
.\.venv\Scripts\python.exe scripts/start_local.py worker
```

Docker должен быть доступен worker. Для модели настройте endpoint, model, ключ и верхние тарифы по README; без модели можно проверить интерфейс/Git, но не успешный ответ ИИ. Не выдавайте worker административный токен Gitea. Для проверки создайте отдельный тестовый репозиторий и задачу CI; merge исправлений выполняет человек.

## В составе экосистемы

Mango Code можно разместить рядом с другими сервисами под своим HTTPS-доменом и добавить ссылку на портале. **Готовой прямой интеграции Mango ID в данном репозитории не подтверждено.** Реализован вход через Gitea OAuth2/PAT, см. `docs/OAUTH.md`. Размещение под общим доменом не делает роли Gitea ролями Mango ID.

Для совместного размещения оставьте собственные БД, Gitea, очередь и worker, задайте внешние URL по `compose.server.yml`, подключите общий proxy и отдельное хранилище. Не запускайте development API публично без настройки. При переходе на Gitea как identity broker сначала проверьте привязку/выход и права на тестовом стенде; это отдельная интеграция, а не переключатель `AUTH_MODE`.

Проверьте UI, вход Gitea, доступ читателя/разработчика, выполнение CI и восстановление worker. Подробности: `docs/GUIDE_RU.md`, `OPERATIONS.md`, `deploy/ci/README.md`.

## Проверка результата

Успешный healthcheck означает доступность процесса, а не готовность всех функций. В чистом профиле браузера проверьте вход, выход, повторный вход и сохранение тестовых данных после перезапуска. Для Mango ID дополнительно проверьте возврат на исходный сервис, выход и повторный вход уже связанного пользователя. Не проверяйте это массовыми операциями над рабочими аккаунтами.

## Обновление, остановка и резервные копии

1. Запишите текущий commit (`git rev-parse HEAD`), тег образа и список действующих Compose-файлов. На рабочем сервере сохраняйте все overlays, а не только базовый файл.
2. Сохраните БД, пользовательские файлы и секреты в закрытую копию вне сервера. Проверяйте восстановление в отдельную пустую БД; архив без проверки восстановления недостаточен.
3. Обновляйте чистый checkout через `git pull --ff-only`. При локальных изменениях сначала сохраните их; `reset --hard` здесь не нужен.
4. Повторите команду сборки/запуска из выбранного режима, проверьте health и вход. Миграции могут потребовать отдельного плана отката БД; возврат старого образа не всегда достаточен.
5. Для обычной остановки замените `up -d --build` на `stop`, сохранив все `-f`, `--env-file` и project name. Затем `start`. **Не используйте `down -v`: это удаляет тома.**

## Если не работает

| Симптом | Проверка |
| --- | --- |
| Docker daemon недоступен | Запустите Docker Desktop с Linux containers; `docker version` должен показать Client и Server. |
| Порт занят | Проверьте `Get-NetTCPConnection -State Listen`; меняйте только внешний порт и соответствующий публичный URL. |
| Контейнер перезапускается | `docker compose … ps`, затем `logs --tail 100` нужного сервиса; не публикуйте журналы с токенами. |
| База отвергает пароль | Изменение `.env` не меняет пароль существующего пользователя PostgreSQL. Согласуйте пароль с БД, не удаляйте том. |
| `invalid_redirect_uri` | URI клиента должен точно совпасть с HTTPS-доменом и callback, включая путь. |
| Вход возвращает на форму | Проверьте часы сервера, HTTPS, Secure cookies, issuer, клиентский секрет и доверенные proxy. Не отключайте проверку TLS. |
| На телефоне не открывается localhost | На Galaxy localhost — сам телефон. Используйте доступный адрес сервера, HTTPS и проверьте маршруты VPN. |
| Письмо не пришло | Mailpit — локальный почтовый приёмник. Для внешней почты нужны SMTP, корректный отправитель, SPF/DKIM и проверка доставки. |

Секреты, `.env`, дампы, журналы, cookies и данные пользователей в GitHub не загружаются. В примерах ниже/выше значения-заглушки нужно заменить своими.
