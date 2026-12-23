---
name: kotlin-spring-boot
description: >
  Conventions and pitfalls for Kotlin + Spring Boot 4 backends (Gradle Kotlin DSL, JPA/Hibernate
  7, Kotest). Use when writing, reviewing, refactoring, or debugging Kotlin code in a Spring
  Boot project: DI, conditional beans, @ConfigurationProperties, Jackson, JPA entities,
  repositories, fetch joins, @Transactional, optimistic locking, retries, @Cacheable, Redis
  cache, REST controllers, WebFlux and Spring Cloud Gateway filters, validation and
  ProblemDetail, @Scheduled jobs, @Async and virtual threads, coroutines, Spring Security,
  webhook signatures, RestClient, HTTP streaming, Spring Modulith, Kafka, outbox, Debezium,
  Actuator, metrics, tracing, graceful shutdown, tests (Kotest, MockK, @WebMvcTest,
  @DataJpaTest, Testcontainers), Gradle, managed versions and CVEs, compiler plugins. Also use
  when a Spring feature silently does nothing in Kotlin (transaction not rolling back,
  validation ignored, default argument ignored, proxy not applied, jobs not running in
  parallel). Not for Android or Kotlin Multiplatform.
---

# Kotlin + Spring Boot

Spring Boot is documented Java-first. Most agent mistakes in Kotlin projects come from applying Java
advice literally (Lombok, records, checked-exception assumptions) or from Kotlin defaults that
interact badly with Spring (final classes, annotation targets, default arguments, data classes).
This skill lists those interactions. Read the matching reference file before editing that area.
Language-level Kotlin (null safety and platform types, data classes, `when`, collections, numbers,
exceptions and `runCatching`) is in the kotlin-style skill; use both together.

## Target versions

Verified 2026-12-23 on Spring Boot 4.2.1 (Framework 7.1.1, Security 7.2.1), Kotlin Gradle plugin
2.5.0, Gradle 9.9.4, JDK 25 on macOS (servlet runs on Tomcat 11.0.30). Version-bound statements in this
skill and its references are tagged `(Boot 4.2)` or similar; each reference names what was not re-run on
4.2.1, and a statement still tagged with an older version (`Boot 4.1.1`, `Framework 7.0.9`,
`Security 7.1`) was not re-run on 4.2. When the project upgrades, re-check the tagged statements first.

| Component | Baseline | Notes |
|---|---|---|
| Spring Boot | 4.2.x, at least 4.2.1 | Spring Framework 7.1, Spring Security 7.2, Hibernate 7.4 (7.4.18), Jackson 3.1, JUnit 6.1 (4.2.1 BOM). `(Boot 4.2)` marks what changed from 4.1 |
| Kotlin | 2.2+ (Boot minimum), 2.5.x in use | BOM default 2.4.21; libraries must end up aligned with the Kotlin plugin, and under the dependency-management plugin `kotlin.version` must not be pinned below it (see gradle-build) |
| Build | Gradle Kotlin DSL, multi-module | Gradle 9.9.4 or later (9.9.3 has published advisories) |
| Tests | Kotest 6 + MockK, SpringMockK 5 | Run with Kotest 6.3.0, MockK 1.14.13, SpringMockK 5.0.1 on the JUnit 6.1 platform |
| Spring Modulith | 2.2.x | Not Boot-managed; 2.2.0 BOM run on Boot 4.2.0 and 4.2.1 (2.1.x pairs with Boot 4.1). Only [modulith](reference/modulith.md) depends on it |
| Spring Kafka | 4.2.x | Boot-managed (4.2.1 with kafka-clients 4.4.0 in the 4.2.1 BOM); used in [messaging-outbox](reference/messaging-outbox.md) |
| Testcontainers | 2.x | Boot-managed (2.0.5 in 4.2.1, unchanged from 4.1.1); used in [testing](reference/testing.md) |
| Spring Cloud (gateway projects) | 2026.0.x, at least 2026.0.1 (Gateway Server WebFlux 5.1.1) | Only [webflux-gateway](reference/webflux-gateway.md) depends on it (verified 2026-12-23, with Spring Security 7.2.1) |

The project's own build files win over this table. Read `build.gradle.kts`, `settings.gradle.kts`,
`gradle/libs.versions.toml` (if present), and the root `AGENTS.md`/`CLAUDE.md` before changing
anything version- or convention-related.

### Choosing a version

Before adding, raising or keeping a version, check the **resolved** version against published advisories:

- **Read the publisher's list, not only a scanner.** OSV and the GitHub advisory database had no record of
  the 24 spring.io advisories of 2026-12-17 that cover the Boot 4.2.0 generation, and the 4.2.1 release
  notes do not mention a CVE. Sources: `https://spring.io/security` (its page and feed show only the
  latest entries) and `gh api --paginate repos/<owner>/<repo>/security-advisories` for other libraries.
- **Boot 4.2.0 with Spring Cloud 2026.0.0 has published advisories; use 4.2.1 and 2026.0.1.** Raise both:
  Boot 4.2.1 with Cloud 2026.0.0 still resolves Gateway 5.1.0. Conditions are in
  [security](reference/security.md) and [webflux-gateway](reference/webflux-gateway.md).
- **Boot 4.2.1 still manages Jackson 3.1.9 and 2.21.9**, which have advisories fixed in 3.1.10 and
  2.21.10; one covers untrusted JSON parsed from bytes, as Spring MVC and WebFlux do. How to raise them
  depends on how the BOM is imported ([gradle-build](reference/gradle-build.md#choosing-and-overriding-versions)).

## Workflow

1. **Read the project's existing patterns first.** Find one existing controller, service, entity and
   test in the same module and follow their style (naming, logger name, DTO mapping, test spec style).
   Consistency with the codebase beats this skill's defaults. That includes structure: if beans are
   registered with `@Bean` methods instead of stereotypes, or the domain model is separate from the
   JPA entities, follow it and read the matching conditional sections in the references.
2. **Open the relevant reference** from the table below before writing code in that area.
3. **Verify through Spring, not around it.** Proxy, transaction, binding, and injection behavior is
   invisible to plain unit tests. When you change wiring, prove it with a Spring-context test or by
   running the app (see Gotchas).
4. Build with `./gradlew build --console=plain` and read the Kotlin `w:` lines: they are the only
   complete list. Add `--warning-mode all` for Gradle deprecations, but do not count Kotlin warnings
   from it: Gradle then renders them as `Problem found: Kotlin compiler: <ID>` blocks and shows at
   most 15 per diagnostic, without a notice (Gradle 9.8.2, 9.9.3 and 9.9.4 with KGP 2.4.21 and 2.5.0; 9.7
   also stopped at 15). `build/reports/problems/problems-report.html` holds the same 15 per
   diagnostic and only a count for the rest. The mode may already be on through
   `org.gradle.warning.mode=all` in `gradle.properties` (or a convention plugin or init script that
   writes `org.gradle.warning.mode`) — check first, and treat "0 `w:` lines next to problem blocks"
   or "15 blocks of one diagnostic" as the mode, not as the count. `--warning-mode=summary` prints
   the `w:` lines on those versions (on Gradle 9.8.0 + KGP 2.4.10 it printed them nowhere, and with
   the mode set by a convention plugin or init script a build carrying 16 warnings reported 0; not
   re-run). A compile task that does not run prints no warnings: UP-TO-DATE, or FROM-CACHE after
   `clean` when `org.gradle.caching=true`. Force it with `--rerun-tasks`, `compileKotlin --rerun`, or
   `clean` with `--no-build-cache`. A module with compile errors prints no warnings at all unless
   `-Xreport-all-warnings` is set. Kotlin 2.5 also reports unused return values by default
   (`RETURN_VALUE_NOT_USED`; see the kotlin-style skill). The same applies to test evidence: with
   `org.gradle.caching=true`, `clean build` restores unchanged `test` tasks FROM-CACHE (Gradle 9.7.1,
   9.9.3 and 9.9.4), so only `--rerun-tasks` proves the tests ran now; check the `build/test-results`
   timestamps ("Malformed input" from `:test` is a locale problem: see
   [gradle-build](reference/gradle-build.md#build-behavior-and-verification)).

When **diagnosing** ("annotation does nothing", startup failure, wrong bean, binding error), gather
evidence before editing: the full `Caused by:` chain, the call site (does it cross a bean
boundary?), the build plugins of the module, and the effective configuration. Report the broken
mechanism, the concrete reason, the minimal fix, and how you verified it. Do not add `open`,
`@Lazy`, broader component scans, or nullable types just to make a symptom disappear.

## Always-on rules

- Constructor injection through the primary constructor. No `@Autowired` fields, no `lateinit var`
  for beans in production code.
- The `kotlin("plugin.spring")` plugin must be applied in every module that has Spring beans, and
  `kotlin("plugin.jpa")` in every module that has entities. Below Kotlin 2.3.20, the entity module also
  needs an explicit `allOpen` block for the JPA annotations.
- JPA entities are regular `class`es, never `data class`. DTOs, commands, events, and
  `@ConfigurationProperties` are `data class`es.
- No Lombok, no Java records in Kotlin sources.
- Use Kotlin nullability as the contract: `findByIdOrNull` instead of `Optional`, nullable return
  types instead of `Optional<T>`.
- Below Kotlin 2.4, put Bean Validation annotations on fields explicitly (`@field:NotBlank`)
  unless the build sets `-Xannotation-default-target=param-property`. On 2.4+ that is the default.
- Never return entities from controllers; map to response DTOs inside the transaction.

## Reference routing

| Task touches... | Read |
|---|---|
| Gradle plugins, compiler flags, bean injection, `@Bean` and conditional registration, `@ConfigurationProperties`, `@Value`, Jackson (Jackson 3 defaults, `use-jackson2-defaults`), logging, Spring Kotlin extensions | [reference/kotlin-spring-basics.md](reference/kotlin-spring-basics.md) |
| `@Entity`, `@Embeddable`, repositories, queries, N+1 and fetch joins, pagination, batch writes, `@Version`, a domain model separate from entities, schema changes | [reference/jpa-entities.md](reference/jpa-entities.md) |
| `@Transactional`, rollback, propagation, optimistic-lock retry, after-commit events, `@Retryable` | [reference/transactions.md](reference/transactions.md) |
| Spring Cache (`@Cacheable`/`@CacheEvict`/`@CachePut`), Redis cache serialization of Kotlin types, TTL, cache writes inside transactions | [reference/caching.md](reference/caching.md) |
| REST controllers, request validation, error responses (ProblemDetail), idempotent POST, pagination, API versioning | [reference/web-errors.md](reference/web-errors.md) |
| Choosing coroutines vs virtual threads, `suspend` controllers/schedulers, structured concurrency, cancellation, dispatchers, context propagation, `Flow` | [reference/coroutines.md](reference/coroutines.md) |
| Gradle multi-module structure, BOM import, advisories and raising a managed version, `api`/`implementation`, exclusions, Boot 4 starters vs bare libraries (Flyway, Liquibase), compiler options, build verification | [reference/gradle-build.md](reference/gradle-build.md) |
| Profiles and config sources, Actuator health/probes and custom endpoints, Micrometer metrics, observations/tracing, logging, graceful shutdown | [reference/config-observability.md](reference/config-observability.md) |
| Calling other services: `RestClient`, HTTP interface clients (`@ImportHttpServices`), `WebClient`, transports, timeouts, retries (including Apache HttpClient's own resend of 429/503), errors in 2xx bodies, consuming streams (SSE/NDJSON), client tests | [reference/http-clients.md](reference/http-clients.md) |
| WebFlux `WebFilter`s, Spring Cloud Gateway global/route filters and their order, `mono { }` filters, gateway defaults (property prefix, circuit-breaker timeout, forwarded headers), raw vs decoded paths, CORS on 401, reactive CSRF and JWT (multi-issuer, validators, JWK fetch), Redisson in filters, tests through the real gateway chain | [reference/webflux-gateway.md](reference/webflux-gateway.md) |
| Spring Security filter chains (Kotlin DSL), JWT resource server, authorities mapping, method security, webhook signature filters and responses, security tests | [reference/security.md](reference/security.md) |
| Spring Modulith: module packages in Kotlin (`@PackageInfo`), `verify()`, `@ApplicationModuleListener`, event publication registry, `@Externalized` events to Kafka | [reference/modulith.md](reference/modulith.md) |
| Kafka producers/consumers, `@KafkaListener`, error handlers and DLT, transactional outbox, Debezium CDC relays | [reference/messaging-outbox.md](reference/messaging-outbox.md) |
| `@Scheduled` jobs, `@Async` and executor beans, scheduler/executor changes under virtual threads, jobs on several instances | [reference/scheduling-executors.md](reference/scheduling-executors.md) |
| Writing or fixing tests: Kotest specs, MockK/`@MockkBean`, `@WebMvcTest`, `@DataJpaTest`, Testcontainers, time/concurrency in tests, Kafka test consumers, cached-context pausing | [reference/testing.md](reference/testing.md) |

## Gotchas

These are the Kotlin-specific failures that compile fine and pass unit tests.

- Agent forgets `kotlin("plugin.spring")` in a new module - Spring-annotated classes stay final, so
  class-based proxies for `@Transactional`/`@Cacheable`/`@Async`/`@Configuration` fail at startup,
  and any `final` member of an opened class is silently not advised.
- Agent registers a class without a stereotype through a `@Bean` method and annotates only its methods
  with `@Transactional`/`@Async`/`@Cacheable` - `plugin.spring` opens classes by class-level
  annotations only, so the class stays final and, with Boot's default class-based proxying, startup
  fails (`AopConfigException`) even when it implements an interface.
- Agent throws a Java-checked exception type (`IOException`, any `Exception` that is not a
  `RuntimeException`) from a `@Transactional` method - Kotlin has no checked exceptions, but Spring
  still commits on them. See [transactions](reference/transactions.md#rollback-rules).
- On Kotlin 2.2–2.3 (or older), agent writes `@NotBlank val name: String` in a request DTO - without
  `@field:` or the `param-property` flag the constraint lands on the constructor parameter only and
  `@Valid` ignores it. Kotlin 2.4+ applies it to the field as well.
- Agent gives a bean constructor parameter a default value (`clock: Clock = Clock.systemDefaultZone()`)
  - the default is used only when no bean of that type exists. If any `Clock` bean exists, it is
  injected instead, regardless of the default.
- Agent relies on the parameter name to pick among several beans of the same type - a `@Primary`
  bean wins over name matching. Use `@Qualifier`.
- Agent uses `data class` for an entity - generated `equals`/`hashCode`/`toString` touch lazy
  associations and change as fields mutate; `copy()` creates a detached twin with the same ID.
- Agent writes `private set` on an entity property - `plugin.jpa` (2.3.20+) or the `allOpen` block
  makes properties open,
  and open properties cannot have private setters. Use `protected set`.
- Agent writes `"\${app.url}"` wrongly as `"${app.url}"` in `@Value` - Kotlin string templates
  consume `$`. Escape it, or prefer `@ConfigurationProperties`.
- Agent adds `@Transactional` to a `suspend fun` in a JPA/JDBC project - the thread-bound
  transaction does not reliably cover the coroutine body (exactly how it fails depends on the
  classpath). Keep JPA service methods blocking.
- Agent sets compiler flags in a root-level `kotlin { }` block of a multi-module build - it
  configures only the root project; modules compile without the flags.
- Agent writes unit tests only for a wiring change - default-argument, qualifier, and proxy defects
  never appear in unit tests that construct the class directly.
- In a WebFlux/gateway filter, agent subscribes to `chain.filter(...)` twice (`switchIfEmpty`, a `catch`
  fallback) or wraps it in a pre-check's `withTimeout` - the remaining filters run twice, and slow
  backends get a 500 or an empty 200 ([webflux-gateway](reference/webflux-gateway.md)).
- Agent puts Apache HttpClient 5 on the classpath (directly or through a test library such as
  `wiremock-spring-boot`) of an app that POSTs through `RestClient` - Apache resends a request
  answered with 429 or 503 once, POST included, and a "503, then 200" retry test passes without
  `@Retryable` ([http-clients](reference/http-clients.md#always-start-from-the-boot-configured-builder)).
- Agent lets an `Error` out of a `@KafkaListener`, or retries with `includes(Exception::class.java)` and
  expects an `Error` to stop the retry - the consumer stops without reaching the error handler, and the
  retry policy matches the cause chain ([messaging-outbox](reference/messaging-outbox.md),
  [transactions](reference/transactions.md#optimistic-locking-and-retry)).
- Agent caches a Kotlin `data class` in Boot's default Redis cache, or switches to a JSON serializer
  without default typing and the Kotlin module - JDK serialization throws on every call while tests on
  the in-memory cache pass, and untyped JSON returns a `LinkedHashMap` that fails on the second call
  ([caching](reference/caching.md#json-values-for-kotlin-types)).
- Agent evicts or puts a cache entry through another bean from inside a `@Transactional` method -
  Boot's Redis cache applies it before the commit and keeps it on rollback, so an uncommitted value
  stays cached; add `transactionAware()`
  ([caching](reference/caching.md#cache-writes-and-transactions)).
- Agent adds a write method to a class annotated `@Transactional(readOnly = true)` without its own
  `@Transactional` - changed entities and most `save()` calls are lost without an error, and the statements
  that fail on PostgreSQL still write on H2 ([transactions](reference/transactions.md#boundaries)).
- Agent makes a `@KafkaListener` `suspend` and expects per-key order - the records of one poll run at the
  same time ([messaging-outbox](reference/messaging-outbox.md#consuming)).
- Agent enables Kotest's concurrent modes in a suite with Spring test transactions - since 6.3.0 tests can
  stay green while writes are committed; use `@Isolate` and keep the spec's own tests sequential
  ([testing](reference/testing.md)).
- Agent sets `extra["jackson-bom.version"]` while the BOM comes from `platform(...)` - the property is
  ignored without a warning and the old version stays
  ([gradle-build](reference/gradle-build.md#choosing-and-overriding-versions)).

## Maintaining this skill

When bumping the target versions: update the table and "Choosing a version" above (compare every managed
library with its published advisories), then grep this directory for version tags
(`Boot 4`, `Framework 7`, `Hibernate 7`, `Jackson 3`, `Kotlin 2.`, `2.4.21`, `2.5.0`, `Gradle 9`, `KGP`,
`Spring Cloud 2026`, `Gateway Server WebFlux`, `Security 7.`, `kotlinx-coroutines 1.`, `Modulith 2`,
`Spring Kafka 4`, `spring-kafka 4`, `kafka-clients 4`, `Spring Data JPA 4`, `Testcontainers 2`,
`Kotest 6`, `MockK 1.`, `SpringMockK`, `httpclient5`, `wiremock-spring-boot`, `jackson-databind 3`, `Data Redis 4`, `Lettuce`) and re-verify each
tagged statement against the official docs and by running it.
