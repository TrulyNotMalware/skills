# Caching (Spring Cache, Redis)

`@Cacheable`/`@CachePut`/`@CacheEvict` with Kotlin types on Boot 4.2.0 (Framework 7.1.0, Spring Data
Redis 4.2.0 on Lettuce, Jackson 3.1), Kotlin 2.5.0. Every statement below was run against Boot's
default in-memory cache and a Redis 8 cluster (cluster-mode client), and again on a standalone Redis 8
(the bare `Instant` case only there); only the counts of the asynchronous writes differed. The
serializer, TTL, prefix and transaction rows gave the same results on Boot 4.2.1 (Framework 7.1.1,
Data Redis 4.2.1, standalone Redis 8).
Transaction boundaries themselves are in [transactions](transactions.md#after-commit-side-effects).

Contents: [Which cache you get](#which-cache-you-get) · [Redis defaults](#redis-defaults) ·
[JSON values for Kotlin types](#json-values-for-kotlin-types) ·
[Cache writes and transactions](#cache-writes-and-transactions) · [Testing](#testing) ·
[Gotchas](#gotchas)

## Which cache you get

- Boot 4 configures a cache manager only with the `spring-boot-cache` module on the classpath,
  which `spring-boot-starter-cache` brings. `spring-boot-starter-data-redis` does not bring it, and
  `@EnableCaching` without it fails at startup ("No qualifying bean of type 'CacheManager'",
  Boot 4.2.0).
- With `@EnableCaching` and no cache provider, Boot creates a `ConcurrentMapCacheManager`. It keeps
  the object itself: the second call returns the **same instance**, and mutating that object changes
  the cached entry. Redis returns a deserialized copy on every hit (equal, not identical). Tests on the
  simple cache therefore pass for values that Redis cannot store (below).
- The usual proxy rules apply: a call from the same bean (`this.find(id)`) is not cached. A class
  registered through a `@Bean` method whose methods alone carry `@Cacheable` stays final under
  `plugin.spring` and fails at startup.
- **`null` results are cached** by default: the simple cache allows null values, and
  `spring.cache.redis.cache-null-values` defaults to `true`. For lookups whose row may appear later,
  write `@Cacheable("products", unless = "#result == null")`.
- `@Cacheable` on a `suspend fun` needs `kotlinx-coroutines-reactor` on the classpath. With it the
  returned value is cached, keyed without the continuation (Framework 7.1, both providers): the
  second call did not run the body. Without it the cache stores Kotlin's `COROUTINE_SUSPENDED`
  marker for a call that suspended, and the next call with that key never returns (second call
  hung, cache held `COROUTINE_SUSPENDED`). A body that did not suspend was cached normally, so a
  test whose fake never suspends passes.

- **`@Cacheable(sync = true)` with a `CacheErrorHandler` that swallows errors** (for example
  `LoggingCacheErrorHandler`) hides the method's own exception on Framework 7.1.0: while the cache is
  down, a method that throws `NotFoundException` gives the caller the cache's exception instead.
  7.1.1 throws the method's exception, as does `sync = false` on both.
- **An `AsyncCacheLoader` bean changes behavior between 4.2.0 and 4.2.1** (Caffeine,
  `spring.cache.caffeine.cache-mode=async`). 4.2.0 ignores it; 4.2.1 loads every missing key of a
  plain `@Cacheable` method through it, blocking or `CompletableFuture`, and the annotated method's body
  no longer runs (with `sync = true` it still does). Do not combine a loader bean with `@Cacheable` methods
  that load their own values.

## Redis defaults

Boot's Redis cache configuration (Boot 4.2, Data Redis 4.2):

| Setting | Default | Consequence |
|---|---|---|
| Value serializer | JDK serialization | Values must implement `java.io.Serializable`. A Kotlin `data class` does not, so each call runs the method and then throws `IllegalStateException: Cannot serialize value of type ... without a serializer`; nothing is stored |
| `spring.cache.redis.time-to-live` | unset | Entries never expire (`TTL` returned -1) |
| `spring.cache.redis.key-prefix` | unset | Key is `<cache name>::<key>`, so applications that share a Redis and a cache name read each other's entries. With a prefix: `<prefix><cache name>::<key>` |
| Writes (`put`, `evict`) | asynchronous on Lettuce | The call returns before Redis applies it: on a cluster 13–15 of 20 immediate reads after a `put` missed and 14 of 20 after an `evict` still saw the entry; on a standalone Redis 0–13 and 0–11 of 20, varying by run. On Jedis 0 of 20 missed after a `put` or an `evict` |
| Transactions | not transaction-aware | Evictions and puts are not tied to commit or rollback ([below](#cache-writes-and-transactions)) |
| `null` | cached | Stored as a JDK-serialized marker, also when the value serializer is JSON |

- **A `RedisCacheConfiguration` bean replaces Boot's configuration.** Then `time-to-live`,
  `key-prefix` and `cache-null-values` stop applying (with `time-to-live=60s` set, entries had no TTL
  and used the bean's prefix). Change Boot's defaults through a `RedisCacheManagerBuilderCustomizer`
  that starts from `builder.cacheDefaults()`, as in the snippet below.
- No `spring.cache.redis.*` property switches transaction support or synchronous writes (Boot 4.2
  metadata); both are builder calls.
- `RedisTemplate` calls that get the TTL wrong on Data Redis 4.2.0 without an error (4.2.1 is right):
  `rename` between keys in different cluster slots drops the TTL (`TTL` -1; same slot or standalone
  keeps it), and `expire(key, Expiration.milliseconds(1500), options)` sets 1,500 **seconds**. The
  `expire(key, Duration)` overload was right on both.

## JSON values for Kotlin types

Measured with `data class Product(val id: Long, val name: String)` (no no-arg constructor):

- `GenericJacksonJsonRedisSerializer.builder().build()` writes no type information. The first call
  returns normally; the second reads a `LinkedHashMap` from Redis and the caller throws
  `ClassCastException` (`LinkedHashMap cannot be cast to Product`). Cached lists fail the same way
  when an element is used.
- `RedisSerializer.json()` adds type ids for every class but registers no Kotlin module: the second
  call throws `SerializationException` ("Cannot construct instance of `Product` (no Creators, like
  default constructor, exist)"). Adding default typing with a validator does not change that.
- With default typing, the validator must also allow the collection classes inside values, or reads
  fail with "Could not resolve type id ... Configured `PolymorphicTypeValidator` ... denied":
  `java.util.ArrayList` (from `map`), `java.util.Arrays$ArrayList` (`listOf(a, b)`),
  `java.util.Collections$SingletonList` (`listOf(a)`), `kotlin.collections.EmptyList` (`emptyList()`).
- Data Redis 4.2 writes the type id for final Kotlin classes too (`"@class":"com.example.Product"`).

A method that returns a bare `Instant` does not round-trip with the configuration below: it is stored
as a JSON string without a type id, and the second call throws `ClassCastException: class
java.lang.String cannot be cast to class java.time.Instant`. Return a data class that holds it.

A configuration that round-tripped data classes (an `Instant` field included), lists, `emptyList()` and
`null`, and kept `spring.cache.redis.time-to-live`:

```kotlin
import org.springframework.boot.cache.autoconfigure.RedisCacheManagerBuilderCustomizer
import org.springframework.context.annotation.Bean
import org.springframework.context.annotation.Configuration
import org.springframework.data.redis.serializer.GenericJacksonJsonRedisSerializer
import org.springframework.data.redis.serializer.RedisSerializationContext.SerializationPair
import tools.jackson.databind.jsontype.BasicPolymorphicTypeValidator
import tools.jackson.module.kotlin.KotlinModule

@Configuration(proxyBeanMethods = false)
class CacheConfig {
    @Bean
    fun redisCacheJson(): RedisCacheManagerBuilderCustomizer = RedisCacheManagerBuilderCustomizer { builder ->
        val allowed = BasicPolymorphicTypeValidator.builder()
            .allowIfSubType("com.example.") // packages of the cached types
            .allowIfSubType("java.util.") // collections in cached values
            .allowIfSubType("kotlin.collections.") // emptyList(), emptyMap(), ...
            .build()
        val json = GenericJacksonJsonRedisSerializer.builder()
            .enableDefaultTyping(allowed)
            .customize { it.addModule(KotlinModule.Builder().build()) }
            .build()
        val values = SerializationPair.fromSerializer(json)
        // start from Boot's defaults so that spring.cache.redis.* still applies
        builder.cacheDefaults(builder.cacheDefaults().serializeValuesWith(values))
        // caches named in spring.cache.cache-names were configured before this customizer ran
        builder.configuredCaches.toList().forEach { name ->
            builder.withCacheConfiguration(name, builder.getCacheConfigurationFor(name).get().serializeValuesWith(values))
        }
    }
}
```

Boot applies `spring.cache.cache-names` before the customizers, and each named cache keeps a copy
of the configuration at that point. With `cache-names` set and only the `cacheDefaults` line, the
named caches stayed on JDK serialization and threw on every call, while caches created on demand
used JSON (Boot 4.2.0); the loop above re-configures them.

Keep the validator to the packages you cache: type ids come from data stored in Redis.
`RedisSerializer.json()` calls `enableUnsafeDefaultTyping()` (read from the Data Redis 4.2 bytecode),
which puts no limit on the classes those ids name.

## Cache writes and transactions

Measured with a `@Transactional` method that writes a row and evicts or puts through another bean's
`@CacheEvict`/`@CachePut` method, then commits or throws:

| Shape | Boot default | With `transactionAware()` |
|---|---|---|
| Evict or put through another bean, commit | Applied immediately, before the commit | Applied after the commit |
| Same, rollback | The eviction stays, and the put leaves the **uncommitted** value in the cache | Dropped; the old entry stays |
| `@CacheEvict` on the `@Transactional` method itself, commit | Applied after the commit while the cache advice runs outside the transaction (Boot's transaction configuration with `@EnableCaching`; see below) | Applied after the commit |

```kotlin
import org.springframework.boot.cache.autoconfigure.RedisCacheManagerBuilderCustomizer
import org.springframework.context.annotation.Bean
import org.springframework.context.annotation.Configuration
import org.springframework.data.redis.cache.RedisCacheWriter
import org.springframework.data.redis.connection.RedisConnectionFactory

@Configuration(proxyBeanMethods = false)
class CacheWriteConfig {
    @Bean
    fun redisCacheWrites(connectionFactory: RedisConnectionFactory) = RedisCacheManagerBuilderCustomizer { builder ->
        builder
            .cacheWriter(RedisCacheWriter.create(connectionFactory) { it.immediateWrites() })
            .transactionAware()
    }
}
```

- The last row depends on advisor order. The cache and transaction advisors have the same default
  order, so registration order decides: with your own
  `@EnableTransactionManagement` written above `@EnableCaching`, or on a configuration class
  imported first, the eviction ran inside the transaction, before the commit
  (`@EnableCaching` first, or Boot's transaction configuration: outside it; Framework 7.1.0, simple
  cache). Do not rely on that order: use `transactionAware()`.
- `transactionAware()` wraps each cache in a `TransactionAwareCacheDecorator`: `put`/`evict` inside a
  transaction wait for the commit and are dropped on rollback. `@CacheEvict(beforeInvocation = true)`
  is not deferred: the decorator passes that eviction straight through, and after a rollback the
  entry was gone (Framework 7.1.0, the decorator over a simple cache).
- `immediateWrites()` makes `put`/`evict` return after Redis applied them (0 of 20 immediate reads
  missed). Use it where a read right after the write must see it: evict-then-reload, and tests.
- **A failed asynchronous write is invisible.** With Redis not answering, `@CachePut` and `@CacheEvict`
  returned normally, a registered `CacheErrorHandler` was not called, and nothing was logged at WARN
  (Data Redis 4.2.0 and 4.2.1), so an entry that should have been evicted stays. With
  `immediateWrites()` the caller gets the exception (`QueryTimeoutException`,
  `RedisConnectionFailureException`), or the error handler is called. With `transactionAware()` as well,
  a write inside an outer transaction runs after its commit: the exception then reached the caller past
  the error handler, with the database row already committed.

## Testing

- Test the cache configuration against Redis (Testcontainers), not the simple cache: serialization,
  TTL, JSON typing and the asynchronous writes only show there. Call the method twice and assert one
  invocation and the TTL of the stored key.
- With the default asynchronous writer, "second call hits the cache" right after the first is
  flaky against Redis. Use `immediateWrites()` in that test context, or poll for the key first.

## Gotchas

- Agent caches a Kotlin `data class` in Boot's default Redis cache - JDK serialization rejects it on every call, and simple-cache tests pass.
- Agent leaves `spring.cache.redis.time-to-live` unset - Redis entries never expire.
- Agent defines a `RedisCacheConfiguration` bean to change the serializer - Boot's `spring.cache.redis.*` (TTL, key prefix) stops applying; use a `RedisCacheManagerBuilderCustomizer`.
- Agent builds a JSON serializer without default typing - the second call throws `ClassCastException` (`LinkedHashMap`).
- Agent uses `RedisSerializer.json()` or default typing without the Kotlin module - cached data classes cannot be read back.
- Agent caches a method that returns a bare `Instant` with the typed JSON serializer - the first call works and every cached call throws `ClassCastException` (`String` to `Instant`); return a data class that holds it.
- Agent limits the type validator to the application package - lists from `map`, `listOf` or `emptyList()` fail on read.
- Agent evicts or puts inside `@Transactional` and expects a rollback to undo it - Boot's Redis cache is not transaction-aware; a rollback leaves the uncommitted value cached.
- Agent asserts a cache hit right after a Redis cache write - Data Redis 4.2 writes asynchronously on Lettuce.
- Agent puts `@Cacheable` on a `suspend fun` without `kotlinx-coroutines-reactor` - the cache stores `COROUTINE_SUSPENDED` and the next call with that key hangs.
- Agent sets `spring.cache.cache-names` and changes the serializer only through `cacheDefaults` in a customizer - the named caches keep JDK serialization.
- Agent relies on `transactionAware()` for `@CacheEvict(beforeInvocation = true)` - that eviction is applied at once and survives a rollback.
- Agent mutates an object returned from the simple cache - the cached entry changes with it.
- Agent relies on a `CacheErrorHandler` or an exception to notice failed evictions on Boot's default Redis cache - asynchronous writes report nothing; use `immediateWrites()`.
- Agent caches a lookup that can return `null` - the `null` is cached; add `unless = "#result == null"`.

## Official sources

- [Spring Boot: caching](https://docs.spring.io/spring-boot/reference/io/caching.html)
- [Spring Framework: cache abstraction](https://docs.spring.io/spring-framework/reference/integration/cache.html)
- [Spring Data Redis: Redis cache](https://docs.spring.io/spring-data/redis/reference/redis/redis-cache.html)
