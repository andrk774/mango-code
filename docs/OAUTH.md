# Вход через Gitea

Mango использует учётную запись Gitea: отдельного пароля Mango нет. Вход выполняется через authorization code + PKCE S256. Поддерживается автоматическое обновление access token без продления 12-часовой сессии Mango.

## Настройка

В Gitea откройте настройки пользователя → Applications → OAuth2 Applications. Создайте confidential application с точным callback `https://ваш-mango/auth/gitea/callback`.

Добавьте в приватный `.env`:

```dotenv
GITEA_OAUTH_CLIENT_ID=идентификатор
GITEA_OAUTH_CLIENT_SECRET=секрет
API_PUBLIC_URL=https://ваш-mango
GITEA_PUBLIC_URL=https://ваш-gitea
SECURE_COOKIE=true
```

Пересоздайте API контейнер после изменения окружения. Для локальной разработки callback — `http://localhost:8088/auth/gitea/callback`, `SECURE_COOKIE=false`. Скрипт `scripts/register_oauth_local.py` предназначен только для локального стенда с тестовым администратором из `.runtime/admin-integration.json`; сохраняет секрет приложения в игнорируемый `.runtime/oauth-application.json`.

`GET /auth/gitea/status` сообщает доступность входа; `/auth/gitea/start` начинает навигацию браузера. Запрашиваются `write:user write:repository write:issue`: `write:user` нужен Gitea для создания репозитория через `POST /user/repos` и включает чтение профиля. Административные права автоматически не запрашиваются. Для административных операций остаётся вход с персональным токеном соответствующих прав. После изменения scope существующие пользователи должны войти через Gitea заново и подтвердить новые разрешения.

## Защита и срок действия

State одноразовый, хранится хешированным в PostgreSQL и привязан к отдельной HttpOnly/SameSite=Lax cookie браузера. Срок — 10 минут. PKCE verifier, access token и refresh token шифруются ключом приложения. Cookie сессии содержит случайное значение; в базе хранится его SHA-256. После входа браузер получает только HttpOnly cookie сессии, не токены Gitea.

При обновлении токена обновляются также копии в ожидающих и выполняемых заданиях той же сессии. Одновременное обновление сериализуется PostgreSQL advisory lock; конфликтующий запрос получает 409 и может быть повторён. Истёкшая или отозванная авторизация требует повторного входа. Недоступный Gitea не подменяется локальной авторизацией.

## Проверки

`RUN_INTEGRATION=1` и `python -m pytest backend/tests/test_oauth_integration.py -q` проверяют браузерную привязку state, защиту от повтора, создание зашифрованной сессии и отключение ненастроенного OAuth. Эти тесты используют настоящий PostgreSQL/Gitea, но подменяют обмен authorization code; живой браузерный вход проверяется отдельно.

Протокол: [официальная документация Gitea OAuth2](https://docs.gitea.com/development/oauth2-provider/).

На локальном стенде 2026-12-01 выполнен настоящий вход в Edge через Gitea с отдельным тестовым пользователем: подтверждение приложения, PKCE callback и `/api/session` вернули корректную личность. Принудительное истечение OAuth access token в тестовой сессии также проверено: Gitea выдал новую пару токенов, запрос сессии вернул 200, срок сессии Mango не продлился. Повторяемый браузерный сценарий — `node scripts/verify_oauth_browser.mjs`; требует локального тестового пользователя из приватного `.runtime/oauth-user.json` и настроенного приложения.
