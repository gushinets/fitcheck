# DEV-1019 — план входа через Payment Portal

Статус: предложение к реализации; команды не запускались, код не менялся. Worktree codex/dev-1019-anytoolai-auth, база 58a06e0.

## Spec
DEV-1019, ADR-001, HTTP-контракт Portal V2 и инструкция docs/integrations/external-backend-integration.md в payments-portal/main. Использован выполненный статический разбор auth/service.py, api/auth.py, api/dependencies.py, storage/identity.py, guests/claim.py, api/runtime.py, lib/web/server.ts и relay.ts. Security-находка: комментарий DEV-1019#comment-2111a76a-3b30-4c22-959d-dee8408d12ea. Повторный общий review не нужен; перед исполнением сверить изменившиеся файлы и актуальный контракт.

## Независимость от DEV-1090
Продолжать можно: DEV-1090 меняет браузерную сессию Portal; FitCheck использует authorize, exchange и introspect с отдельным consumer и сервисным ключом. Основной токен Portal никогда не читается FitCheck. DEV-1090 требует сохранить делегированный контракт. После его выпуска повторить E2E. Остаточный риск компрометации доверенного Portal сохраняется; публичный запуск оценивается отдельно, отсутствие DEV-1090 не блокирует разработку и тестовый контур.

DEV-1022 поставляет реальные consumer/callback/ключи. Без него локальные проверки используют контрактный двойник, межсервисная приёмка остаётся невыполненной. DEV-1078 пока In Review; SDK подключается после его завершения в DEV-1079. Базовый вход продолжается по HTTP за заменяемым интерфейсом.

## Target и Global Constraints
Сохранить Next.js/React, FastAPI, SQLAlchemy/PostgreSQL/Alembic, uv/pnpm, существующий backend и worker. Новый сервис/BFF сверх существующего relay, Redis и Kernel не нужны. Сохранить структуру components/web + lib/web без массового frontend-рефакторинга.

```mermaid
flowchart LR
 B[Браузер] --> N[Next.js callback / relay]
 N --> F[FitCheck auth]
 F --> D[(Локальные сессии / Owner)]
 F --> I[integrations/anytoolai]
 I --> P[Portal exchange / introspect]
 F --> A[Профиль / история / анализ]
```

Portal владеет аккаунтом и родительской сессией; FitCheck — локальной cookie, браузерной попыткой и owner данных. Сопоставление по consumer/tenant/region/UUID, не email. Старые аккаунты автоматически не переносить и не удалять.

Cookie FitCheck: opaque handle, HttpOnly, production Secure, SameSite=Lax, Path=/, host-only __Host-. В БД digest handle. Делегированный токен нужен для introspect: хранить его за handle на сервере защищённым обратимым шифрованием через проверенную библиотеку (например cryptography, прямую зависимость добавить только при необходимости), отдельный env key/key-id. Не писать собственный алгоритм и не хранить токен в browser storage/DTO/логах. Секреты ограничены сроком сессии.

Срок локальной авторизации не дольше min(exchange.expires_at, introspection.valid_until); refresh token нет. Каждый защищённый HTTP-запрос проверяет introspect один раз, с request-scoped reuse, без cached-auth между запросами. Consumer/tenant/region/UUID и V2 DTO проверяются строго. Policy revision сохраняется монотонно до доступа, в отдельном коротком commit; HTTP выполняется без DB-lock. Низкая in-flight revision не разрешает новый запуск.

Обычное истечение требует reauth; pending intent сохраняется только исходному владельцу. При подтверждённом отзыве, logout или смене аккаунта очистить private client state. При timeout/невалидном ответе/неожиданном 401/ошибке сервиса — 503 без уничтожения сессии и без guest fallback. Только точные документированные ошибки истечения/родительского отзыва дают окончательный 401. Logout FitCheck предлагается локальным; глобальный выход из Portal не обещать. Это пользовательское допущение нужно подтвердить перед изменением кнопки.

## Interfaces и Review Focus
Create integrations/anytoolai/{client,contracts}.py: exchange(code, verifier), introspect(token), строгие DTO и safe errors. Timeout 2s, verified TLS, no redirects; exchange никогда автоматически не повторять. В первой реализации introspect также без transport retry; следующий запрос пользователя проверяет заново, Retry-After сохраняется.

Create auth/portal_service.py, storage/portal_identity.py, api/portal_auth.py. POST /v1/auth/portal/start → authorizeUrl; POST /v1/auth/portal/exchange с code/state → SessionResource + cookie; GET /v1/auth/config → guestEnabled; существующие session/logout/me сохраняют назначение с обновлённым DTO без обязательного email/emailVerified. Start/exchange защищены bootstrap Origin/CSRF. Callback /auth/portal/callback получает fragment, сразу очищает его до аналитики, передаёт code/state своему backend. Verifier хранится сервером.

LoginAttempt: digest state/browser handle, защищённый verifier, срок 10 минут, разрешённая локальная цель возврата, generation и pending/exchanging/consumed/failed. Новый вход заменяет прежнюю попытку browser handle. Однократный захват в транзакции → exchange/introspect вне транзакции → проверка generation/отзыва → запись сессии. Потеря ответа требует нового входа. Поздний callback не отменяет logout.

Проверить подмену/повтор state, разные браузеры, parallel exchange, неверные DTO, P rollback, outage/revoke, late replies, old guest cookie и чужой claim. Оплата/manifest/access snapshots/списание не входят в DEV-1019.

## Task 1: Контрактный клиент
Create backend/src/fitcheck_backend/integrations/anytoolai/{__init__,contracts,client}.py; test backend/tests/auth/test_portal_client.py. Modify config.py и api/runtime.py, зависимости только по необходимости.
- [ ] RED: wrong schema/UUID/scope, 401/403/429/503/timeout, exchange ровно один раз.
- [ ] Реализовать узкий интерфейс, production HTTPS/settings validation, safe errors; GREEN.
Final command из backend: `uv run pytest tests/auth/test_portal_client.py -q`. Expected: неверный ответ никогда не становится identity. Затем scoped local commit, без push.

## Task 2: Identity, login attempts и storage
Depends Task 1. Create storage/portal_identity.py, auth/{portal_service,portal_secrets}.py и Alembic revision после фактического head. Modify storage/identity.py. Test backend/tests/integration/test_portal_login_storage.py.
- [ ] RED: unique scoped UUID, параллельная первая регистрация, replay, browser binding, generation после logout и монотонный P.
- [ ] Реализовать модели и token encryption; локальные users допускают legacy credentials, portal users их не требуют. Сохранить Owner и историю. Миграция не присваивает legacy данные по email.
- [ ] Cleanup истёкших attempts/credentials ограниченными batch; policy floor сохраняется. Проверить неверный encryption key, без секретов в ошибках.
Final command из backend: `uv run pytest tests/integration/test_portal_login_storage.py -m integration -q`. Expected: один эффект при конкуренции и отсутствие P rollback. Local commit после GREEN.

## Task 3: API и проверка доступа
Depends Tasks 1–2. Create api/portal_auth.py; modify api/{app,auth,dependencies,runtime}.py, auth/{types,service,access}.py, contracts/{resources,operations}.py. Test backend/tests/integration/test_portal_auth_http.py.
- [ ] RED: profile/history/jobs/results/replay требуют Portal identity; окончательный 401 отличим от 503, вложенные dependencies делают один introspect.
- [ ] Добавить start/exchange/config, session/logout/me; cookie выдавать после exchange + introspect + проверки P/deadlines. Локальный logout доступен при outage Portal с CSRF и проверкой локальной сессии.
- [ ] Убрать runtime-парольные вход/регистрацию/verification/reset. Удаление данных FitCheck больше не требует собственного пароля: CSRF, явное подтверждение и свежая Portal identity; аккаунт Portal не удаляется.
- [ ] Перед локальным commit новых бизнес-операций повторно проверить локальную session generation/owner/floor. Мгновенную отмену уже выполняющегося запроса при удалённом отзыве не обещать.
Final command из backend: `uv run pytest tests/integration/test_portal_auth_http.py -m integration -q`. Expected: legacy auth закрыт, чужая identity не получает данные. Local commit после GREEN.

## Task 4: Frontend и callback
Depends Task 3. Create app/auth/portal/callback/page.tsx, components/web/portal-callback.tsx и test, lib/web/portal-auth.ts. Modify components/web/{website-app,auth-screen,server-account}.tsx, lib/web/{api,types,server,server-contracts}.ts, lib/backend/relay.ts; убрать собственные password/reset/verify UI и согласовать i18n. Перед кодом читать релевантные docs установленного Next.js.
- [ ] RED: fragment удалён до аналитики, replay/foreign state отвергнуты, внешний return URL запрещён, late responses после logout не меняют user.
- [ ] Состояния anonymous/authorizing/authenticated/reauth-required/unavailable; имя не вычисляется из отсутствующего email. Секреты не помещаются в storage.
- [ ] Сохранить generation guards и owner-bound recovery с прежним idempotency key. Между вкладками передавать только событие смены сессии. Relay пропускает новую attempt-cookie только по точному allowlist.
Final command из корня: `pnpm exec vitest run components/web/portal-callback.test.tsx lib/web/server.test.ts lib/backend/relay.test.ts`. Expected: корректная смена сессии и безопасный callback. Local commit после GREEN.

## Task 5: Guest mode, claim и аналитика
Depends Tasks 3–4. Modify api/{guests,jobs}.py, guests/claim.py, metrics/{identity,lifecycle}.py; frontend app/page.tsx, components/web/{website-app,demo-analysis}.tsx и lib/metrics/identity-proof.ts. Test backend/tests/integration/test_portal_guest_claim.py и components/web/portal-entry.test.tsx.
- [ ] RED: оба значения FITCHECK_GUEST_ENABLED, old guest cookie при false, никакого guest fallback после 503.
- [ ] Единый backend guestEnabled строит UI и admission; отдельного независимо настраиваемого frontend-флага нет. Уже принятые гостевые задания обслуживаются по существующим правилам; новые при false запрещены.
- [ ] Claim использует verified portal identity и существующие atomic transfer/locks/receipt. Проверить своё демо, чужую cookie, повтор и конкурентный claim двух аккаунтов.
- [ ] Первоначальный entry variant фиксируется до redirect и сохраняется через retry. Сопоставить определения событий с DEV-1056/Scope, расширить серверный visitor proof на новые auth-пути; не записывать PII/токены.
Final checks: из backend `uv run pytest tests/integration/test_portal_guest_claim.py -m integration -q`; из корня `pnpm exec vitest run components/web/portal-entry.test.tsx`. Expected: два режима, безопасный claim, неизменный initial variant. Local commit после GREEN.

## Task 6: Контракты, E2E и cutover
Depends Tasks 1–5, реальная приёмка также DEV-1022. Modify contracts/fitcheck.openapi.json, lib/backend/generated/schema.ts, backend/README.md, .env.example и ADR-001: внешняя identity при самостоятельном backend. Create docs/integrations/anytoolai-auth.md; E2E-файл portal-auth.spec.ts разместить по фактическому testDir из playwright.config.ts. Test Portal double не выдавать за реальную интеграцию.
- [ ] Обновить генерацию и проверить drift. Проверить indirect callers email/password DTO, account deletion, imports и history.
- [ ] E2E: guest → Portal → claim → анализ → история; login-first; два устройства/аккаунта; outage/recovery; expiry/revoke; parallel tabs; потеря ответа exchange и анализа без двойного выполнения.
- [ ] Проверить реальные HTTPS callback, CORS, cookie flags, callback CSP/no-referrer/no-store и отсутствие секретов в логах/URL/storage. Нет доступа к окружению — указать конкретный пропуск.
- [ ] Cutover: backup → совместимая миграция → согласованный API/web rollout → завершение legacy sessions → smoke. Без reset базы, переноса старых аккаунтов и открытия legacy login как fallback. При несовместимом откате maintenance + forward fix, не уничтожать portal identities.
Final checks из backend: `uv run pytest -m 'not integration' -q`; `uv run pytest -m integration -q` с disposable PostgreSQL; `uv run python scripts/export_openapi.py --check`. Из корня: `pnpm backend:types:check`, `pnpm test`, `pnpm typecheck`, `pnpm lint`, `pnpm build:web`, `pnpm test:e2e`. Expected: проверки проходят, оба browser journey подтверждены; пропуски перечислены. Scoped local commit после проверок.
После DEV-1090 повторить межсервисный вход и отзыв. Изменение его внутренней cookie не должно потребовать модификации FitCheck; изменение wire-контракта требует согласованной версии.

## Порядок и готовность
1 → 2 → 3 → 4 → 5 → 6; shared storage/runtime/contracts меняются последовательно. Требования DEV-1019 покрываются Task 2–3 (identity/session), Task 4 (вход/выход), Task 5 (guest/claim/analytics), Task 6 (приёмка/документация). Публичные продажи, оплата и остаток полностью принимаются отдельно в DEV-1067. Push/PR/merge/deploy этим планом не разрешены.

Когда пользователь запросит реализацию, загрузить system-design-execute перед изменениями. system-design-verify после каждого push применяется только при отдельно разрешённом GitHub correction loop.
