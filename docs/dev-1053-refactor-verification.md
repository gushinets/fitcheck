# DEV-1053: проверка целевого рефакторинга PR #46

Этот отчёт фиксирует первоначальный архитектурный рефакторинг на `85970a7`. Актуальные версии контрактов, правила публикации и порядок выпуска после последующих исправлений описаны в [протоколе аудита](analysis-english-audit.md) и [runbook](../ops/RUNBOOK.md#dev-1053-граница-совместимости-данных-и-очереди).

База сравнения этого рефакторинга — `5e4e35781610c92f0b03ee60b3c9e69a22c4c887`; merge base всего PR с main — `3d6a590b2238e75bdbbf3b4598aec8e276bf1d11`. Работа выполнена в DEV-1053 для существующего [PR #46](https://github.com/gushinets/fitcheck/pull/46). Новых веток, PR, задач, моделей, зависимостей, миграций, публичных полей или статусов не добавлено. Merge/approve/force push не выполнялись.

## Решение и ответственность

Генератор формирует прежний отчёт и Fit Score. Существующий независимый аудитор классифицирует требования из оригинальной вакансии, проверяет полноту и смысл всех частей отчёта. Backend и TypeScript проверяют структурированные факты и арифметические инварианты. Отдельного предварительного извлечения нет. [Описание протокола](analysis-english-audit.md) содержит поля доказательств, повторы и ограничения.

Из production-пути удалены определение языка по ближайшему слову, словари целей/модификаторов, наследование между строками/предложениями, классификация заголовков, отрицаний и обязательности регулярными выражениями. `_source_level_index`, `_contextual_preferences`, `_preference_continuation`, `_heading_role`, `_clause_boundaries`, `_clause_span`, `LEVEL_PREFIX_WORDS`, `LEVEL_SUFFIX_WORDS`, `LANGUAGE_PREDICATES`, `OPTIONAL_ROLE`, `NOT_REQUIRED` и TS-аналоги больше не принимают решений. Эвристики не перенесены в другой production-модуль. Legacy/offline `english.py` и `english.ts` сохранены без изменения; аудируемый путь их не вызывает.

Сохранены JSON/type/bounds/CEFR validation, явные существующие пути и точные цитаты, полный CEFR-токен в цитате и оригинальном вхождении, обязательные связи доказательств, исключение B2 внутри B2B, дубликаты, reportIndex-биекция, согласованность important, unknown-поля, GO/fitCondition, числовое сравнение уровня независимо от strengths. TS дополнен структурной проверкой непроверенных требований и поддержки условия, уже имеющейся в backend. Пустое извлечение не создаёт числового минимума. Максимум обязательных уровней имеет приоритет над предпочтительными. Ни формула Fit Score, ни порог GO, ни фиксированные веса не изменены.

Внутренние `taskSource` и `languageContext` теперь обязательны даже для inline-цитаты: пропущенную связь нельзя восстановить без семантического предположения. Имена полей сохранены. Версии промптов v5, внутреннего аудита v2; публичный OpenAPI прежний. Проверено отклонение v4/v1 frozen envelopes до HTTP и чтение v4 истории. Перед выпуском завершить старую очередь её старым worker, затем согласованно обновить API/worker; [runbook](../backend/README.md#dev-1053-profilereadiness-and-release-compatibility).

## Критерии DEV-1053

| Критерий | Результат и доказательство |
| --- | --- |
| Единая валидация формы/сервера: специализация, ≥3 различных навыка, ставка >0 | Пройдены profile/contracts/form/API/queue тесты и E2E минимального профиля. Новые поля не добавлены. |
| Пропуски опыта, английского и формата остаются неизвестными | Пройдены roundtrip/storage/import и RU/EN demo/account E2E; значения не заменяются на 0/Basic/remote. |
| Нет штрафа и предупреждения без соответствующего требования | Пройдены подготовленные ответы в Python/TS: пустой inventory сохраняет score/breakdown, не создаёт English strength или предупреждение. Семантическое качество реальной модели не измерялось. |
| Конкретные непроверенные требования и «Подходит, если…» | Пройдены coverage/importance/duplicate/GO/retry тесты, неизвестные поля одновременно, локализация аудитора и E2E. |
| Обязательный B2: пропуск → неопределённость; A2 → mismatch; C1 → match | Пройдены матрицы CEFR, числовые противоречия без English strength, unknown-профиль/условие и prepared protocol Python/TS. Языковая принадлежность/обязательность — проверяемый аудит модели. |
| Старые профили/история, сохранение исправленного черновика, демо/аккаунт RU/EN | Пройдены legacy payload/import/queue тесты и все 9 обычных E2E. |
| Сохранение модели Fit Score | Нет новых весов/формул/порогов; проверены сохранение оценок на корректных prepared audits и прежние валютные/конкурентные сценарии. |

## Проверки

Все локальные прогоны использовали `FITCHECK_RUN_LIVE_EVAL=0`; провайдеры в unit/integration/E2E подменены. Для PostgreSQL создан отдельный временный postgres:17 с синтетическими credentials; пользовательские контейнеры не изменялись.

| Проверка | Результат |
| --- | --- |
| Backend non-integration, включая wheel packaging | Финальный полный прогон: 2245 passed, 2 skipped. |
| Frontend Vitest | 2581 passed, 4 skipped, 60 test files passed. |
| PostgreSQL integration | 459 passed, 3 skipped. |
| Playwright E2E | 9 passed, 2 existing headed-visibility tests не запускались. |
| Целевые analysis/storage/jobs после последней миграции fixtures | 1609 passed, 1 live skipped. |
| Новый общий корпус | 211 контрактных strength + 211 числовых проверок + 456 prepared protocol cases в каждой реализации; Python дополнительно проверяет SHA256 исходных 201 сценария. |
| Семантические fixtures | Все 456 reference cases прошли проверку схемы/источников и self-agreement оценщика; семантически неверные исторические candidates проверяются как evaluation negatives. Это не результат живой LLM. |
| Производительность | 2 Python + 2 TS killable-subprocess теста, включая 7 stress inputs, лимит 5 секунд не повышался. Legacy parser и новый source/token gate. |
| TypeScript typecheck, ESLint, production build | Passed. |
| OpenAPI, generated backend TS, DB schema drift | Passed; публичные артефакты и БД не изменились. |
| Совместимость и бюджет | v4 история читается; v4 prompt/audit и v1 audit-schema envelopes дают 0 calls. Recovery, shared call cap/deadline и ledger accounting прошли при прежних лимитах. |
| Собственное ревью diff | Выполнено; найдено и исправлено сохранение generation correction для legacy TS transport. Также устранено превышение консервативного резерва при recovery сокращением повторяющихся инструкций, без увеличения бюджетов. |

Команды: `uv run --directory backend pytest -m 'not integration' -q`; аналогично `-m integration` с отдельной `FITCHECK_TEST_DATABASE_URL`; `pnpm test`, `pnpm typecheck`, `pnpm lint`, `pnpm build`, `pnpm test:e2e`; `pnpm backend:types:check`; `python scripts/export_openapi.py --check`; `python -m fitcheck_backend.storage.migrate check`. Node 22. E2E работает с локальной тестовой БД и loopback fake backend, не с настоящей моделью.

Не запускались платные canary/live evaluation (нет отдельного разрешения): backend analysis canary, два интеграционных live canary, прежние frontend live suites и новый English extraction live suite. Один unit и один integration Windows mutex сценарий неприменимы на macOS; CI Windows сохраняет их покрытие. Два обычных E2E visibility требуют отдельного headed-конфига с настоящим переключением вкладок; их существующий skip не изменялся. Ни один программный регрессионный сценарий не скрыт skip/xfail.

## Корпус и миграция тестов

Все 201 исходный `id/profile/job/audit/accepted` сохранены без изменения значений JSON; canonical SHA256 `01960f2c6fac84098483502ba0c339cb02cc15ba90ec77179285fd7395ef1d7c`. Добавлены 10 примеров из запроса — всего 211. Старое `accepted` остаётся исторической семантической меткой; `contractExpected` отдельно фиксирует новую детерминированную границу. Это различие явно обозначено, а не переименовано в якобы исправленную модель.

A — технические schema/source/math/coverage тесты. B — исполнение нормального протокола с явно размеченным корректным аудитом (455 успехов по 2 calls, 1 объявленная неполнота → invalid_output после 3 calls). C — fixtures смысловой классификации и opt-in evaluation существующего аудитора. C отдельно проверяет соответствие уровня/роли/полноты/ссылок эталонной разметке; живую точность не подменяет self-agreement.

Из прежнего `backend/tests/analysis/test_english_audit.py` сохранены все 245 параметризованных source cases из 35 функций: оригинальные profile/job patches, параметры, provider replies и prepared generation protocol. Они доступны в `english-audit-evaluation-legacy.json`, получают отдельный эталон и участвуют в B и C. Шесть прежних schema-only cases (пять source-path и один missing-proof) без текста вакансии сохранены как A. Технические числа/цитаты/пределы не заменены модельными тестами. Старые семантические провокации вида «буквальная цитата про German A2 как English» больше не являются требованием отклонить ответ программным NLP; оценщик должен отличать их от правильной разметки.

| Исходная функция (имена сохранены в origin) | Source cases | Назначение после переноса |
| --- | ---: | --- |
| `test_a_cefr_fragment_alone_is_not_evidence` | 1 | A: источники/полные токены/связи; B/C: исходные source cases и отдельная разметка. |
| `test_ambiguous_audit_cannot_omit_an_explicit_english_requirement` | 4 | C: языковая принадлежность, роль или видимый смысл; B: тот же источник с размеченным аудитом. |
| `test_bare_cefr_quote_cannot_borrow_english_subject_from_other_sources` | 1 | C: языковая принадлежность, роль или видимый смысл; B: тот же источник с размеченным аудитом. |
| `test_cefr_ownership_uses_original_source_outside_quote` | 7 | C: языковая принадлежность, роль или видимый смысл; B: тот же источник с размеченным аудитом. |
| `test_complete_cefr_skill_is_published_despite_a_fragment_in_title` | 1 | A: источники/полные токены/связи; B/C: исходные source cases и отдельная разметка. |
| `test_corrected_audit_can_publish_the_original_matching_report` | 2 | C: исходные ошибочные semantic replies; A/B: bounded correction с технической ошибкой, accounting и failure. |
| `test_empty_extraction_cannot_publish_english_and_does_not_change_score` | 3 | A: числа/unknown/полнота; B: публикация prepared audit; C: исходные формулировки. |
| `test_english_admission_combines_with_unknown_optional_requirement_audit` | 1 | A: числа/unknown/полнота; B: публикация prepared audit; C: исходные формулировки. |
| `test_english_comparison_audits_breakdown_and_visible_result_without_strength` | 2 | A: числа/unknown/полнота; B: публикация prepared audit; C: исходные формулировки. |
| `test_english_comparison_cannot_be_bypassed_by_omitting_strength` | 4 | A: числа/unknown/полнота; B: публикация prepared audit; C: исходные формулировки. |
| `test_english_comparison_requires_visible_explanation_without_strength` | 2 | C: языковая принадлежность, роль или видимый смысл; B: тот же источник с размеченным аудитом. |
| `test_explicit_english_subject_evidence_from_each_source` | 18 | C: языковая принадлежность, роль или видимый смысл; B: тот же источник с размеченным аудитом. |
| `test_false_foreign_link_recovers_to_actual_english_mismatch` | 1 | C: исходные ошибочные semantic replies; A/B: bounded correction с технической ошибкой, accounting и failure. |
| `test_fragment_sources_do_not_hide_complete_cefr_evidence` | 3 | A: источники/полные токены/связи; B/C: исходные source cases и отдельная разметка. |
| `test_invalid_extraction_never_admits_an_english_strength` | 4 | A: числа/unknown/полнота; B: публикация prepared audit; C: исходные формулировки. |
| `test_linked_citations_can_share_a_source_without_a_single_combined_quote` | 1 | A: источники/полные токены/связи; B/C: исходные source cases и отдельная разметка. |
| `test_linked_context_cannot_override_an_explicit_foreign_cefr_subject` | 34 | C: языковая принадлежность, роль или видимый смысл; B: тот же источник с размеченным аудитом. |
| `test_linked_english_citations_across_task_sources` | 24 | C: языковая принадлежность, роль или видимый смысл; B: тот же источник с размеченным аудитом. |
| `test_linked_english_citations_require_exact_field_bound_evidence` | 9 | A: источники/полные токены/связи; B/C: исходные source cases и отдельная разметка. |
| `test_linked_english_requirement_is_not_a_customers_language` | 6 | C: языковая принадлежность, роль или видимый смысл; B: тот же источник с размеченным аудитом. |
| `test_linked_paper_quote_does_not_establish_a_contextual_english_role` | 4 | C: языковая принадлежность, роль или видимый смысл; B: тот же источник с размеченным аудитом. |
| `test_linked_preference_does_not_make_a_bare_skill_mandatory` | 3 | C: языковая принадлежность, роль или видимый смысл; B: тот же источник с размеченным аудитом. |
| `test_negated_english_skill_is_not_a_mandatory_floor` | 1 | C: языковая принадлежность, роль или видимый смысл; B: тот же источник с размеченным аудитом. |
| `test_nonrequirements_do_not_create_a_conflict_or_change_the_score` | 3 | C: языковая принадлежность, роль или видимый смысл; B: тот же источник с размеченным аудитом. |
| `test_other_language_or_paper_preference_cannot_weaken_english_minimum` | 2 | C: языковая принадлежность, роль или видимый смысл; B: тот же источник с размеченным аудитом. |
| `test_other_language_quote_cannot_confirm_english` | 4 | C: языковая принадлежность, роль или видимый смысл; B: тот же источник с размеченным аудитом. |
| `test_preference_context_is_scoped_to_its_own_grade` | 5 | C: языковая принадлежность, роль или видимый смысл; B: тот же источник с размеченным аудитом. |
| `test_preferences_cannot_weaken_other_mandatory_evidence` | 4 | C: языковая принадлежность, роль или видимый смысл; B: тот же источник с размеченным аудитом. |
| `test_preferred_entry_cannot_hide_a_contradictory_mandatory_english_minimum` | 8 | C: языковая принадлежность, роль или видимый смысл; B: тот же источник с размеченным аудитом. |
| `test_preferred_higher_minimum_does_not_override_required_b2` | 44 | C: языковая принадлежность, роль или видимый смысл; B: тот же источник с размеченным аудитом. |
| `test_repeated_conflicting_audit_fails_without_regenerating_the_report` | 6 | C: исходные ошибочные semantic replies; A/B: bounded correction с технической ошибкой, accounting и failure. |
| `test_repeated_empty_extraction_fails_closed` | 2 | C: исходные ошибочные semantic replies; A/B: bounded correction с технической ошибкой, accounting и failure. |
| `test_source_cefr_occurrences_are_complete_and_unambiguous` | 7 | C: языковая принадлежность, роль или видимый смысл; B: тот же источник с размеченным аудитом. |
| `test_source_context_accepts_shared_and_independent_english_requirements` | 9 | C: языковая принадлежность, роль или видимый смысл; B: тот же источник с размеченным аудитом. |
| `test_structured_audit_controls_publication_without_grammar_parsing` | 15 | C: языковая принадлежность, роль или видимый смысл; B: тот же источник с размеченным аудитом. |

Аналогичные TS semantic assertions перенесены в тот же общий корпус; ранги, source/schema, B2B, unknown, reportIndex, повторы и legacy transports проверяются в TS A/B. Generic competition/condition/worker mocks обновлены явным empty inventory для вакансий без CEFR. Требования английского в optional-profile mocks имеют отдельный подготовленный inventory со ссылками. Integration audit-correction больше не ожидает, что код понимает немецкий: провоцирует выдуманную цитату; исходные ложные связи сохранены в C.

## Вызовы и ограничения

До/после: обычный успех **2 → 2**; audit-only correction — 3; generation correction — обычно 4. Комбинации ограничены прежними policy/retry/deadline и общим cap 8 физических вызовов с транспортными повторами. Ledger сохраняет operationId/назначение/порядковый номер/расходы. Нельзя считать каждый негативный semantic fixture основанием для дополнительного обязательного запроса.

Подтверждённые программные дефекты в итоговом diff не остались. Согласованный, но семантически неверный ответ аудитора всё ещё может пройти проверку истинности цитат и чисел: provenance не доказывает понимания текста. Это ограничение модели, для него сохранены evaluation negatives. Реальная точность извлечения, полнота свободного текста и влияние на Fit Score не измерялись без платных вызовов. Обязательные evidence links могут занять больше output tokens; caps прежние, неполный JSON/аудит не публикуется. Некоторые неоднозначные эталоны обозначены complete=false и требуют отказа после ограниченного повтора, без нового публичного статуса.

## Статистика production-кода

Сравнение с 5e4e3578, только 13 изменённых production-файлов (новый audit-schema включён; тесты, evaluation и fixtures исключены). Физические строки включают промпты, комментарии и пустые строки; дополнительно приведены байты, чтобы перенос строк не выдавать за упрощение алгоритма.

| Область | До | После |
| --- | ---: | ---: |
| Python english_audit.py, строки | 349 | 104 |
| TypeScript english-audit.ts, строки | 311 | 93 |
| Два основных audit-модуля, строки | 660 | 197 |
| Все затронутые production-файлы, строки | 1434 | 1023 |
| Все затронутые production-файлы, UTF-8 bytes | 107045 | 72925 |

Итого: −411 строк (−28,7%), −34120 bytes (−31,9%). Рост fixtures/evaluation обусловлен сохранением исходных примеров и отдельной разметкой, а не переносом production-эвристик.

## Полный список изменённых файлов

- [backend/README.md](../backend/README.md)
- [backend/src/fitcheck_backend/analysis/english_audit.py](../backend/src/fitcheck_backend/analysis/english_audit.py)
- [backend/src/fitcheck_backend/analysis/executor.py](../backend/src/fitcheck_backend/analysis/executor.py)
- [backend/src/fitcheck_backend/analysis/grounding.py](../backend/src/fitcheck_backend/analysis/grounding.py)
- [backend/src/fitcheck_backend/analysis/prompt.py](../backend/src/fitcheck_backend/analysis/prompt.py)
- [backend/src/fitcheck_backend/analysis/schemas.py](../backend/src/fitcheck_backend/analysis/schemas.py)
- [backend/src/fitcheck_backend/llm/policy.py](../backend/src/fitcheck_backend/llm/policy.py)
- [backend/tests/analysis/test_analysis_executor.py](../backend/tests/analysis/test_analysis_executor.py)
- [backend/tests/analysis/test_competition.py](../backend/tests/analysis/test_competition.py)
- [backend/tests/analysis/test_english_audit.py](../backend/tests/analysis/test_english_audit.py)
- [backend/tests/analysis/test_english_audit_regressions.py](../backend/tests/analysis/test_english_audit_regressions.py)
- [backend/tests/analysis/test_english_performance.py](../backend/tests/analysis/test_english_performance.py)
- [backend/tests/analysis/test_fit_condition.py](../backend/tests/analysis/test_fit_condition.py)
- [backend/tests/analysis/test_optional_profile.py](../backend/tests/analysis/test_optional_profile.py)
- [backend/tests/analysis_audit_fixtures.py](../backend/tests/analysis_audit_fixtures.py)
- [backend/tests/integration/test_analysis_service.py](../backend/tests/integration/test_analysis_service.py)
- [backend/tests/integration/test_competition_pipeline.py](../backend/tests/integration/test_competition_pipeline.py)
- [backend/tests/integration/test_guest_job_recovery.py](../backend/tests/integration/test_guest_job_recovery.py)
- [backend/tests/integration/test_job_execution.py](../backend/tests/integration/test_job_execution.py)
- [backend/tests/integration/test_job_publication.py](../backend/tests/integration/test_job_publication.py)
- [backend/tests/integration/test_jobs_http.py](../backend/tests/integration/test_jobs_http.py)
- [backend/tests/integration/test_worker_recovery.py](../backend/tests/integration/test_worker_recovery.py)
- [backend/tests/jobs/test_execution.py](../backend/tests/jobs/test_execution.py)
- [backend/tests/test_storage_payloads.py](../backend/tests/test_storage_payloads.py)
- [docs/analysis-english-audit.md](../docs/analysis-english-audit.md)
- [docs/dev-1053-refactor-verification.md](../docs/dev-1053-refactor-verification.md)
- [lib/analysis/__eval__/english-audit.ts](../lib/analysis/__eval__/english-audit.ts)
- [lib/analysis/audit-schema.ts](../lib/analysis/audit-schema.ts)
- [lib/analysis/english-audit-regressions.test.ts](../lib/analysis/english-audit-regressions.test.ts)
- [lib/analysis/english-audit.live.test.ts](../lib/analysis/english-audit.live.test.ts)
- [lib/analysis/english-audit.test.ts](../lib/analysis/english-audit.test.ts)
- [lib/analysis/english-audit.ts](../lib/analysis/english-audit.ts)
- [lib/analysis/english-evaluation.test.ts](../lib/analysis/english-evaluation.test.ts)
- [lib/analysis/english-performance.test.ts](../lib/analysis/english-performance.test.ts)
- [lib/analysis/grounding.ts](../lib/analysis/grounding.ts)
- [lib/analysis/normalize.ts](../lib/analysis/normalize.ts)
- [lib/analysis/openai.test.ts](../lib/analysis/openai.test.ts)
- [lib/analysis/openai.ts](../lib/analysis/openai.ts)
- [lib/analysis/prompt.ts](../lib/analysis/prompt.ts)
- [lib/analysis/service.ts](../lib/analysis/service.ts)
- [test-fixtures/english-audit-evaluation-legacy.json](../test-fixtures/english-audit-evaluation-legacy.json)
- [test-fixtures/english-audit-regressions.json](../test-fixtures/english-audit-regressions.json)
