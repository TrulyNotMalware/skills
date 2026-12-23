# Outbound HTTP clients

Calling other services from Spring Boot 4.2 with `RestClient`, HTTP interface clients, or
`WebClient`, in Kotlin. Module names, property names, and defaults below were re-read from the Boot
4.2.1 jars; behavior marked 7.1.0 was run on Framework 7.1.0 with Boot 4.2.0, 7.1.1 with Boot 4.2.1.

Contents: [Choose the client](#choose-the-client) ·
[Always start from the Boot-configured builder](#always-start-from-the-boot-configured-builder) ·
[Calling and handling responses](#calling-and-handling-responses) ·
[HTTP interface clients](#http-interface-clients) ·
[Retries, rate limits, and non-idempotent calls](#retries-rate-limits-and-non-idempotent-calls) ·
[Consuming streams (SSE, NDJSON, long bodies)](#consuming-streams-sse-ndjson-long-bodies) ·
[Logging and secrets](#logging-and-secrets) · [Testing](#testing) · [Gotchas](#gotchas)

## Choose the client

| Client | Use when | Starter |
|---|---|---|
| `RestClient` | Blocking stack (MVC, virtual threads, JPA). Default choice | `spring-boot-starter-restclient` |
| HTTP interface (`@HttpExchange` + `@ImportHttpServices`) | Several endpoints of one API; you want a typed Kotlin interface instead of call-site URIs | same (uses `RestClient` underneath by default) |
| `WebClient` | Reactive or coroutine code that must not block (`awaitBody`) | `spring-boot-starter-webclient` |
| Vendor SDK (Slack, AWS, ...) | The vendor maintains auth, pagination, rate-limit handling | vendor artifact; check its own retry/timeout defaults |

`WebClient` buffers a response body in memory up to 256 KB by default (codec `maxInMemorySize`); a
larger JSON document fails (through `retrieve()` as a `WebClientResponseException` whose cause is
`DataBufferLimitException`; a 380 KB array on 4.2.0 and 4.2.1, measured). Raise it deliberately with
`spring.http.codecs.max-in-memory-size` (applies to the injected `WebClient.Builder`; `1MB` let the same
response through) or on the builder's codecs, or stream the response, rather than removing the limit.

Boot 4 split client support into these starters; `spring-boot-starter-webmvc` alone does not
auto-configure `RestClient.Builder` (no such bean on 4.2.0 and 4.2.1, measured).

`RestTemplate` is deprecated for removal since Framework 7.1 (`@Deprecated(since = "7.1", forRemoval
= true)` in the jar), and Boot 4.2 deprecated `RestTemplateBuilder`, its customizers and
`TestRestTemplate` (release notes). Do not add new `RestTemplate` code; migrate when the task touches
it.

## Always start from the Boot-configured builder

```kotlin
@Configuration
class PricingClientConfig {
    @Bean
    fun pricingRestClient(builder: RestClient.Builder, props: PricingProperties): RestClient =
        builder
            .baseUrl(props.baseUrl.toString())
            .defaultHeader(HttpHeaders.ACCEPT, MediaType.APPLICATION_JSON_VALUE)
            .build()
}
```

- **Inject `RestClient.Builder`; do not call `RestClient.create()` or `RestClient.builder()`.** The
  static factories ignore everything Boot configures: `spring.http.clients.*` timeouts, the
  application's Jackson 3 mapper (with the Kotlin module and your customizations), observation
  (`http.client.requests` metrics and `traceparent` propagation), and `RestClientCustomizer` beans.
- **There is no default timeout.** Neither `spring.http.clients.connect-timeout` nor `read-timeout` has
  a default, and a statically built client uses a request factory without a read timeout: a stalled
  server blocks the calling thread forever. Set both, globally or per client:

```yaml
spring:
  http:
    clients:
      connect-timeout: 2s
      read-timeout: 5s
```

  On the `jdk` transport (Boot's choice when no Apache, Jetty or Reactor client is on the classpath)
  the read timeout is a deadline for the whole exchange, body download included, so a 5 s value also
  cuts off any response that takes longer to stream ([consuming streams](#consuming-streams-sse-ndjson-long-bodies)).

  `spring.http.client.*` (singular) is the deprecated Boot 3 prefix and is **silently ignored** in
  4.1.1, 4.2.0 and 4.2.1 (no binding, no warning; verified: a singular `read-timeout=1s` did not time out a
  4 s stall). It is still listed in the 4.2.1 metadata as deprecated, so an IDE may complete it. Use
  `spring.http.clients.*`.
- A client that needs different settings still starts from the injected builder. A new request factory
  does **not** inherit the configured timeouts or SSL; build it from the injected
  `ClientHttpRequestFactoryBuilder` with adjusted `HttpClientSettings`, and for a TLS bundle alone use
  `RestClientSsl` (`builder.apply(ssl.fromBundle("partner"))`).
- **The transport depends on the classpath.** Boot picks the request factory in this order: Apache
  HttpClient → Jetty → Reactor Netty → JDK `HttpClient` → simple JDK. Adding `spring-boot-starter-webclient`
  (Reactor Netty) or an Apache dependency for something else silently changes the transport of every
  `RestClient`, with different pooling, redirect, and timeout behavior (verified on 4.1.1, 4.2.0 and 4.2.1:
  webclient on the classpath → `ReactorClientHttpRequestFactory`; `httpclient5` →
  `HttpComponentsClientHttpRequestFactory`; neither → `JdkClientHttpRequestFactory`).
  Pin it with `spring.http.clients.imperative.factory` (`http-components`, `jetty`, `reactor`, `jdk`,
  `simple`) and re-check after dependency changes.
- **Apache HttpClient 5 resends a 429 or 503 once on its own.** When the transport is
  `http-components` (detected or pinned), Boot 4.2 keeps Apache's default retry strategy: the request
  goes out a second time after `Retry-After` or 1 s, for POST and PUT as well as GET, whenever the body
  is repeatable (JSON objects, `String`, `ByteArray` and no body all were; a streaming
  `body { out -> ... }` lambda was not). 500 and 502 were sent once, and the `jdk` and `simple`
  transports never resent (Boot 4.2.0 and 4.2.1, httpclient5 5.6.5, hits counted on a local server). The wait
  ignores the read timeout: `Retry-After: 6` with `read-timeout: 1s` blocked the caller 6 s. So a
  POST that saw a 503 may have run twice upstream, and a `@Retryable(maxRetries = 2)` on 503 sends 6
  requests, not 3. A test library can bring Apache in for tests only (`wiremock-spring-boot` 4.4.3
  put `httpclient5` on the test classpath, so tests ran on `http-components` and the application on
  `jdk`). Turn it off with a customizer (applied whether Apache was detected or pinned):

```kotlin
@Configuration
class ApacheClientConfig {
    @Bean
    fun noApacheRetries() = ClientHttpRequestFactoryBuilderCustomizer<HttpComponentsClientHttpRequestFactoryBuilder> { builder ->
        builder.withHttpClientCustomizer { it.disableAutomaticRetries() }
    }
}
```

  (`ClientHttpRequestFactoryBuilderCustomizer` is in `org.springframework.boot.http.client.autoconfigure`,
  the builder in `org.springframework.boot.http.client`.)
  `disableAutomaticRetries()` removes Apache's I/O retry too: a GET on a pooled connection that
  the server had closed failed with `NoHttpResponseException` instead of being resent (through
  `RestClient` on Boot 4.2.0 and 4.2.1: `ResourceAccessException`; default client: 200 after one resend;
  httpclient5 5.6.5). To drop only the 429/503 resend, keep the retry executor and refuse
  status-code retries; with this bean a POST answered 503 was sent once and that GET was still
  resent:

```kotlin
@Configuration
class ApacheStatusRetryConfig {
    @Bean
    fun noApacheStatusRetries() = ClientHttpRequestFactoryBuilderCustomizer<HttpComponentsClientHttpRequestFactoryBuilder> { builder ->
        builder.withHttpClientCustomizer {
            it.setRetryStrategy(object : DefaultHttpRequestRetryStrategy() {
                override fun retryRequest(response: HttpResponse, execCount: Int, context: HttpContext) = false
            })
        }
    }
}
```

  (`DefaultHttpRequestRetryStrategy` is in `org.apache.hc.client5.http.impl`, `HttpResponse` in
  `org.apache.hc.core5.http`, `HttpContext` in `org.apache.hc.core5.http.protocol`.)
- Redirects: decide per API (`spring.http.clients.redirects` = `follow-when-possible` (default),
  `follow`, or `dont-follow`; per group under `spring.http.serviceclient.<group>.redirects`). With
  `dont-follow` the 3xx response is returned to the caller (not an error). For authenticated calls, `dont-follow` avoids sending
  credentials to wherever a redirect points.
- Keep one `RestClient` bean per remote service (base URL, auth, timeouts), not one per call.

## Calling and handling responses

```kotlin
val price: Price = restClient.get()
    .uri("/prices/{sku}", sku)
    .retrieve()
    .body<Price>()                  // reified Kotlin extension; returns Price?
    ?: throw IllegalStateException("Empty body for $sku")

val items: List<Item> = restClient.get().uri("/items").retrieve().body<List<Item>>().orEmpty()
```

- Use the reified `body<T>()` extension (`org.springframework.web.client.body`) for generic types
  instead of `ParameterizedTypeReference`. It returns a **nullable** `T?` (an empty body is `null`);
  decide explicitly what an empty body means.
- `retrieve()` throws for error statuses: `HttpClientErrorException` (4xx) and
  `HttpServerErrorException` (5xx), both `RestClientResponseException` with status, headers, and body.
  I/O problems while sending the request or waiting for the response, timeouts included, surface as
  `ResourceAccessException`. An `IOException` while the body is converted (`retrieve().body(...)`,
  `bodyTo(...)` inside `exchange { }`) is wrapped in a plain `RestClientException` instead (Framework
  7.1.0 bytecode; measured for an interrupted read, below). Handle these categories differently (4xx:
  usually not retryable; 5xx and I/O: maybe, see below), and match a body-read failure by its cause.
- Map remote failures into your own errors at the client boundary with
  `.onStatus({ it.is4xxClientError }) { _, response -> throw PartnerRejected(response.statusCode, response.body.readAllBytes().decodeToString()) }`
  or a `try`/`catch` around the call. The first matching `onStatus` handler wins and the default error
  handling is **skipped**. A handler that returns instead of throwing lets the error response through
  as if it were a success. Measured on Framework 7.1.0 and 7.1.1 (`jdk` and `simple` transports) against a 404:
  if the handler read the body (to log it), `.body<T>()` returned `null` with no exception; if it did
  not, the error body was parsed as `T` and failed with `RestClientException` ("Error while extracting
  response") or `UnknownContentTypeException`. With `RestClient.Builder.bufferContent { _, _ -> true }`
  a handler that reads the body changes nothing: `body<String>()` returned the error body as data,
  and other types failed as above. An error body that happens to fit `T` would come back as
  data (not run). Throw a meaningful exception from the handler. Do not let a downstream 404 become your
  API's 404 by accident, or a downstream 500 your 500 without a decision.
- `.exchange { request, response -> ... }` gives full control, but then status handling is yours.
- **A 2xx status is not always success.** Some APIs report failures in a 200 body (Slack Web API
  returns `{"ok": false, "error": "..."}`; GraphQL servers commonly return `errors` with 200). Check the
  provider's error field at the client boundary and classify by its error code, not only by HTTP status;
  a rate limit reported in the body is retryable after the advertised delay, an invalid argument is not.
- **Do not turn an upstream failure into an empty result.** Returning `emptyList()` on 403/429/5xx makes
  "nothing found" and "could not ask" look the same to the caller, and a job then records a successful
  run with no data. Throw (or return a result type that says which happened).
- These Kotlin extensions are convenience helpers, **not** suspend adapters. `RestClient` blocks.
  For concurrent calls from coroutines use `WebClient` with `awaitBody()`, or offload explicitly
  ([coroutines](coroutines.md#structured-concurrency)).

## HTTP interface clients

```kotlin
@HttpExchange("/orders")
interface OrderApi {
    @GetExchange("/{id}")
    fun get(@PathVariable id: UUID): OrderDto?

    @PostExchange
    fun create(@RequestBody request: CreateOrderRequest): OrderDto
}

@Configuration
@ImportHttpServices(group = "orders", types = [OrderApi::class])
class HttpClientsConfig
```

```yaml
spring:
  http:
    serviceclient:
      orders:
        base-url: https://orders.internal.example.com
        read-timeout: 3s
```

- `@ImportHttpServices` (Framework 7, `org.springframework.web.service.registry`) registers the proxies
  as beans; no manual `HttpServiceProxyFactory` per client. Group settings live under
  `spring.http.serviceclient.<group>.*` and must use the same group name.
- Keep the host out of `@HttpExchange` and in configuration.
- Declare return types honestly in Kotlin: `OrderDto?` if the remote can answer with an empty body.
  **A non-null return type does not protect you:** the interface proxy is a Java dynamic proxy, and
  with an empty body it returns `null` through the non-null `OrderDto` signature without any
  exception (verified on Framework 7.0.9, 7.1.0 and 7.1.1). The `null` then surfaces later as an NPE far from the call.
  Use nullable return types, or `ResponseEntity<OrderDto>` and check the body.
- `suspend`/`Flow` methods need the group to use `WebClient`
  (`@ImportHttpServices(group = "orders", types = [...], clientType = HttpServiceGroup.ClientType.WEB_CLIENT)`).
  The default group client is `RestClient`.
- Per-group auth, interceptors, and error handling belong in a `RestClientHttpServiceGroupConfigurer`
  (or `WebClientHttpServiceGroupConfigurer`) filtered to that group, not in a global
  `RestClientCustomizer` that would add one partner's credentials to every client.

## Retries, rate limits, and non-idempotent calls

- Retry only calls that are safe to repeat: reads, or writes the remote side deduplicates (an
  `Idempotency-Key` header the provider honors). A timed-out POST may have succeeded; retrying it
  blindly duplicates the effect. Record the attempt and reconcile unknown outcomes.
- Framework 7 core retry on the client wrapper bean:

```kotlin
@Component
class PricingGateway(private val pricingRestClient: RestClient) {
    @Retryable(includes = [ResourceAccessException::class, HttpServerErrorException::class], maxRetries = 2, delay = 200, multiplier = 2.0, jitter = 100)
    fun price(sku: String): Price? = pricingRestClient.get().uri("/prices/{sku}", sku).retrieve().body<Price>()
}
```

  Needs `@EnableResilientMethods`; `maxRetries` counts retries after the first call
  ([transactions](transactions.md#optimistic-locking-and-retry)).
- **Know who else retries.** An SDK, a gateway, a service mesh, a message redelivery, or the
  transport itself (Apache HttpClient on 429/503, above) may already retry the same call. Stacked
  retries multiply load (3 × 3 × 3). Check the SDK's behavior before adding your own. Some SDKs retry
  429 for you, others only report it.
- `429 Too Many Requests` and `503` often carry `Retry-After`, either as seconds or as an HTTP date.
  Parse both, fall back to your own back-off for invalid values, and honor it instead of a fixed delay
  (the `@Retryable` example above does not). Still bound the total: a maximum number of attempts or an
  overall deadline, so a permanently throttled call does not retry forever.
- Timeouts are three different things: connect, read, and **waiting for a pooled connection** (Apache
  `connectionRequestTimeout`, Reactor Netty `pendingAcquireTimeout`). A small pool with no acquisition
  timeout queues requests silently.
- Bound concurrency toward a fragile dependency (`@ConcurrencyLimit`, a semaphore, or a bulkhead) so
  a slow dependency cannot occupy every request thread. Virtual threads make threads cheap but do not
  add connections or remote capacity; they make the bound more important, not less. A circuit breaker (for example Resilience4j)
  helps when failures are fast and repeated; for slow-but-alive dependencies, tight timeouts and
  bulkheads matter more.

## Consuming streams (SSE, NDJSON, long bodies)

- **What a read timeout bounds depends on the client** (observed on Framework 7.0.9; the `RestClient`
  rows re-run on 7.1.0 and 7.1.1 with a 1 s timeout: `jdk` cut off a stream sending a byte every 300 ms
  at about 1 s, `simple` and `http-components` read all of it in 3 s):

  | Client | The timeout bounds | Consequence |
  |---|---|---|
  | Raw JDK `HttpClient` (`HttpRequest.timeout()`) | The wait for the response headers only | A body that stalls afterwards blocks forever, with `ofInputStream()` and with `ofString()` |
  | `RestClient` on `simple` or `http-components` | Each socket read | A stall fails after the timeout; a stream that trickles a byte now and then never times out |
  | `RestClient` on `jdk` | The whole exchange, from sending until the body is closed | Also cuts off a healthy long stream (SSE) at the read timeout |

  Give a streaming client its own settings (a separate client or request factory), with an idle limit
  and an overall deadline chosen for the stream.
- **A watchdog that closes the stream does not work on every transport.** Closing the body
  `InputStream` from another thread unblocks a blocked read on raw `HttpClient` (`ofInputStream()`) and
  on `RestClient` with the `jdk` transport: the read throws `IOException: closed`. On `simple` and
  `http-components`, closing the body or the response of a **stalled** stream from another thread
  neither returned nor unblocked the reader (observed on Framework 7.0.9; all three re-run on
  7.1.0 and 7.1.1 with the same result; `jetty` and `reactor` not run). On `jdk`, closing the response instead
  of the body stream left the reader blocked too (7.1.0 and 7.1.1).
  `ClientHttpResponse.close()` reads the rest of the body before closing on the `simple`, `jdk`,
  `http-components` and (from source) `reactor` transports, so a watchdog must close the body stream,
  never the response.
- **Interrupting the reading thread also unblocks an `ofInputStream()` body, and it arrives as an
  `IOException`.** On raw `HttpClient`, the blocked read threw `IOException` (message
  `java.lang.InterruptedException`, cause `InterruptedException`) with the interrupt flag set again
  (JDK 21.0.13 and 25.0.5, platform and virtual threads; that the JDK closes the stream first is from
  the JDK 25 source). `RestClient` on the `jdk` transport, read with
  `retrieve().body(String::class.java)`, surfaced the same chain as
  `RestClientException: Error while extracting response for type [...]` (Framework 7.1.0 and 7.1.1). Inside
  `exchange { }`, the `IOException` from reading the body stream directly becomes a
  `ResourceAccessException`, the type retry policies usually treat as transient, while `bodyTo(...)`
  goes through the same conversion as `retrieve()` and throws `RestClientException`. On the `simple`
  transport, on a platform thread, the interrupt did not unblock the read: the thread was still
  blocked 5 s later, so set a read timeout there (virtual threads and `http-components` not run).
  A `catch` that retries or reports this as a transport failure must check
  `Thread.currentThread().isInterrupted` first; on a platform thread, a retried `send` with the flag
  still set threw `InterruptedException` at once. The kotlin-style skill (exceptions) has the catch
  block.
- Bound what you buffer: maximum line or event size, maximum total size, and build text with a
  `StringBuilder` (not `+=` on a `String` in a loop).
- Close the body on every path (`use { }` on the stream). An abandoned stream holds its connection.
- Where the protocol defines a completion marker (an API's `[DONE]` or `done` event), treat
  end-of-stream without it as a failure, not as a short but complete answer. Plain NDJSON and SSE define
  no such marker; there, completeness has to come from the payload or the API's own contract.

## Logging and secrets

- Never log `Authorization` headers, tokens, or full request/response bodies by default. A logging
  interceptor must redact them.
- A request interceptor that reads the response body consumes it unless it buffers
  (`BufferingClientHttpRequestFactory`), which costs memory for large responses.
- Keep credentials in configuration properties with a redacted `toString()`
  ([kotlin-spring-basics](kotlin-spring-basics.md#configuration-properties)).

## Testing

- `@RestClientTest` (Boot 4: `org.springframework.boot.restclient.test.autoconfigure`, starter
  `spring-boot-starter-restclient-test`) with `MockRestServiceServer` tests a client bean against
  scripted responses. It binds to the Boot-configured `RestClient.Builder`, so clients built from
  static factories are **not** intercepted. Boot 4.2 deprecated only the `RestTemplate` side of this
  support; a `RestClient.Builder` client was intercepted on 4.2.0 and 4.2.1 (measured).
- For timeout and connection behavior, use a real local server (JDK `com.sun.net.httpserver.HttpServer`
  or WireMock) that delays or drops the response. `MockRestServiceServer` does not exercise the
  request factory or timeouts.
- Test the error mapping: 404, 409, 500, an empty body, a malformed body, and a timeout.
- A retry test that scripts "503, then 200" and asserts success proves nothing on the Apache
  transport: Apache absorbs the first 503, so the test passes with `@Retryable` removed (measured:
  1 `@Retryable` attempt, 2 server hits). Assert the number of attempts or server hits, and run the
  test on the transport production uses.

## Gotchas

- Agent writes `RestClient.create()`/`RestClient.builder()` - no Boot timeouts, mapper, or observation; inject `RestClient.Builder`.
- Agent assumes a default timeout - there is none; a stalled server blocks the thread forever.
- Agent configures `spring.http.client.*` in Boot 4 - silently ignored; use `spring.http.clients.*`.
- Agent treats `body<T>()` as non-null - it returns `T?`.
- Agent declares a non-null return type on an HTTP interface method - an empty body returns `null` anyway, with no error.
- Agent retries a non-idempotent POST after a timeout - the first attempt may have succeeded.
- Agent adds retries on top of an SDK or gateway that already retries - load multiplies.
- Agent ignores `Retry-After` on 429/503 - use the server's hint (seconds or HTTP date), with an overall bound.
- Agent adds a dependency that brings Apache HttpClient or Reactor Netty - every `RestClient` switches transport; pin `spring.http.clients.imperative.factory`.
- Agent POSTs through `RestClient` with `httpclient5` on the classpath (directly or through a test library such as `wiremock-spring-boot`) - a 429 or 503 is resent once by Apache, even for POST; refuse status-code retries (or disable automatic retries) with a `ClientHttpRequestFactoryBuilderCustomizer`, or pin another transport.
- Agent tests `@Retryable` against a "503, then 200" stub - on the Apache transport the first 503 never reaches `@Retryable`, and the test passes without it; assert the attempt count.
- Agent writes an `onStatus` handler that reads the body, logs, and returns - on Framework 7.1 `body<T>()` then returns `null` for the error response with no exception (with `bufferContent` on, the error body itself comes back as a `String`); throw a meaningful exception.
- Agent adds new `RestTemplate` code - deprecated for removal since Framework 7.1; use `RestClient`.
- Agent logs request headers including `Authorization` - redact.
- Agent calls a `RestClient` inside `async { }` expecting parallelism - it blocks; use `WebClient` or offload.
- Agent tests timeouts with `MockRestServiceServer` - it never exercises the transport.
- Agent treats every 200 as success for an API that reports errors in the body - check the provider's error field.
- Agent returns an empty list when the upstream call fails - "no data" and "could not ask" become indistinguishable.
- Agent relies on a read timeout for a streaming body - depending on the client it bounds only the headers, only each read (trickles never time out), or the whole stream (long SSE streams are cut off).
- Agent closes the `ClientHttpResponse` from a watchdog thread - on most transports `close()` drains the body first and blocks; closing the body stream unblocked the reader only on the JDK transport.
- Agent treats every `IOException` from a JDK `HttpClient` body read as a transport failure - an interrupt arrives as one, with the flag set again; check `isInterrupted` before retrying or logging.

## Official sources

- [REST clients (RestClient, WebClient, HTTP interface)](https://docs.spring.io/spring-framework/reference/integration/rest-clients.html)
- [Spring Boot: calling REST services](https://docs.spring.io/spring-boot/reference/io/rest-client.html)
- [Framework 7 resilience features](https://docs.spring.io/spring-framework/reference/core/resilience.html)
