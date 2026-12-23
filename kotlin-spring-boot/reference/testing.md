# Testing Kotlin + Spring Boot

Kotest 6 + MockK on the JUnit Platform, Spring Boot 4 test slices, Testcontainers 2. Class locations
were checked in the Boot 4.2.1 jars, and the snippets compiled and ran with Boot 4.2.1, Kotlin 2.5.0,
Kotest 6.3.0, MockK 1.14.13, SpringMockK 5.0.1 and Testcontainers 2.0.5 (Testcontainers compile only).
Statements that name 4.2.1 or Kotest 6.3.0 were run there; an older tag means not re-run.

Contents: [Choose the smallest test that would have failed](#choose-the-smallest-test-that-would-have-failed) ·
[Dependencies (Gradle Kotlin DSL)](#dependencies-gradle-kotlin-dsl) ·
[Kotest specs with Spring](#kotest-specs-with-spring) · [Wiring smoke test](#wiring-smoke-test) ·
[MockK](#mockk) · [Web layer (`@WebMvcTest`)](#web-layer-webmvctest) ·
[Persistence tests and databases](#persistence-tests-and-databases) ·
[Transactions, time, and concurrency in tests](#transactions-time-and-concurrency-in-tests) ·
[Messaging](#messaging) · [Tests that lock in bugs](#tests-that-lock-in-bugs) · [Gotchas](#gotchas)

## Choose the smallest test that would have failed

| What must be proven | Test type |
|---|---|
| Domain rules, calculations, branching, state transitions | Plain Kotest spec, no Spring. Collaborators are MockK mocks or hand-written fakes |
| HTTP contract: status codes, validation, JSON shape, security rules | `@WebMvcTest` slice |
| Repository queries, mappings, locking, constraints | `@DataJpaTest` slice on the production DB engine |
| Wiring: which bean is injected, proxies, transactions, config binding | `@SpringBootTest` (or `ApplicationContextRunner` for configuration) |
| Broker/DB boundary behavior (Kafka, CDC, outbox) | `@SpringBootTest` + embedded broker or Testcontainers |
| WebFlux / gateway filter interplay (filter order, chain run twice, timeouts around the proxied call, CORS on 401) | `@SpringBootTest(webEnvironment = RANDOM_PORT)` + a stub backend on a real socket ([webflux-gateway](webflux-gateway.md#testing-the-real-chain)) |

- Unit tests are the default. Move up only when the behavior lives in the framework: proxies, binding,
  transactions, serialization, security, or SQL.
- A bug caused by wiring needs at least one test above unit level. Constructor defaults, qualifiers,
  and proxy advice are invisible when the test constructs the class itself
  ([wiring smoke test](#wiring-smoke-test)).
- A bug in domain branching does not need a Spring context.
- Follow the project's existing split. If most specs are plain Kotest with hand-wired collaborators,
  a new Spring-booting spec needs a reason.

## Dependencies (Gradle Kotlin DSL)

```kotlin
dependencies {
    testImplementation("org.springframework.boot:spring-boot-starter-test")
    testImplementation("org.springframework.boot:spring-boot-starter-webmvc-test")   // @WebMvcTest, MockMvc
    testImplementation("org.springframework.boot:spring-boot-starter-data-jpa-test") // @DataJpaTest
    testImplementation("org.springframework.boot:spring-boot-testcontainers")        // @ServiceConnection
    testImplementation("org.testcontainers:testcontainers-postgresql")               // Testcontainers 2 naming

    testImplementation(platform("io.kotest:kotest-bom:6.3.0"))
    testImplementation("io.kotest:kotest-runner-junit5")
    testImplementation("io.kotest:kotest-assertions-core")
    testImplementation("io.kotest:kotest-extensions-spring")  // io.kotest group since Kotest 6
    testImplementation("io.mockk:mockk:1.14.13")
    testImplementation("com.ninja-squad:springmockk:5.0.1")  // only if @MockkBean is needed
}

tasks.withType<Test> {
    useJUnitPlatform()
    // Hides the JDK 21+ "A Java agent has been loaded dynamically" warning from MockK's inline
    // mocking: MockK 1.14.13 on Temurin 21.0.13 printed it without this flag (1.14.11 on 21.0.11 did not).
    jvmArgs("-XX:+EnableDynamicAgentLoading")
}
```

Boot 4 uses Jackson 3. If a test module declares the Kotlin module explicitly, it must be
`tools.jackson.module:jackson-module-kotlin`. The Jackson 2 coordinate
(`com.fasterxml.jackson.module`) is not registered with Boot 4's mapper, and Kotlin DTOs then fail with
"no Creators" errors in MockMvc tests.

Boot 4 split test support into modules. The slice annotations moved with them:

| Annotation | Boot 4 location | Artifact |
|---|---|---|
| `@WebMvcTest`, `@AutoConfigureMockMvc` | `org.springframework.boot.webmvc.test.autoconfigure` | `spring-boot-starter-webmvc-test` |
| `@DataJpaTest` | `org.springframework.boot.data.jpa.test.autoconfigure` | `spring-boot-starter-data-jpa-test` |
| `TestEntityManager` | `org.springframework.boot.jpa.test.autoconfigure` | `spring-boot-starter-data-jpa-test` |
| `@ApplyExtension` / Kotest `SpringExtension` | `io.kotest.core.extensions` / `io.kotest.extensions.spring` | `kotest-framework-engine` / `kotest-extensions-spring` |
| `@AutoConfigureRestTestClient` | `org.springframework.boot.resttestclient.autoconfigure` | `spring-boot-resttestclient` |
| `@ServiceConnection` | `org.springframework.boot.testcontainers.service.connection` | `spring-boot-testcontainers` |
| `@MockitoBean` / `@MockitoSpyBean` | `org.springframework.test.context.bean.override.mockito` | `spring-test` |
| `@MockkBean` / `@MockkSpyBean` (5.0.1; `@SpykBean` does not resolve) | `com.ninjasquad.springmockk` | `springmockk` |

`@MockBean`/`@SpyBean` from `org.springframework.boot.test.mock.mockito` are **removed** in Boot 4.
Old Boot 3 import paths for the slices do not compile. Copy imports from an existing spec in the project
rather than from memory or Boot 3 examples.

## Kotest specs with Spring

```kotlin
@DataJpaTest
@ApplyExtension(extensions = [SpringExtension::class])
class OrderRepositoryTest
    @Autowired
    constructor(
        private val orderRepository: OrderRepository,
        transactionManager: PlatformTransactionManager,
    ) : BehaviorSpec({
        val tx = TransactionTemplate(transactionManager)
        fun <T : Any> inTx(block: () -> T): T = tx.execute { block() }

        given("a saved order") {
            `when`("it is loaded with items") {
                then("the item collection is initialized") {
                    // Leaf = test transaction (Test mode): the fixture is rolled back afterwards.
                    val id = orderRepository.saveAndFlush(Order(customerId = UUID.randomUUID(), createdAt = Instant.EPOCH)).id!!
                    orderRepository.findWithItemsById(id)!!.items.shouldBeEmpty()
                }
            }
        }

        given("committed data is required") {
            // Writes in container blocks commit for real; the test transaction cannot undo them.
            val id = inTx { orderRepository.save(Order(customerId = UUID.randomUUID(), createdAt = Instant.EPOCH)).id!! }
            afterSpec { inTx { orderRepository.deleteById(id) } } // guaranteed cleanup for committed fixtures

            then("a new transaction sees it") {
                inTx { orderRepository.existsById(id) } shouldBe true
            }
        }
    })
```

Put fixtures in the leaf when the test transaction's rollback should clean them up. In `Test` mode,
container blocks run outside that transaction, so writes committed there need explicit cleanup.
`TransactionTemplate` defaults to `REQUIRED`: on the same thread, with the same transaction manager,
it joins an existing test transaction and rolls back with it. It commits independently when it
starts a transaction of its own: in the container block above, with `REQUIRES_NEW`, or when the leaf
code runs on another thread. Kotest's default dispatch keeps a leaf on the test thread across
`delay`, but `withContext(Dispatchers.IO) { ... }` leaves it, and a spec with `blockingTest = true`
runs the whole leaf elsewhere, so even a plain repository `save` there commits (Kotest 6.2.7 and 6.3.0,
run with `withContext(Dispatchers.IO)` and with a leaf's `config(blockingTest = true)`).

- Register Spring with `@ApplyExtension(extensions = [SpringExtension::class])` on the spec
  (`io.kotest.extensions.spring.SpringExtension`), or once in the project config. The no-arg form
  uses `SpringTestLifecycleMode.Test`. Inside the spec, call `extensions(SpringExtension())` from
  `init` (field injection only: the spec already exists when `init` runs, so constructor injection
  needs `@ApplyExtension` or the project config). `override fun extensions()` does not compile in
  Kotest 6 (6.3.0: "'extensions' in 'Extendable' is final and cannot be overridden").
- Inject through an `@Autowired constructor(...)`. Field injection with `lateinit var` also works,
  but the constructor form matches production code.
- **Transaction scope follows the lifecycle mode.** In `Test` mode, Spring's test transaction wraps
  each leaf test (`then`), not the `given`/`when` containers. Code in a container block runs outside
  any test transaction: `TestEntityManager.flush()` fails with "No transactional EntityManager found"
  (Kotest 6.3.0; the same call in the leaf succeeded).
  Inherited CRUD methods (`save`, `findById`, ...) run in their own repository transaction and commit;
  declared query methods have no transaction of their own by default. `SpringTestLifecycleMode.Root` makes the root
  test the unit instead, so container blocks run inside the test transaction. Read the project's
  setting before reasoning about what is committed.
- `Root` mode registered by the spec itself (`extensions(SpringExtension(SpringTestLifecycleMode.Root))`)
  cannot be combined with constructor injection: the spec must be instantiated before its own
  extension exists ("should have a zero-arg constructor", Kotest 6.3.0). Use `@Autowired lateinit var` fields
  there, or register the Root-mode extension in the project config.
- When a container step needs a transaction (lazy loading, locks, first-level cache effects), wrap it
  in `TransactionTemplate` explicitly, as `inTx` above.
- `@DynamicPropertySource` and the annotation's `properties` do not merge one indexed list: Boot binds
  the whole list from the higher-precedence source, so an element split between them loses fields and
  elements set only in the annotation are dropped. Keep each list in one source.
- Class-annotation arguments do not see companion members by simple name: `@SpringBootTest(properties
  = ["x=$C"])` with `C` in the spec's companion is unresolved, private or not (Kotlin 2.5.0 too).
  Qualify it or declare the const at top level.
- **Isolation mode:** Kotest's default is `SingleInstance`. One spec instance runs all its tests, so
  `val`s declared in the spec body or in `given` blocks are shared across sibling tests. Mutable state
  there leaks between tests. Create fresh state inside the block that uses it, or set
  `isolationMode` deliberately. Prefer `InstancePerRoot` over per-leaf modes when isolation is needed.
- `@DirtiesContext` between tests does not re-inject constructor arguments. Under `SingleInstance`
  the spec keeps references to beans from the closed context. Prefer class-level (after-spec)
  invalidation, or field injection that is re-populated. Invalidating a context never cleans an
  external database.
- `@Sql` goes on the spec class; DSL leaves are not annotated methods. Its scripts run around the
  Spring test-method callbacks, which in `Test` mode means around each leaf, **after** the outer
  `given` block already ran. For committed fixtures or cleanup outside the test transaction, use
  `@SqlConfig(transactionMode = SqlConfig.TransactionMode.ISOLATED)`. Check ordering with one run
  before relying on it.
- Kotest project config (`AbstractProjectConfig`) is not found by classpath scanning in Kotest 6.
  Place it as `io.kotest.provided.ProjectConfig`, or point the `kotest.framework.config.fqn` system
  property at it. A config in another package is silently ignored (both run on Kotest 6.3.0).
- **Kotest's concurrent modes break Spring's test transaction, and since 6.3.0 the suite can stay green.**
  The test transaction is bound to a thread. On 6.2.7 the concurrent modes interleaved everything on one
  thread; 6.3.0 uses `Dispatchers.Default`, where a leaf can resume on another thread after a suspension
  and the rollback misses its writes.
  - Concurrent specs (`SpecExecutionMode.Concurrent`): on 6.3.0 five `@DataJpaTest` specs, with the
    extension in the project config, passed all 100 leaves and left 44 of 200 rows committed, in both
    runs, nearly all from leaves that call `delay`. With `LimitedConcurrency(3)`, two of three specs were
    green with 42 of their 80 rows committed; the third failed with "Cannot start new transaction without
    ending existing transaction". On 6.2.7 three of the five specs failed with that message, and one
    passed with all of its 40 rows committed.
  - Concurrent tests (`TestExecutionMode.Concurrent`): only root tests run at the same time; 20 leaves
    under one root ran one by one and rolled back. On 6.3.0, 20 root tests in one `@DataJpaTest` spec
    failed with the same message in every run, with or without `delay`. Fewer roots can pass: four roots
    with five leaves each were green in two of three runs, and the third failed with 4 rows committed.
    `TestExecutionMode.LimitedConcurrency(4)` can pass with writes left behind: in two of four runs of one
    `@SpringBootTest @Transactional` spec all 40 tests were green and 2 rows stayed.
  - Mark every spec with a test transaction `@Isolate` (`io.kotest.core.annotation`; `@DoNotParallelize` is
    its deprecated predecessor). It keeps other specs away, not the spec's own tests: if the project config
    sets a concurrent `testExecutionMode`, also put `testExecutionMode = TestExecutionMode.Sequential` in
    the spec. With both, all leaves passed and 0 rows were left; with `@Isolate` alone the specs failed as above.
  - Plain specs race too: a spec-body `var` incremented by concurrent tests lost most increments, and a
    `ThreadLocal` was gone after `delay`. The default sequential mode did not change.
- **Kotest 6.3.0 changes the result of existing suites** (each run on 6.2.7 and 6.3.0):
  - A failed assertion inside `runInParallel` now fails the test; on 6.2.7 the test passed.
  - `afterSpec` and `autoClose` now run after a failing `beforeSpec`, so cleanup meets a half-built fixture.
  - `kotest.tags` set to `!Slow&!Flaky` excludes both; on 6.2.7 it needed spaces around `&` and, without them,
    excluded nothing. It must reach the test JVM (`systemProperty("kotest.tags", ...)` in the `Test`
    task): with only `-Dkotest.tags=...` on the `./gradlew` command line, every test ran.
  - `randomOrderSeed` now fixes the order of a spec's root tests under `TestCaseOrder.Random`; on 6.2.7 two
    runs differed.
  - `kotest.proptest.default.seed` is now a global seed, and each property call derives its own from it, the
    test's path and the call's position in the test. The values differ from 6.2.7, and renaming the test or
    adding a call before it changes them. A failure prints both seeds: pin the one in "Repeat this test by
    using seed ..." with `PropTestConfig(seed = ...)`. It replayed the values; the global seed there did not.
- JUnit tests in Kotlin must return `Unit`. `@Test fun works() = runBlocking { result shouldBe 1 }` (an
  expression body) infers a non-`Unit` return type from the last expression, and JUnit **silently
  does not run it**: no failure, no test (JUnit 6.1.3: a failing assertion in such a method was never
  reported). Use a block body (`@Test fun works() { runBlocking { ... } }`)
  or `runTest` with an explicit `: Unit`. Kotest specs are not affected.
- Assertions: Kotest matchers (`shouldBe`, `shouldThrow<T> { }`, `shouldContainExactly`). Don't mix
  in AssertJ unless the project already does.

## Wiring smoke test

Unit tests construct classes themselves, so a default argument shadowed by a bean, a missing
qualifier, a proxy that was not applied, or a scheduler that changed type never shows up there. One
spec that starts the whole application context catches them. Replace external systems (embedded
broker, Testcontainers, or `@MockkBean` on the outermost client) and assert the bean choices the
business rules depend on, not only that the context starts:

```kotlin
@SpringBootTest
@EmbeddedKafka(partitions = 1, bootstrapServersProperty = "spring.kafka.bootstrap-servers")
@ApplyExtension(extensions = [SpringExtension::class])
class WiringSmokeTest
    @Autowired
    constructor(private val context: ApplicationContext) : FunSpec({
        test("the context starts with the intended wiring") {
            context.getBean<Clock>().zone shouldBe ZoneId.of("Europe/Paris") // the zone the rules assume
            context.getBean<TaskScheduler>().shouldBeInstanceOf<ThreadPoolTaskScheduler>()
        }
    })
```

Keep these specs few: each distinct configuration starts another context.

`ApplicationContextRunner` is the cheaper check for a conditional bean, but it proves only what it is
given. `withUserConfiguration(Job::class.java)` registers the class whether or not it carries
`@Component` and still evaluates its `@Conditional`, so the spec pins the condition, not the
discovery: removing the stereotype can leave both the "present when enabled" and "absent when
disabled" cases green while a stereotype-based scan in production no longer finds the job. A scan
inside the test has the same blind spot whenever something else admits the class. An include filter
`ComponentScan.Filter(type = FilterType.ASSIGNABLE_TYPE, classes = [Job::class])` registers it
without the stereotype, with or without `useDefaultFilters` (include filters are alternatives to the
stereotype filter, not extra conditions), and so do `@Import(Job::class)`, `withBean`, and a `@Bean`
method for the same type. To prove discovery, run a default-filter scan from the production base
package with no extra include filter and no other registration of the job; even that does not
reproduce Boot's `TypeExcludeFilter` or the application's own exclude filters. The cheaper
`MergedAnnotations.from(Job::class.java).isPresent(Component::class.java)` guards only against the
stereotype being removed, not against scan-range or exclude changes
(`isAnnotationPresent(Component::class.java)` is false for `@Service` and other meta-annotated
stereotypes).

A runner can also pin a `FilterRegistrationBean`'s `urlPatterns` to the route that is actually
served, but only with a non-default path: with the default, a registration that hard-codes the path
passes too. When the runner binds the properties class, set the path with `withPropertyValues`. When
the base runner registers the properties bean itself (`withBean(EndpointProperties::class.java)`, a
plain class with no property binding), a second `withBean` of the same type replaces it only with
`withAllowBeanDefinitionOverriding(true)`; without it the context fails with
`BeanDefinitionOverrideException`. Compare with the path the serving bean uses, not with a literal:

```kotlin
runner
    .withAllowBeanDefinitionOverriding(true)
    .withBean(EndpointProperties::class.java, { EndpointProperties().apply { endpoint = "/v2/events" } })
    .run { context ->
        val served = context.getBean<ServedRoute>().path
        served shouldBe "/v2/events"
        context.getBean<FilterRegistrationBean<*>>().urlPatterns shouldContainExactlyInAnyOrder
            listOf(served, "$served/*")
    }
```

With the default `/events`, a registration hard-coding `listOf("/events", "/events/*")` passed the
same assertion; with `/v2/events` it failed (Boot 4.2.1).

## MockK

```kotlin
val repository = mockk<OrderRepository>()          // strict: unstubbed calls throw
val events = mockk<ApplicationEventPublisher>(relaxed = true)  // relaxed only for sinks
val saved = slot<Order>()

every { repository.save(capture(saved)) } answers { saved.captured }
coEvery { client.fetch(any()) } returns Result.success(dto)   // suspend functions need co*

service.submit(orderId)

verify(exactly = 1) { repository.save(any()) }
saved.captured.status shouldBe OrderStatus.SUBMITTED        // assert the observable result
```

- Strict mocks by default. `relaxed = true` hides missing stubs by returning defaults; keep it for
  fire-and-forget sinks (event publishers, metrics).
- **A relaxed Spring Data repository mock throws from `save`.** For
  `interface PaymentRepository : JpaRepository<Payment, Long>`, MockK's generated class implements a
  typed `save(Payment): Payment` override plus a bridge `save(Object): Object` that calls it; the
  relaxed answer is a bare `java.lang.Object`, and the typed override's return cast fails inside the
  call (reached through the bridge), even where the caller ignores the result:
  `ClassCastException: class java.lang.Object cannot be cast to class ...Payment` (MockK 1.14.13).
  Inside `TransactionTemplate.execute { }` or `runCatching` it becomes one more failure: a
  success-path test lands in the failure branch, and a failure-path test can pass for the wrong reason.
  Stub it to return its argument: `every { repository.save(any()) } answers { firstArg() }`. (A relaxed
  mock of the unbound interface, `mockk<CrudRepository<Payment, Long>>(relaxed = true)`, returns the
  `Object`: discarding the result succeeds, and the cast fails only where the caller uses it as a
  `Payment`.)
- `suspend` functions need `coEvery`/`coVerify`. Plain `every` on a suspend call does not compile
  or does not match.
- Overloaded Java methods: `any()` resolves to the most specific overload, not to "any call".
  `verify(exactly = 0) { publisher.publishEvent(any()) }` on an `ApplicationEventPublisher` binds
  to `publishEvent(ApplicationEvent)`; production code that publishes a plain Kotlin class goes
  through `publishEvent(Object)`, a different method, so the "never published" check passes
  whatever was published, and `every { publisher.publishEvent(any()) } throws ...` never fires.
  Write `publishEvent(any<Any>())`, or `publishEvent(ofType<OrderPlaced>())` when the type
  matters. The same applies to any Java API with an `Object` overload next to a narrower one.
  (Measured, again on MockK 1.14.13: `exactly = 0` on the wrong overload passed after the service had
  published; `any<Any>()` failed as it should.)
- Assert outcomes (returned values, captured arguments, state) rather than only interactions. A
  test that only checks `verify { }` proves the code calls something, not that the result is right.
- **`verify { }` means "at least once".** MockK's default is `atLeast = 1`, so
  `verify { mailer.send(email) }` passes when the code sends the mail twice. Mockito's
  `verify(mock).send(email)` means exactly once, so a line-by-line port from Mockito drops that check
  (MockK 1.14.13: `verify { }` passed after two calls, `verify(exactly = 1)` failed with "2 matching
  calls found, but needs exactly 1 calls"). Write `verify(exactly = 1) { ... }` when the requirement is
  "once".
- **`spyk(obj)` copies `obj`.** The spy is a new object with `obj`'s field values. Calls made through
  the original reference (the one already handed to the class under test) are neither stubbed nor
  recorded, and later writes to the original do not reach the spy (MockK 1.14.13: with
  `every { spy.inc() } returns 100`, a holder of the original still got the real result, and
  `verify { spy.inc() }` failed). Hand the spy itself to the code under test; in a Spring context use
  SpringMockK's `@MockkSpyBean`, which puts the spy in place of the bean: the stub reached a bean
  holding it and `verify { }` saw that bean's call (SpringMockK 5.0.1, MockK 1.14.13).
- **A strict mock cannot report a call that never happens.** It fails an unstubbed call when the call
  is made. When the code under test drops a state-changing outbound call (a remote delete, a publish,
  a refund), the mock stays silent with or without a stub for it. Here the call is the outcome, so pin
  it with the count and arguments the requirement gives (a retry, a batch or a branch that must not
  call has its own count), here `verify(exactly = 1) { calendar.deleteEvent("e1") }` ("was not
  called" where the strict mock alone passed); `checkUnnecessaryStub(calendar)` after the call also
  fails on a stub nothing used (MockK 1.14.13). For an outgoing message, assert the fields its
  consumer reads (the text or blocks a renderer shows) as well as its target: a captured message with
  the right channel and a text missing its title passes a channel-only check.
- To prove that a resolved value reaches a domain object that keeps it in a private field (a time
  zone, a locale, a per-user limit), capture the object with a `slot` and call one of its own pure
  methods, instead of reading the field by reflection (`ReflectionTestUtils.getField`), which pins
  the field's name and representation rather than the behavior:

  ```kotlin
  val saved = slot<Reminder>()
  every { store.save(capture(saved)) } just runs

  ReminderService(zones = { ZoneId.of("Asia/Seoul") }, store = store).schedule(userId = "u1", at = LocalTime.of(10, 0))

  saved.captured.nextFireAt(Instant.parse("2026-01-01T00:00:00Z")) shouldBe Instant.parse("2026-01-01T01:00:00Z")
  ```

  The assertion failed (`but was:<2026-01-01T10:00:00Z>`) when the service passed `ZoneOffset.UTC`
  instead of the resolved zone.
- Kotlin `object`s and top-level functions need `mockkObject`/`mockkStatic`, which are JVM-global.
  Undo exactly what you mocked (`unmockkObject(X)`, `unmockkStatic(...)`) in teardown. `unmockkAll()`
  also removes global mocks of other tests running in parallel. Do not run tests that mock the same
  global target concurrently. Better: inject the dependency instead.
- Plain `mockk()` instances shared across tests (spec-level `val`s) keep stubs and recorded calls.
  Recreate them per test, or `clearMocks(...)` in `beforeTest`.
- Prefer hand-written fakes for collaborators with real behavior (a clock, an in-memory repository).
  They survive refactors that break mock setups.

### `@MockkBean` vs `@MockitoBean`

- In Spring-context tests, replace beans with `@MockkBean` (SpringMockK) when the project uses MockK.
  `@MockitoBean` creates Mockito mocks, which cannot be stubbed with MockK's `every { }`.
- `@MockkBean` works on fields, on `@Autowired` constructor parameters, and at class level with
  `types = [...]` (SpringMockK 5.0.1). Defaults: `relaxed = false`, and mocks are cleared after each
  Spring test method (`clear = MockkClear.AFTER`). In Kotest that means after each leaf in `Test`
  mode but only after the whole root in `Root` mode, where sibling leaves share stubs and recorded
  calls. Stub inside the test that needs it; `clearMocks(...)` explicitly when leaves must be isolated.
- The context cache key includes the bean overrides (type, field name, qualifier, and SpringMockK's
  clear/relaxed settings), active profiles, properties, and dynamic property sources. Two specs that
  mock "the same beans" declared differently still get two contexts. Standardize override
  declarations (for example a shared base config or identical class-level `@MockkBean(types = ...)`)
  so specs actually share a context.
- A shared context also shares the **mock instances**. If one spec leaves stubs or recorded calls
  behind (for example under `Root` mode, where clearing happens only after the root), a later spec
  with the same override declarations can see them. Clear explicitly, or give the spec a distinct
  context on purpose.

## Web layer (`@WebMvcTest`)

```kotlin
@WebMvcTest(OrderController::class)
@ApplyExtension(extensions = [SpringExtension::class])
class OrderControllerTest
    @Autowired
    constructor(
        private val mockMvc: MockMvc,
        @MockkBean private val orderService: OrderService, // class-level @MockkBean(types = [...]) also works
    ) : BehaviorSpec({
        given("an invalid request") {
            then("it returns 400 with a problem detail") {
                mockMvc.post("/api/orders") {
                    contentType = MediaType.APPLICATION_JSON
                    content = """{"customerId": null}"""
                    with(user("alice").roles("USER")) // only when Spring Security is active
                    with(csrf())                      // CSRF-protected POSTs are rejected before validation otherwise
                }.andExpect {
                    status { isBadRequest() }
                    content { contentTypeCompatibleWith(MediaType.APPLICATION_PROBLEM_JSON) }
                }
                verify(exactly = 0) { orderService.submit(any()) }
            }
        }
    })
```

- Use Spring's MockMvc Kotlin DSL (`mockMvc.post(...) { } .andExpect { }`) rather than the Java builder chain.
- Send JSON as raw strings for validation tests. A DTO serialized by the test cannot express a missing
  or `null` field that the Kotlin type forbids, and those are exactly the cases to test.
- `application/problem+json` responses require either `spring.mvc.problemdetails.enabled=true`
  (default `false`, also in Boot 4.2.1) or the application's own `ProblemDetail` exception handling.
  Assert the content type only if the application enables one of them (the spec above passed on 4.2.1
  with the property set).
- Security in the MVC slice: Boot 4 moved the slice's security auto-configuration into
  `spring-boot-security-test` (add `spring-boot-starter-security-test`), and `@WebMvcTest` does not
  pick up the application's `SecurityFilterChain` bean by itself. `@Import` the security
  configuration when the test is about its rules.
- With security active, send a principal (`user(...)`, `@WithMockUser`) and `csrf()` for unsafe
  methods. Otherwise the request is rejected (401/403) before validation, and a "400 test" tests the
  wrong thing. Test the unauthenticated and forbidden cases separately. The exact status for "no
  credentials" depends on the configured entry point; assert what the security chain defines.
- For full-stack HTTP tests in Boot 4, use `RestTestClient` with `@AutoConfigureRestTestClient` instead
  of `TestRestTemplate`. With `webEnvironment = RANDOM_PORT` the server runs on another thread, so a
  test-level `@Transactional` does **not** roll back what the request wrote. Clean up explicitly.

## Persistence tests and databases

- Use the **production database engine** for anything involving locking, isolation, time, JSON
  columns, native SQL, or DB defaults. H2 differs in ways that make broken code pass:
  - H2 in the default embedded setup evaluates `CURRENT_TIMESTAMP` with the JVM clock and default
    zone (H2 supports a session `SET TIME ZONE`, but tests rarely configure it). A mismatch between a
    DB timestamp and a JVM cutoff (for example KST application vs UTC production database) then
    does not show up.
  - Dialect features, lock semantics, and constraint timing differ.
- H2 is acceptable for mapping/query smoke tests when the project already uses it. Do not switch a
  project's test database as a side effect.
- Testcontainers 2 (Boot 4 manages 2.x):

```kotlin
@TestConfiguration(proxyBeanMethods = false)
class PostgresTestConfig {
    @Bean
    @ServiceConnection
    fun postgres() = PostgreSQLContainer("postgres:17-alpine") // org.testcontainers.postgresql.PostgreSQLContainer
}

@DataJpaTest
@Import(PostgresTestConfig::class) // top-level @TestConfiguration classes are excluded from scanning
class OrderRepositoryPostgresTest : BehaviorSpec({ /* ... */ })
```

  - Artifacts are renamed with a `testcontainers-` prefix (`testcontainers-postgresql`, not `postgresql`).
  - Use `org.testcontainers.postgresql.PostgreSQLContainer` (non-generic). The old
    `org.testcontainers.containers.PostgreSQLContainer<SELF>` still exists but is deprecated (both
    checked in the 2.0.5 jar, the version Boot 4.2.1 manages).
  - `@ServiceConnection` wires the datasource. No `@DynamicPropertySource` needed for supported services.
  - `@DataJpaTest` keeps it: `@AutoConfigureTestDatabase(replace = ...)` defaults to `NON_TEST` in Boot 4
    (replace only non-test datasources), so a `@ServiceConnection` container is used as-is. Adding
    `replace = NONE` is unnecessary. Without any test datasource, the slice still swaps in an embedded
    database.
  - Pin the image to the major version production runs.
- Testcontainers needs a running Docker daemon. If it is not running, ask the user before starting
  it; do not silently fall back to H2.

## Transactions, time, and concurrency in tests

- **A test-managed transaction that rolls back hides commit-time behavior**: deferred constraints,
  `AFTER_COMMIT` listeners (they never run), and anything that happens only at commit (for example a
  forced version increment scheduled for commit). To test those, commit for real
  (`TransactionTemplate` per step, no test-level `@Transactional`) and clean up explicitly.
- **Committed state must not leak between specs.** A spec that commits rows (`TransactionTemplate`
  per step, a second thread) leaves them behind for whichever spec runs next, so the failure moves
  with test order. Sharing happens through the database name: an in-memory URL such as
  `jdbc:h2:mem:app;DB_CLOSE_DELAY=-1` names one database for every context in the same JVM and class
  loader that uses it (`DB_CLOSE_DELAY=-1` only keeps it alive after the last connection closes),
  and a Boot-generated name (`spring.datasource.generate-unique-name`, the default) separates
  contexts, not the specs that reuse one cached context. Give each committing spec its own database
  (`jdbc:h2:mem:<spec-name>;DB_CLOSE_DELAY=-1` on H2, a per-spec schema or container otherwise).
  Truncating in `afterSpec` is enough only when specs run sequentially, background writers have
  stopped, and the cleanup restores the baseline the other specs expect; with Kotest's concurrent
  specs it is not. In `@DataJpaTest` a literal `spring.datasource.url` from test properties is
  replaced by the embedded database unless the spec also carries
  `@AutoConfigureTestDatabase(replace = NONE)` (`NON_TEST`, the default, keeps only datasources Boot
  recognizes as test-owned, such as
  one from `@DynamicPropertySource` or `@ServiceConnection`). A different literal test property is a
  different context cache key, so the committing spec starts its own context; a value that changes
  only inside a dynamic supplier does not.
- Flush-time behavior is testable inside the test transaction, **if you flush**: ordinary `@Version`
  increments, immediate constraint violations, and generated SQL all happen at flush. Without a
  flush, the rollback discards them before they reach the database. Use `saveAndFlush` or
  `entityManager.flush()`.
- **A mocked `PlatformTransactionManager` proves nothing about atomicity.** It verifies call order
  only. Two writes split into two transactions still pass. Use the real `JpaTransactionManager` on a
  real (or embedded) database.
- **A transaction guard needs a caller-side spec with a real transaction manager.** A mocked manager
  never sets `TransactionSynchronizationManager.isActualTransactionActive()`, so a `check(…)` that
  refuses (or requires) an active transaction in a repository method is invisible to the mocked-manager
  spec of its caller: the unit spec stays green while a `DataSourceTransactionManager` over H2 fails
  at once (Boot 4.2.1). Drive the guarded call through the real caller with a real
  manager, and check that the spec fails with the guard removed.
- **Pin `@Transactional(propagation = Propagation.MANDATORY)` by its exact exception.** Called
  without a transaction, the method throws `IllegalTransactionStateException` ("No existing
  transaction found for transaction marked with propagation 'mandatory'"). Remove the annotation from
  a `@Lock(PESSIMISTIC_WRITE)` repository query and the call still fails there, as
  `InvalidDataAccessApiUsageException: No active transaction` wrapping
  `jakarta.persistence.TransactionRequiredException`, before any SQL is sent (Hibernate 7.4.18 on H2,
  Boot 4.2.1). `shouldThrow<RuntimeException>` and `shouldThrowAny` pass both ways; assert
  `shouldThrow<IllegalTransactionStateException> { ... }` (it is not a `DataAccessException`). Call it
  from a spec without a test transaction (`@Transactional(propagation = Propagation.NOT_SUPPORTED)` on
  a `@DataJpaTest` spec), and, as for any guard above, check that the spec fails with the annotation
  removed.
- **`@TransactionalEventListener` in a hand-built `AnnotationConfigApplicationContext`** (no
  `@EnableTransactionManagement`) is not transactional. With the default `fallbackExecution = false`
  it never runs at all; with `fallbackExecution = true` it runs as a plain `@EventListener`:
  immediately, inside the publishing transaction, and on rollback too (Framework 7.0.9, 7.1.0 and 7.1.1, run;
  details in [transactions](transactions.md#after-commit-side-effects)). Register the factory with
  `ctx.registerBean<TransactionalEventListenerFactory>()` (Kotlin extension in
  `org.springframework.context.support`) before asserting after-commit handoff or no-run-on-rollback;
  without it those assertions pass or fail for the wrong reason.
- Verify committed state from a **new** transaction or `EntityManager`. Reading back in the same
  persistence context returns the cached entity, whatever the database holds.
- **Time:** inject `Clock` everywhere and use a controllable clock in tests (`Clock.fixed`, or a small
  mutable clock with `advance(Duration)`). When SQL compares against the database's own clock
  (`CURRENT_TIMESTAMP`, `now()`), bind the timestamp from the application instead, or test on the
  real engine with the production zone settings.
- **A bean that requires a `Clock` with no default needs a `Clock` bean in every context that loads
  it.** Boot defines none, so a `@SpringBootTest`, including one booted from a test-only
  `@SpringBootApplication`, fails to start: "Parameter 0 of constructor in ...Expirer required a bean
  of type 'java.time.Clock' that could not be found" (Boot 4.2.1). A slice fails only if it loads such
  a bean: `@DataJpaTest` skips `@Component`s, but it loads a repository fragment implementation, and
  `TokenRepositoryCustomImpl(entityManager, clock)` failed it the same way. Declare the application's
  `Clock` bean first (without it the application does not start either); a context that does not load
  that configuration (a test-only `@SpringBootApplication`, a slice) then needs a fixed `Clock` from
  one `@TestConfiguration` that the specs `@Import` (top-level test configurations are not scanned).
  A constructor default (`clock: Clock = Clock.systemUTC()`) avoids the failure; in the measured
  context a single `Clock` bean, when present, was injected instead of the default (with qualifiers or
  several candidates, the usual autowiring rules decide).
- **Concurrency:** give each thread its own transaction (`TransactionTemplate` inside the task).
  Assert that `latch.await(timeout, unit)` returned `true`. A timed-out wait silently turns a race
  test into a sequential one that still passes.
- **Lock-order and blocking tests** (pessimistic locks: `FOR UPDATE`, `@Lock(PESSIMISTIC_WRITE)`,
  advisory locks, a documented lock order): run holder and waiter on their own threads, connections,
  and transactions. The holder signals `holderReady` right after acquiring the lock and then waits
  on `release` inside its transaction; the test thread awaits `holderReady` (bounded) before
  starting the waiter; the waiter signals `waiterStarted` immediately before its locking statement
  and the test thread awaits that too; then the test asserts that the waiter is *still blocked*
  after a bounded wait (`waiterFinished.await(500, TimeUnit.MILLISECONDS) shouldBe false`), counts
  `release` down, and asserts `waiterFinished.await(...)` is `true`. Capture each worker's exception
  in a concurrent queue and its result in an `AtomicReference`; after bounded joins (with `release`
  counted down in a `finally` first) assert that the queue is empty and both results are present,
  because a latch that was counted down says only that the thread ended, not that it succeeded, and
  `holderReady` counted down on failure no longer means the lock was taken. Keep probe and hold
  below the database's lock wait timeout (H2 `LOCK_TIMEOUT`, MariaDB `innodb_lock_wait_timeout`), or
  the waiter fails with a timeout error instead of staying blocked. The timed probe is
  scheduler-sensitive: a fixed sleep before the assertion cannot tell a blocked waiter from a slow
  one, and the bounded wait is evidence rather than proof. Run the spec once with the lock removed
  and keep it only if it fails there. The protocol shows that the waiter blocks on the holder; an
  acquisition *order* across several locks needs its own instrumentation (record the sequence and
  assert it).
- **Async:** wait for conditions, not durations. Use Kotest `eventually(5.seconds) { ... }`
  (`io.kotest.assertions.nondeterministic.eventually`, in `kotest-assertions-core`) or Awaitility.
  Never `Thread.sleep`.
- **Coroutines:** use `runTest` (kotlinx-coroutines-test) for virtual time, or Kotest's coroutine test
  scope. Inject dispatchers so tests can substitute a test dispatcher.
- **A context test also runs the app's background triggers.** With `@EnableScheduling` active, every
  `@Scheduled` job is registered at startup, and `fixedDelay`/`fixedRate` jobs without a long
  `initialDelay` run during the test, against the test's database and `@MockkBean` stubs (Boot 4.1.1: a
  `fixedDelay` job without `initialDelay` ran about 200 ms after startup, inside the test; Boot 4.2.1:
  a 50 ms job had run several times before the test method started). Event
  listeners run as well when the test commits: an `AFTER_COMMIT` listener calling an unmocked HTTP
  client failed with `ConnectException`, Spring only logged it, and the test stayed green. Gate
  scheduling with a property, and move `@EnableScheduling` off the `@SpringBootApplication` class and
  any other configuration into the gated class, or the gate does nothing. Boot 4.1 and 4.2 have no
  `spring.task.scheduling.enabled` property (setting it changes nothing; the job still ran on 4.2.1,
  while the gate below stopped it and removed the `TaskScheduler` bean). Replacing one job bean with
  `@MockkBean` silences only that job. Mock outbound clients in context tests, so that a listener added
  later cannot reach a real service from existing tests.

  ```kotlin
  @Configuration
  @EnableScheduling
  @ConditionalOnProperty(name = ["app.scheduling.enabled"], havingValue = "true", matchIfMissing = true)
  class SchedulingConfig
  ```

  Set `app.scheduling.enabled=false` once for the suite (`src/test/resources/application.yml` or a
  shared test profile); a per-class `properties` override starts another cached context. Turning it off
  also removes Boot's `taskScheduler` bean, so the [wiring smoke test](#wiring-smoke-test) and job
  tests need it on (a `getBean<TaskScheduler>()` assertion fails otherwise), and an app with its own
  `Executor` bean may resolve unqualified `@Async` differently than in production.
- **A cached context is paused while another context runs.** Framework 7 stops the `SmartLifecycle`
  beans of a cached context when the next test class needs a different context, and starts them again
  when the context is reused (`spring.test.context.cache.pause`, default `on_context_switch`; also
  `always` and `never`). Boot 4.2.1 (Framework 7.1.1), measured: a 50 ms `@Scheduled` job of context
  A ticked 0 times during a 1 s test that used context B and resumed when A was reused; a
  `SmartLifecycle` bean of A saw `stop()` and then `start()` again. With `never`, A ticked 19 times
  during B. The setting is read from a JVM system property or a `spring.properties` file on the test
  classpath; in `application.properties` it changed nothing. So a spec that expects background work
  of an earlier context (a job, a listener container, which is also a `SmartLifecycle`; not run) to
  progress while other specs run sees it stopped, and a lifecycle bean whose `start()` cannot run
  after `stop()` fails only on the spec that reuses its context.

## Messaging

- `@EmbeddedKafka` (spring-kafka-test) starts a KRaft broker in the test JVM. Point the app at it with
  `bootstrapServersProperty = "spring.kafka.bootstrap-servers"`.
- Each distinct `@EmbeddedKafka` configuration starts its own broker. Keep broker-backed specs few and
  shared.
- A cached context keeps its broker, topics, and committed offsets across specs. Use unique topic
  names or consumer group IDs per spec, or records from an earlier spec show up in later assertions.
- Spring Kafka's testing docs recommend `@DirtiesContext` for broker-backed tests so the broker shuts
  down with its context. That trades context reuse for isolation; decide per project and follow the
  existing convention.
- Consume with a real consumer and assert payload and headers. Do not assert only that
  `KafkaTemplate.send` was called.
- **A listener's group starts at the end of the topic.** Boot leaves
  `spring.kafka.consumer.auto-offset-reset` unset, so a group without committed offsets uses Kafka's
  `latest` and skips records sent before its partitions were assigned. A spec that sent right after
  the context started lost the record in 3 of 3 runs on one machine and in 3 of 9 on another
  (pre-created topic; 0 of 6 with an auto-created one), and a listener started after three sends got
  only a later record (embedded broker; the race on Boot 4.2.0, the late listener on 4.2.1 with
  Spring Kafka 4.2.1). Set
  `spring.kafka.consumer.auto-offset-reset=earliest` for the test (every record arrived), or wait with
  `ContainerTestUtils.waitForAssignment` before sending. A consumer built from
  `KafkaTestUtils.consumerProps` already uses `earliest`, so it sees records the application's
  listener would skip.
- `KafkaTestUtils.getRecords(consumer)` returns the first non-empty poll, not everything sent: with
  `max.poll.records=10` it returned 10 of 25 records. Pass the expected count:
  `KafkaTestUtils.getRecords(consumer, Duration.ofSeconds(10), 25)`.

## Tests that lock in bugs

- A test that asserts current behavior can freeze a defect as "correct" (for example
  `verify(exactly = 1) { sender.send(any()) }` for a path that should not resend). Later reviewers
  then trust the green test. Derive expected behavior from the requirement, not from the code.
- When the same agent writes the implementation and its tests, a misreading of the requirement is
  copied into both. Write the test cases from the requirement first, or review the tests separately.
- **Write a permission or role matrix from the user-facing text** (help output, README, the command's
  documentation), not from the code under test, and add one case asserting that the table's keys are
  the enum's entries, so that a new enum value forces a decision:

  ```kotlin
  // From the help text: "Everyone can list. Owners and admins can invite. Only owners can remove."
  private val expected: Map<Role, Set<Command>> =
      mapOf(
          Role.OWNER to setOf(Command.INVITE, Command.REMOVE, Command.LIST),
          Role.ADMIN to setOf(Command.INVITE, Command.LIST),
          Role.MEMBER to setOf(Command.LIST),
      )

  class PermissionMatrixTest :
      FunSpec({
          test("the table decides every role") { expected.keys shouldBe Role.entries.toSet() }
          expected.forEach { (role, commands) ->
              test("$role may run exactly $commands") {
                  Command.entries.filter { Permissions.allows(role = role, command = it) }.toSet() shouldBe commands
              }
          }
      })
  ```

  Without the first case, adding a `GUEST` role kept every row test green (the table has no row for
  it) while the implementation's `role != MEMBER` already let guests invite.
- A regression test must fail on the old code. Check this once by reverting the fix locally or by
  reasoning explicitly about which assertion would have failed.
- **An empty spec passes.** With Kotest 6.2.7 and 6.3.0 on Gradle 9.9.4, a spec whose
  body registers no tests is reported as one passing entry named after the spec, and a `given` block
  left without leaves is reported as a passing test. The empty spec's entry sits under a
  `Gradle Test Run :<module>:test` suite instead of its own class, so `--tests '<the spec>'` alone ends
  in "No tests found for given includes". Neither guard catches it: Gradle 9's `failOnNoDiscoveredTests` fails only
  when the task discovers nothing at all, and Kotest's `failOnEmptyTestSuite` checks only for a run
  with zero tests (under the JUnit Platform runner it did not fail the build even then). Read the test
  names in the report (a spec name with no test under it, a `Given:` with no `Then:`), and look at the
  test count when a suite suddenly gets faster.
- Assert sizes, not only membership. A query that truncates a collection or drops rows still
  "contains" the expected element. On a database shared across tests, assert deltas
  (`count() shouldBe before + 2`) instead of absolute counts.
- Hand-set timestamps in fixtures can be overwritten: `@CreationTimestamp` sets its value on insert,
  so an ordering test built on fixture `createdAt` values orders by insert time and may pass by
  accident. Set such columns from an injected `Clock` in production code instead of
  `@CreationTimestamp`, or check the stored values.
- **A deterministic MAC or hash check needs an expected value computed outside the code under test**
  (HMAC webhook signatures, content digests, idempotency hashes). A spec that calls the production
  signer to build the expected header proves only that verification agrees with signing; a wrong
  canonicalization (decoded instead of raw body, re-serialized JSON, the platform charset) sits in
  both and passes. Embed known-answer vectors produced by another tool and check that two tools
  agree on the same UTF-8 bytes before they go into the spec:

  ```sh
  printf '%s' 'v0:1714280000:token=abc&text=hi' | openssl dgst -sha256 -hmac 'secret' | awk '{print $NF}'
  python3 -c 'import hmac, hashlib; print(hmac.new(b"secret", b"v0:1714280000:token=abc&text=hi", hashlib.sha256).hexdigest())'
  printf '%s' 'v0:1714280000:{"text":"café"}' | openssl dgst -sha256 -hmac 'secret' | awk '{print $NF}'
  python3 -c 'import hmac, hashlib; print(hmac.new(b"secret", "v0:1714280000:{\"text\":\"café\"}".encode(), hashlib.sha256).hexdigest())'
  ```

  Include one body with non-ASCII characters, as in the second pair, so the byte encoding is part of
  the vector (`printf` sends the script's UTF-8 bytes; a Python `b"..."` literal is bytes and
  `.encode()` is UTF-8; the spec must sign the same bytes). Round-trip and property tests still earn
  their place next to the vectors (one changed byte in the body or timestamp must fail). A scheme
  with randomized signing (RSA-PSS, ECDSA without deterministic nonces) does not produce identical
  signatures across tools; compare those by verifying, not by equality.

## Gotchas

- Agent imports `@WebMvcTest`/`@DataJpaTest` from Boot 3 packages - they moved in Boot 4; copy imports from an existing spec.
- Agent uses `@MockBean` - removed in Boot 4; use `@MockkBean` (MockK projects) or `@MockitoBean`.
- Agent stubs a `@MockitoBean` with `every { }` - MockK cannot stub Mockito mocks; use `@MockkBean`.
- Agent uses `every` on a suspend function - use `coEvery`/`coVerify`.
- Agent calls `flush()` or relies on lazy loading in a Kotest `given`/`when` block - no test transaction there in `Test` mode.
- Agent keeps mutable state in the spec body - shared across tests under `SingleInstance`.
- Agent puts `ProjectConfig` in an arbitrary package - Kotest 6 ignores it.
- Agent uses `org.testcontainers:postgresql` or the generic `PostgreSQLContainer<*>` - Testcontainers 2 renamed both.
- Agent tests atomicity with a mocked transaction manager - proves call order only.
- Agent tests after-commit behavior inside a rolled-back test transaction - listeners never fire.
- Agent swaps the project's test database for H2 to "make tests run" - time, locking, and dialect bugs disappear from view.
- Agent expects a 400 from a secured `@WebMvcTest` POST without a principal and `csrf()` - security rejects it first.
- Agent asserts `application/problem+json` without problem details enabled - Boot's default is off.
- Agent defines a top-level `@TestConfiguration` and never `@Import`s it - it is not picked up.
- Agent writes fixtures in a Kotest container block and expects rollback - they are committed.
- Agent sets `blockingTest = true` on a Spring spec, or wraps leaf writes in `withContext(Dispatchers.IO)` - the code leaves the test thread and its writes commit.
- Agent turns on `SpecExecutionMode.Concurrent` to speed up a suite with `@DataJpaTest` or `@Transactional` specs - since Kotest 6.3.0 leaves can stay green while part of their writes is committed; mark those specs `@Isolate` and keep `testExecutionMode` sequential in them.
- Agent uses `unmockkAll()` in a parallel suite - it removes other tests' global mocks.
- Agent writes a JUnit `@Test fun x() = runBlocking { ... }` - non-`Unit` return, the test is silently skipped.
- Agent uses `Thread.sleep` for async assertions - use `eventually` or Awaitility.
- Agent writes only interaction checks (`verify { }`) - assert the observable result too.
- Agent writes `verify(exactly = 0) { publisher.publishEvent(any()) }` - `any()` picks the
  `ApplicationEvent` overload, production publishes through the `Object` overload, and the check
  passes whatever was published. Use `any<Any>()` or `ofType<Event>()`.
- Agent relies on unit tests for a wiring change - add or extend a context-starting smoke test that asserts the chosen beans.
- Agent pins a conditional `@Component` by listing it in `ApplicationContextRunner.withUserConfiguration` - the
  runner registers it with or without the stereotype. Discovery needs a default-filter scan that nothing else
  (include filter, `@Import`, `withBean`) admits the class to; a `MergedAnnotations` stereotype check only guards its removal.
- Agent trusts a green run after moving tests - an empty spec passes as one entry; read the test names, not only the count.
- Agent asserts that a collection contains an element - truncation passes; assert the size.
- Agent adds a `@SpringBootTest` to an app with `@Scheduled` jobs without gating scheduling - the
  jobs run during the test against the same database and mocks.
- Agent pins a transaction guard (`isActualTransactionActive`) with a mocked transaction manager - the
  flag is never set; use a real manager through the real caller.
- Agent tests a `@TransactionalEventListener` in a hand-built context without
  `TransactionalEventListenerFactory` - by default it never runs; with `fallbackExecution = true` it
  runs as a plain listener, inside the transaction and on rollback.
- Agent builds a MAC or digest test's expected value by calling the production signer - signing and
  verification share any canonicalization bug; use a known-answer vector from another tool, with one
  non-ASCII body.
- Agent proves lock ordering with a fixed sleep before the assertion - it cannot tell a blocked
  waiter from a slow one, and a long enough sleep passes with no lock; park the holder on a latch,
  probe with a bounded wait, check the workers' failures, and keep the spec only if it fails with
  the lock removed.
- Agent commits rows from a spec that shares its database with other specs - they leak into later or
  concurrent specs; give committing specs their own database URL (plus `replace = NONE` in a slice)
  and truncate only when specs run sequentially.
- Agent relies on a strict mock to catch a dropped remote delete or publish - a call that is never
  made throws nothing; verify the count and arguments the scenario requires (`verify(exactly = 1)`
  for one call).
- Agent mocks a Spring Data repository with `relaxed = true` and lets the code call `save` - the
  generated `save` throws `ClassCastException` inside the call, which `runCatching` or a transaction
  template turns into the failure path; stub `answers { firstArg() }`.
- Agent builds a role or permission table by reading the implementation - the test copies its
  mistakes; take the table from the help text and assert that its keys equal the enum's entries.
- Agent makes a bean require a `Clock` without a default - every test context that loads the bean
  (a test `@SpringBootApplication`, a slice that loads a repository fragment) now needs a `Clock` bean;
  declare the production bean first.
- Agent pins `Propagation.MANDATORY` with `shouldThrow<RuntimeException>` - a lock query outside a
  transaction fails without the annotation too; assert `IllegalTransactionStateException`.
- Agent checks a filter registration's `urlPatterns` only with the default endpoint - a hard-coded
  path passes; run it with a non-default endpoint and compare with the served path.
- Agent reads a private field by reflection to check that a value reached a domain object - the test
  pins the field's name and passes when the value is stored but used wrong; capture the object with a
  `slot` and call its own method instead.
- Agent ports Mockito's `verify(mock).call()` to MockK's `verify { mock.call() }` - MockK's default is
  at least once, so a duplicate call passes; write `verify(exactly = 1)`.
- Agent stubs `spyk(original)` while the class under test holds `original` - the spy is a copy; calls
  through the original are neither stubbed nor recorded.
- Agent sends a Kafka record right after the context starts and waits for the listener - with Boot's
  unset `auto-offset-reset` (Kafka's `latest`) the record is skipped when it beats the partition
  assignment; set `earliest` in the test or wait for assignment.
- Agent asserts a batch with one `KafkaTestUtils.getRecords(consumer)` call - it returns one poll;
  pass the expected count.
- Agent expects a cached context's `@Scheduled` job or listener to keep running while other specs
  use another context - Framework 7 pauses it (`spring.test.context.cache.pause`) and restarts it on
  reuse; set the property in `spring.properties` or as a system property (`application.properties`
  did not apply it).

## Official sources

- [Spring Boot testing](https://docs.spring.io/spring-boot/reference/testing/index.html)
- [Spring Boot Testcontainers support](https://docs.spring.io/spring-boot/reference/testing/testcontainers.html)
- [Spring Framework MockMvc Kotlin DSL](https://docs.spring.io/spring-framework/reference/languages/kotlin/spring-projects-in.html)
- [Kotest Spring extension](https://kotest.io/docs/extensions/spring.html)
- [SpringMockK](https://github.com/Ninja-Squad/springmockk)
- [Testcontainers for Java](https://java.testcontainers.org/)
