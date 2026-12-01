# Развёртывание Mango Code

## Development: Linux, WSL2 и Docker Desktop

Требуются Docker Engine/Compose, Python 3.12 и Node.js для сборки React. Все команды выполняются из корня проекта. Сначала создайте уникальные секреты:

```sh
python scripts/setup.py
docker compose -f compose.yml -f compose.development.yml up -d db gitea
python scripts/create_admin.py --username owner --email owner@example.org
```

Пароль администратора вводится скрыто. Общего пароля по умолчанию нет. Открытая регистрация отключена; приглашённых пользователей создаёт администратор Gitea. `.env` содержит секреты: храните его с правами владельца, исключайте из Git, логов и пересылки. В Windows ограничьте ACL каталога вашим пользователем; Unix mode сам по себе не обеспечивает Windows ACL.

Gitea: http://localhost:3300, Git SSH: localhost:2224. PostgreSQL доступен локальным тестам на 127.0.0.1:5548, API на 127.0.0.1:8010, интерфейс на http://localhost:8088. Эти порты публикуются только development override. База имеет отдельные роли `gitea` и `mango`; CONNECT к чужой базе отозван.

После установки Python зависимостей/сборки интерфейса по README:

```sh
docker compose -f compose.yml -f compose.development.yml up -d --build api web
docker compose -f compose.yml -f compose.development.yml ps
```

Для Windows, если Docker не в PATH, добавьте к PATH текущего PowerShell каталог установки `DockerDesktop/resources/bin`. Не печатайте `docker compose config` без `--quiet`: развёрнутая конфигурация содержит секреты.

## Основной сервер

Подготовлен отдельный `compose.server.yml`: он не открывает PostgreSQL/API; Caddy предоставляет HTTPS для `APP_DOMAIN` и `GIT_DOMAIN`. Укажите `GITEA_PUBLIC_URL=https://<GIT_DOMAIN>`, SSH domain/port, внешние модельные настройки и корректные публичные URL API/OAuth по README. Настройте защищённое хранение `.env`, резервные копии и мониторинг. Затем:

```sh
docker compose -f compose.yml -f compose.server.yml config --quiet
docker compose -f compose.yml -f compose.server.yml up -d --build
```

Это инструкция для последующего авторизованного развёртывания, не свидетельство публикации. DNS, публичный HTTPS и доступ извне здесь не проверены. Не объединяйте server и development overrides.

## Отдельный worker

Worker подключается к брокеру API и не получает пароли PostgreSQL/Gitea или файловую систему Git-сервера. Доверенный управляющий процесс worker хранит ключ модели на своём сервере; ключ не передаётся в исполняемый контейнер задачи. Параметры находятся в `deploy/worker.env.example`, unit — `deploy/mango-worker.service`. На отдельном Linux узле создайте `/opt/mango-code/.venv`, установите `backend/requirements-lock.txt`, положите секреты в `/etc/mango-code/worker.env` с правами 0600 и установите unit. Пользователь управляющего процесса с доступом к Docker обладает высокими полномочиями на этом выделенном узле; Docker socket не попадает внутрь задач. Контейнеризация на том же Docker Desktop — только локальный тест, не доказанная многопользовательская изоляция.

Gitea Actions по умолчанию отключены: встроенный привилегированный runner не регистрируется. CI Mango Code выполняется отдельным worker. Workflow GitHub Actions автоматически совместимыми не считаются.

В конфигурации Gitea ограничены отдельный LFS-файл (100 МиБ), LFS batch (100 объектов), пакеты одного владельца (1 ГиБ/100 версий). Это не общая квота Git+LFS: полное ограничение дискового пространства и автоматическая очистка устаревших LFS не реализованы. Такие данные нельзя удалять по возрасту без проверки ссылок. Для сервера требуется файловая квота/мониторинг и проверенная процедура Gitea GC. Ограничения взяты из [официальной конфигурации](https://docs.gitea.com/administration/config-cheat-sheet/).

## Обновление и откат

1. Остановите выдачу работ и дождитесь/отмените активные задания, остановите worker.
2. Сделайте проверяемую зашифрованную копию, сохраните исходный Git commit и `.env` в отдельном защищённом хранилище.
3. На отдельном проекте восстановите копию и примените новые образы/миграции; выполните проверки доступа, Git clone/push, очереди и PR.
4. Только после успешной проверки обновляйте основной узел.
5. При несовместимой миграции откат требует старого кода и восстановления согласованных данных. Не запускайте старый бинарник поверх новой схемы без проверки совместимости.

## Версии

Выбраны Gitea 28.4.0, PostgreSQL 17.12-alpine и Caddy 2.11.9-alpine. Версии проверены 2026-12-01 по [официальной инструкции Gitea](https://docs.gitea.com/installation/install-with-docker/), [политике PostgreSQL](https://www.postgresql.org/support/versioning/) и [релизу Caddy](https://github.com/caddyserver/caddy/releases/tag/v2.11.9). Gitea поддерживает PostgreSQL >=12. PostgreSQL 17 выбран как поддерживаемая ветка; менять major на 19 без миграционной проверки не требуется.

Python образ закреплён на 3.12.12-slim-bookworm; это совместимая базовая версия, не утверждение о последнем патче Python. Перед серверным развёртыванием проверьте обновления безопасности базовых образов. Gitea, PostgreSQL, Caddy и Python дополнительно закреплены digest полученных образов.
