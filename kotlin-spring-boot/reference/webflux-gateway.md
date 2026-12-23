# WebFlux and Spring Cloud Gateway

Reactive request pipelines in Kotlin: `WebFilter`s, Spring Cloud Gateway (Server WebFlux) global
and route filters, coroutine filters written with `mono { }`, Spring Security on WebFlux, and tests
that run the real filter chain. Measured on Boot 4.2.0, Spring Cloud 2026.0.0 (Gateway Server
WebFlux 5.1.0), Spring Security 7.2.0, Reactor 3.9.0, kotlinx-coroutines 1.11.0, Kotlin 2.5.0 and
Kotest 6.2.7 (verified 2026-12-03). Filter order, double subscription, timeouts, threads, raw paths, CORS, the
settings table and the JWT rules gave the same results on Boot 4.2.1, Spring Cloud 2026.0.1 (Gateway
5.1.1), Security 7.2.1 and Reactor 3.9.1; what changed is in
[Run Gateway 5.1.1 or later](#run-gateway-511-or-later). An earlier run on Boot 4.1.0, Spring Cloud 2025.1.2 (Gateway
5.0.2) and Security 7.1.0 agreed wherever both measured the same case, except where a statement names
both versions; statements marked "not re-run" keep that earlier measurement. Servlet-side security
(filter chains, webhook filters) is in [security](security.md); coroutine rules that apply everywhere
(cancellation, dispatchers) are in [coroutines](coroutines.md).

Contents: [Where each filter runs](#where-each-filter-runs) ·
[Call the rest of the chain once](#call-the-rest-of-the-chain-once) ·
[Coroutine filters: keep the downstream call outside timeouts and catches](#coroutine-filters-keep-the-downstream-call-outside-timeouts-and-catches) ·
[Gateway defaults that fail quietly](#gateway-defaults-that-fail-quietly) ·
[Run Gateway 5.1.1 or later](#run-gateway-511-or-later) ·
[Raw and decoded paths](#raw-and-decoded-paths) · [CORS with a security chain](#cors-with-a-security-chain) ·
[Reactive security defaults and JWT](#reactive-security-defaults-and-jwt) ·
[Redisson from reactive code](#redisson-from-reactive-code) ·
[Testing the real chain](#testing-the-real-chain) · [Gotchas](#gotchas)

## Where each filter runs

A request passes through three stages:

| Stage | What runs | Ordered by |
|---|---|---|
| 1. `WebFilter` chain | Your `WebFilter` beans and Spring Security's `WebFilterChainProxy` (order `-100`, `WebFluxSecurityConfiguration.WEB_FILTER_CHAIN_FILTER_ORDER`) | `Ordered` / `@Order` among `WebFilter`s |
| 2. `DispatcherHandler` | `RoutePredicateHandlerMapping` picks a route and applies the gateway's CORS configuration | handler-mapping order |
| 3. Gateway chain | `GlobalFilter`s and the route's `GatewayFilter`s, sorted together, ending in the routing filter that calls the backend | `Ordered` among gateway filters |

- **Order numbers do not interleave across stages.** A `GlobalFilter` with order `-200` still runs
  after every `WebFilter`, including Spring Security at `-100`. Consequences:
  - Authentication runs before any `GlobalFilter`. A request rejected with 401 never reaches a
    rate limiter or blocklist written as a `GlobalFilter`.
  - A header added by a `WebFilter` is visible to, and can be removed by, a `GlobalFilter` that
    strips client-supplied headers. Stamp trusted headers in a `GlobalFilter` ordered after the
    strip filter.
- **A `GlobalFilter` gets its order from `Ordered` or from `@Order` on its class.** `@Order` on the
  `@Bean` method that returns a lambda filter is ignored by the gateway's sort (it only reorders the
  injected list): the filter runs at `LOWEST_PRECEDENCE`, after `RouteToRequestUrlFilter` and just
  before the routing filter. A "strip, then stamp" pair silently swaps when only the strip filter is
  such a lambda and the stamp filter has a real order. Two lambda `@Bean`s keep the order of their
  `@Order` values relative to each other, but both move after `RouteToRequestUrlFilter`.
- The authenticated principal reaches `GlobalFilter`s through the Reactor context
  (`ReactiveSecurityContextHolder.getContext()`), not a `ThreadLocal`.
- Responses written in stage 1 (a 401 from Security, a rejection by your own `WebFilter`) skip
  stage 2 entirely, including the gateway's CORS handling ([below](#cors-with-a-security-chain)).

## Call the rest of the chain once

`chain.filter(exchange)` returns `Mono<Void>`. It never emits a value: it **completes empty** (or with an error).
The gateway's `DefaultGatewayFilterChain.filter` is a `Mono.defer`, so building the `Mono` runs
nothing and **each subscription runs every remaining filter again**.

```kotlin
// Wrong: flatMap { chain.filter(...) } completes empty, so switchIfEmpty fires after every
// authenticated request and runs the remaining filters a second time.
ReactiveSecurityContextHolder.getContext()
    .mapNotNull { it.authentication as? JwtAuthenticationToken }
    .flatMap { auth -> chain.filter(withUserHeader(exchange, auth.name)) }
    .switchIfEmpty(chain.filter(exchange))

// Right: choose the exchange first, subscribe to the chain once.
ReactiveSecurityContextHolder.getContext()
    .mapNotNull { it.authentication as? JwtAuthenticationToken }
    .map { auth -> withUserHeader(exchange, auth.name) }
    .defaultIfEmpty(exchange)
    .flatMap { chain.filter(it) }
```

- The second run is easy to miss. The routing filter skips a request already marked as routed, so
  the backend still sees one call, while every remaining filter up to the routing filter (rate limits,
  logging, metrics) runs twice.
- If a filter fails during the duplicate pass, after the response is committed, the server closes
  the connection once the response is written (every time, without a `Connection: close` header). The
  request itself still gets its status; the *next* request on that keep-alive connection can fail with
  "Connection prematurely closed BEFORE response" or a connection reset. How often depends on the
  client and the timing, not on where the failing filter sits: 12–15 of 30 back-to-back requests with
  Reactor Netty or `WebTestClient`, 0–1 of 30 after a 1 ms pause and none after 2 ms or more (three
  runs, macOS). The JDK `HttpClient` showed no failures for GET only because it retries an idempotent
  request once on a closed pooled connection; a POST failed as often (13–15 of 30).
- The same applies to `.then(chain.filter(...))` after another `chain.filter`, and to any
  `Mono<Void>` followed by `switchIfEmpty`/`defaultIfEmpty` that expects a value.
- **Add response headers in `exchange.response.beforeCommit { }`**, registered before
  `chain.filter`. Code chained after the chain (`chain.filter(exchange).then(Mono.fromRunnable { ... })`)
  runs after the body was written when the filter is ordered before `NettyWriteResponseFilter` (`-1`):
  the headers are read-only by then, `add` throws `UnsupportedOperationException`, the client still
  gets the response without the header, and the server closes the keep-alive connection. At order `0`
  and later the same code still works, which is why it breaks only after a reorder. A stub chain that
  returns `Mono.empty()` never commits, so unit specs built on it pass either way; a stub that calls
  `exchange.response.setComplete()` reproduces the exception.

## Coroutine filters: keep the downstream call outside timeouts and catches

Filters written as `mono { ... }.then()` usually suspend on `chain.filter(exchange).awaitSingleOrNull()`.
In a filter ordered before `NettyWriteResponseFilter` (`-1`), that await lasts until the backend's
response has been written to the client, so anything wrapped around it bounds the whole proxied
request. Ordered after it, the await ends when the backend's response headers arrive: a timeout
there still cuts a backend that is slow to answer, but not one that answers at once and streams a
slow body (order `5`, `withTimeout(1000)`, body after 1.5 s: 200 with the full body).

| Wrapped around `chain.filter` | Effect (measured through a real gateway, backend answering after 1.5 s) |
|---|---|
| `withTimeout(1000)` meant for a pre-check | The backend call is cancelled at 1 s; nothing has been written yet, so the client gets the error handler's **500** |
| Plus a `catch (e: Exception)` that calls `chain.filter` again as a fallback | The remaining chain runs a second time; the routing filter skips the already-routed request, so the client gets **200 with an empty body** |
| Plus a fallback that writes an error response (e.g. 429) | A slow but healthy backend is answered with that error |

Compute the decision under the deadline, then act outside it:

```kotlin
override fun filter(exchange: ServerWebExchange, chain: GatewayFilterChain): Mono<Void> =
    mono {
        val allowed =
            try {
                withTimeout(checkTimeoutMs) { checks.isAllowed(exchange) }
            } catch (e: TimeoutCancellationException) {
                failOpen // the operator's stance for a check that could not finish
            } catch (e: CancellationException) {
                currentCoroutineContext().ensureActive() // exchange cancelled (client gone): propagate
                failOpen // a library's CancellationException while the request is live: a failed check
            } catch (e: Exception) {
                failOpen
            }
        if (allowed) {
            chain.filter(exchange).awaitSingleOrNull()
        } else {
            reject(exchange) // a suspend fun that sets the status and awaits the write
        }
    }.then()
```

- `TimeoutCancellationException` is a `CancellationException`; catch it first. Another
  `CancellationException` usually means the request itself is gone (the client disconnected):
  handling it as a failed check runs the failure handling (logging, counters) for a request that is
  gone and, without `ensureActive()`, subscribes to the downstream chain from the cancelled coroutine.
  A blanket `throw e` overshoots the other way: a `CancellationException` raised as an error while the
  request is live (an awaited future that was cancelled) then turns into a 500 instead of following
  the failure stance.
- Await everything inside `mono { }`. If `reject` returned a `Mono` instead of suspending,
  `mono { }` would emit that `Mono` as its value and `.then()` would drop it: the status is set, the
  body is never written, and neither the compiler nor the log warns.
- A bare `mono { }` starts on `Dispatchers.Default`, so the body and the rest of the chain run on that
  pool. `mono(Dispatchers.Unconfined) { }` stays on the calling thread (Spring runs suspend handler
  methods the same way); use it only when the body never blocks
  ([coroutines](coroutines.md#dispatchers-and-blocking-code)). With Spring Security in front, that
  thread is often not the Netty event loop: a `getSession()` that has to create a session continues
  on Reactor's `parallel` threads (`InMemoryWebSessionStore` creates it on `boundedElastic` and
  publishes on `parallel`, from source). Threads measured (Security 7.2.0 and 7.2.1) in a gateway filter that
  reads `ReactiveSecurityContextHolder`, or committing the 401, without a session cookie (a stateless
  gateway never sets one):

  | Security chain | Bearer token | HTTP Basic | Anonymous on a `permitAll` route | 401 for a missing token |
  |---|---|---|---|---|
  | Defaults | `parallel` | `parallel` | `parallel` | `parallel` |
  | `NoOpServerRequestCache` | event loop | `boundedElastic` | `parallel` | `parallel` |
  | `NoOpServerRequestCache` and `NoOpServerSecurityContextRepository` | event loop | not run | event loop | event loop |

  The default request cache calls `getSession()` on every request. The default security context
  repository calls it when something reads the context of a request that is not authenticated yet:
  a filter on a `permitAll` route (the chain stays on the event loop until that read) or the
  missing-token 401. The HTTP Basic password check (`UserDetailsRepositoryReactiveAuthenticationManager`,
  default scheduler) moves the request to `boundedElastic`. Retrieving an existing session did not
  switch (Security 7.1.0, not re-run).
- `runCatching { suspendCall() }` inside the checks has the same problem: it turns the deadline's
  cancellation into a `Result.failure` and runs the failure branch (logging, fallback counters) after
  the deadline already decided. On a `CancellationException` failure, call
  `currentCoroutineContext().ensureActive()` before handling it ([coroutines](coroutines.md#cancellation)).
- Backend timeouts belong to the gateway's HTTP client (`spring.cloud.gateway.server.webflux.httpclient.*`,
  per-route `response-timeout` metadata) and to circuit-breaker time limiters, not to a filter.

## Gateway defaults that fail quietly

Gateway Server WebFlux 5.1.0 and 5.1.1 (5.0.2 behaved the same except where a row names both), measured over
real sockets:

| Setting | Default behaviour |
|---|---|
| Property prefix | Only `spring.cloud.gateway.server.webflux.*` is bound. Routes, `globalcors` or `httpclient` under the old `spring.cloud.gateway.*` are ignored without a warning: no routes, every request 404 |
| `CircuitBreaker` route filter (Resilience4j) | Adds a **1 s** time limiter: a slower backend gets **504** at about 1 s and the backend call is cancelled. Raise it per breaker: `resilience4j.timelimiter.instances.<name>.timeout-duration` |
| `httpclient.response-timeout` | Unset: no gateway-level timeout at all (a 10 s backend still answered 200). Set it, globally or per route (`response-timeout` metadata) |
| `trusted-proxies` | Unset: the backend receives **no** `X-Forwarded-*`/`Forwarded` headers, and client-sent ones are stripped. Set: the gateway adds its own for the immediate peer. When the peer does not match the regex, client-sent ones are stripped (5.1 still adds its own then; 5.0 added none, from the release notes). When it matches, client-sent `X-Forwarded-Host`/`-Proto`/`-Port`/`-Prefix` are **kept and appended to**. Of a client-sent `X-Forwarded-For`, 5.1 keeps each comma-separated entry that matches the regex (`1.2.3.4, 10.4.5.6` with a `127\.0\.0\.1\|10\.\d+\.\d+\.\d+` (peer and entries) pattern arrives as `10.4.5.6,<peer>`; the regex must match the whole address, so `10\.` alone matches nothing); 5.0.2 dropped the whole header unless its whole value matched. A `Forwarded` element survives only when its `for` matches, its `host` and `proto` kept as sent; an element without `for` is always dropped. A real client IP added by an upstream proxy outside the regex is lost, while forged values inside it survive. `.*` keeps every `X-Forwarded-For` entry (`<client value>,<peer>`) and every `Forwarded` element that has a `for`. Use a narrow regex, and do not let backends trust the leftmost entry |

The starter is `spring-cloud-starter-gateway-server-webflux`; the client IP for per-IP limits comes
from a `RemoteAddressResolver` such as `XForwardedRemoteAddressResolver.maxTrustedIndex(n)`, which
counts trusted hops from the right (from the Javadoc, not run).

### Run Gateway 5.1.1 or later

Boot does not manage the Gateway: raise `spring-cloud-dependencies` to 2026.0.1 as well as Boot. Each point
was run on 5.1.0 and 5.1.1 over real sockets:

- **`trusted-proxies` set to a non-blank regex** (CVE-2026-59461, fixed in 5.1.1). With
  `spring.cloud.gateway.server.webflux.forwarded.enabled` at its default `true`, a client of 5.1.0 could add its
  own parameters to the `Forwarded` header the gateway sends, whether or not the peer matched the regex. An MVC
  backend that reads `Forwarded` then took a client-chosen address as `remoteAddr`; one on the default
  `X-Forwarded-*` naming did not. Backend settings: [security](security.md#client-address-behind-a-proxy).
  If no backend reads `Forwarded`, `forwarded.enabled=false` stops sending
  it: `X-Forwarded-For` still arrives, and a backend on `naming=rfc7239` then sees the gateway's address.
- **`LocalResponseCache`, route filter or global** (CVE-2026-123901, fixed in 5.1.1). The key is the route, the
  URI, `Authorization`, the cookies and the headers named in `Vary`, so clients that send neither a cookie nor
  `Authorization` share one entry. On 5.1.0 the second client also received the first one's `Set-Cookie`,
  with or without `Vary: Cookie`. 5.1.1 does not store a response that has `Set-Cookie`: a route whose
  upstream sets a cookie on every response is **never cached**, without a warning.
  `Cache-Control: private` and `no-store` keep a response out of the cache; `no-cache` and `max-age=0` do not.
  When an API key or another header selects the response, the upstream has to name it in `Vary`.
- **`modifyResponseBody` on a gzip response** (CVE-2026-59487, fixed in 5.1.1). 5.1.0 inflated the whole body
  before checking its size and could run out of memory; 5.1.1 stops at
  `spring.http.codecs.max-in-memory-size` (default 256 KB) and answers 500. A valid body above that limit
  gets 500 on both versions, so raise the property for larger ones. A `ByteArray` input is not inflated: the function
  receives the gzip bytes.
- **Beans in route arguments.** `#{@bean}` works in the default restrictive mode; `#{@bean.property}` needs
  `spring.cloud.gateway.server.webflux.restrictive-property-accessor.enabled=false`. With restrictive mode off,
  5.1.1 refuses both forms at startup unless a `Predicate<String>` bean named
  `gatewaySpelBeanAccessPredicate` accepts the bean name; 5.1.0 had no such check.

## Raw and decoded paths

| Accessor | Value for `POST /v1/auth/%6Cogin` |
|---|---|
| `exchange.request.path.pathWithinApplication().value()`, `request.uri.rawPath` | `/v1/auth/%6Cogin` (raw) |
| `PathPattern` matching: Security `pathMatchers`, the gateway `Path=` predicate | segments decoded: matches `/v1/auth/login` |
| Path sent to the backend by the routing filter | raw, as received |

With Spring Security in the chain, its default `StrictServerWebExchangeFirewall` rejects any `;`
with 400 before the matchers, so `;` path parameters reach later filters only when semicolons are
allowed (a `ServerWebExchangeFirewall` bean with `setAllowSemicolon(true)`) or there is no security
chain; `PathPattern` matching then drops them too.

A filter that compares the raw string with a configured path (`path in loginPaths`) disagrees with
the matchers. In the measured case `POST /v1/auth/%6Cogin` passed Security's `permitAll` for the
login route and was forwarded unchanged. A check that compares the raw string, such as a login rate
limit keyed on the path, does not match it, and each encoding variant gets its own key. A backend
that percent-decodes before routing would serve it as the login endpoint (not run here).

Match with the framework's own matcher:
`PathPatternParser.defaultInstance.parse(pattern).matches(request.path.pathWithinApplication())`.
For a key or a counter, build the value from the same decoded segments:

```kotlin
fun normalizedPath(request: ServerHttpRequest): String =
    request.path.pathWithinApplication().elements().joinToString("") { element ->
        if (element is PathContainer.PathSegment) element.valueToMatch() else element.value()
    }
```

It joins decoded segments, so an encoded slash (`%2F`) becomes `/` here while `PathPattern` keeps it
inside one segment; Security's default firewall rejects `%2F`, so this differs only where encoded
slashes are allowed. Keep the raw path for audit logs.

## CORS with a security chain

The gateway applies `spring.cloud.gateway.server.webflux.globalcors` in `RoutePredicateHandlerMapping`
(stage 2). A response written by Spring Security in stage 1 carries no CORS headers, so a browser
client cannot read a 401 and reports a CORS error instead (an expired token looks like a network
failure). Preflights are affected too unless Security lets `OPTIONS` through: with `anyExchange`
`authenticated` and no `cors { }`, a preflight gets 401 without CORS headers. When `OPTIONS` is
permitted, preflights reach stage 2 and get the gateway's CORS answer.

Apply the same configuration in the security chain, which runs its CORS filter before
authentication:

```kotlin
@Bean
fun securityWebFilterChain(http: ServerHttpSecurity, globalCors: GlobalCorsProperties): SecurityWebFilterChain =
    http {
        cors {
            configurationSource =
                UrlBasedCorsConfigurationSource().apply { setCorsConfigurations(globalCors.corsConfigurations) }
        }
        authorizeExchange { authorize(anyExchange, authenticated) }
        oauth2ResourceServer { jwt { } }
    }
```

- `http { }` needs `import org.springframework.security.config.web.server.invoke` (the reactive DSL;
  the servlet one is in `...annotation.web`). The source type is
  `org.springframework.web.cors.reactive.CorsConfigurationSource`, not the servlet `web.cors` one.
- Routed responses still carry one `Access-Control-Allow-Origin`: `DefaultCorsProcessor` skips a
  response that already has one.
- Preflights are now answered by the security chain (200 with CORS headers), so `OPTIONS` need not be
  permitted. A disallowed origin is rejected with 403 before authentication.
- Only the global configurations are copied, at startup. Per-route `cors` metadata is not: where a
  global pattern such as `/**` also covers the route, the security chain rejects an origin that only
  the route allows with 403 (other pattern layouts not run). A refresh that changes `globalcors`
  (`POST /actuator/refresh` with Spring Cloud Context) is not reflected either: the gateway's own CORS
  picks it up on the next route refresh, but the security chain still holds the startup copy and
  answers first, so the old origin keeps passing (routed 200, 401, preflight) and the new one gets 403
  (measured for a changed `allowed-origins` value; adding or removing a pattern key not run).

If origins change at runtime, give the chain a source that copies again on `RefreshRoutesResultEvent`
(the gateway publishes it after a config refresh too):

```kotlin
/** Copies `globalcors` again whenever the gateway refreshes its routes (a config refresh does that too). */
class GlobalCorsSource(private val globalCors: GlobalCorsProperties) :
    CorsConfigurationSource, ApplicationListener<RefreshRoutesResultEvent> {
    @Volatile private var delegate = copy()

    private fun copy() = UrlBasedCorsConfigurationSource().apply { setCorsConfigurations(globalCors.corsConfigurations) }

    override fun getCorsConfiguration(exchange: ServerWebExchange): CorsConfiguration? =
        delegate.getCorsConfiguration(exchange)

    override fun onApplicationEvent(event: RefreshRoutesResultEvent) {
        delegate = copy()
    }
}

@Bean
fun globalCorsSource(globalCors: GlobalCorsProperties): GlobalCorsSource = GlobalCorsSource(globalCors)

@Bean
fun securityWebFilterChain(http: ServerHttpSecurity, corsSource: GlobalCorsSource): SecurityWebFilterChain =
    http {
        cors { configurationSource = corsSource }
        authorizeExchange { authorize(anyExchange, authenticated) }
        oauth2ResourceServer { jwt { } }
    }
```

Imports: `org.springframework.cloud.gateway.event.RefreshRoutesResultEvent`,
`org.springframework.web.cors.reactive.CorsConfigurationSource` and `UrlBasedCorsConfigurationSource`,
`org.springframework.web.cors.CorsConfiguration`. Per-route `cors` metadata is still not copied.

The `@Bean` alone already does it: the reactive chain's CORS support is on unless the chain calls
`cors { disable() }`, and without a `configurationSource` it uses the `CorsConfigurationSource` bean
(`ServerHttpSecurity.CorsSpec`, from source). A chain with no `cors { }` and `GlobalCorsSource` as a
bean answered like the one above, refresh included (Security 7.2.0 and 7.2.1). The flip side: a
`CorsConfigurationSource` bean declared for any other purpose is applied by the security chain too.

## Reactive security defaults and JWT

Measured on Spring Security 7.2.1 (and earlier on 7.1.0 and 7.2.0, same results) with `oauth2ResourceServer { jwt { } }`:

- **CSRF is on unless you disable it.** Requests that carry a bearer token skip it, so authenticated
  calls work, but a token-less `POST` to a `permitAll` route (login, token refresh, a webhook) gets
  **403** `text/plain` "Access Denied" before it reaches the route. A stateless bearer-token gateway
  sets `csrf { disable() }`.
- **`permitAll` does not shield a route from a bad bearer token.** The bearer filter runs before
  authorization: an expired or unreadable `Authorization: Bearer ...` on a `permitAll` route gets
  **401** `invalid_token`. Only a request without a bearer token passes. Clients must not attach a
  stale token to login or refresh calls (or give those paths a chain without `oauth2ResourceServer`).
- **A decoder you build yourself checks neither `iss` nor `aud`.** Besides the signature, its default
  validator (`JwtValidators.createDefault()`, Security 7.2) checks only `exp`/`nbf` (60 s clock
  skew: expired 30 s ago passes, 90 s ago fails; a token without `exp` never expires), a `typ` header of `JWT` or none, and the
  client-certificate thumbprint of a token bound with `cnf.x5t#S256` (401 when the request has no
  client certificate).
  `NimbusReactiveJwtDecoder.withJwkSetUri(...).build()` accepted a wrong and a missing `aud` and a
  foreign `iss` (200), also with `spring.security.oauth2.resourceserver.jwt.audiences` and `issuer-uri`
  set: those configure only Boot's own decoder bean, never yours. Set the validators on each decoder:
  `decoder.setJwtValidator(DelegatingOAuth2TokenValidator(JwtValidators.createDefaultWithIssuer(issuer), JwtClaimValidator<List<String>>(JwtClaimNames.AUD) { aud -> expectedAudience in aud }))`
  (wrong or missing `aud` then 401 "The aud claim is not valid"). The audience advice in
  [security](security.md#jwt-resource-server) applies the same way.
- **RFC 9068 access tokens (`typ: at+jwt`) get 401 from every default decoder**, Boot's own included
  ("the given typ value needs to be one of [JWT]"). `createDefaultWithValidators` adds the default
  `typ` check only when the list has no `JwtTypeValidator`, so pass one that accepts the RFC 9068
  forms as well:

  ```kotlin
  decoder.setJwtValidator(
      JwtValidators.createDefaultWithValidators(
          JwtTypeValidator("JWT", "at+jwt", "application/at+jwt").apply { setAllowEmpty(true) },
          JwtIssuerValidator(issuer),
          JwtClaimValidator<List<String>>(JwtClaimNames.AUD) { aud -> expectedAudience in aud },
      ),
  )
  ```

  For an issuer that sends only RFC 9068 tokens, `JwtValidators.createAtJwtValidator()` builds the
  whole profile instead: `typ` must be `at+jwt` or `application/at+jwt` (plain `JWT` and a missing
  `typ` get 401), and the profile's claims such as `exp`, `jti` and `client_id` must be present.
  `.issuer(...)` and `.audience(...)` are required (`build()` throws without them); `.clientId(...)`
  is optional, and without it `client_id` only has to be present.

- **Several issuers:** `JwtIssuerReactiveAuthenticationManagerResolver.fromTrustedIssuers(...)` builds
  each decoder with `ReactiveJwtDecoders.fromIssuerLocation`, which requires issuer metadata: OIDC
  discovery or RFC 8414 authorization-server metadata (it tries `{issuer}/.well-known/openid-configuration`
  and two host-relative well-known paths). A JWK-set-only issuer then fails with 500 (an
  `IllegalArgumentException`, not 401), and every token retries discovery because the failure is not
  cached. For backends that publish only a JWK set, use the
  constructor with your own lookup (an allowlist map from `iss` to a
  `JwtReactiveAuthenticationManager` built with `NimbusReactiveJwtDecoder.withJwkSetUri(...)`).
  An unknown issuer then yields an empty `Mono` and a 401. Each manager's decoder needs its own
  validators (above).
- **JWK fetch timeouts:** without `.webClient(...)` the decoder uses `WebClient.create()`, which has no
  response timeout (a JWK endpoint that never answered was still pending when the client gave up at
  65 s). Pass a `WebClient` built from the injected `WebClient.Builder` with a
  `ReactorClientHttpConnector` whose `HttpClient` sets a connect timeout and a `responseTimeout`
  ([http-clients](http-clients.md)). Boot 4 defines that builder bean in `spring-boot-webclient`
  (`spring-boot-starter-webclient`); the gateway starter alone does not bring it, so require it or
  build one with `WebClient.builder()`. A fetch that times out fails the request with 500 ("Could not
  obtain the keys" in the log), on a `permitAll` route too when the request carries a bearer token.
- **Unknown `kid` refetches every time** (Spring Security 7.2.0 and 7.2.1: 5 tokens with random `kid`s made 5
  JWK-set requests, with Boot's decoder and with a hand-built one; `ReactiveRemoteJWKSource.get` re-downloads the set whenever the cached one has no
  matching key, with no cooldown). Tokens carrying a valid `iss` and random `kid`s make one JWK-set request each,
  and a rate limiter written as a `GlobalFilter` never sees them (they fail in stage 1). Limit before
  authentication (a `WebFilter` ordered before `-100`) or supply a JWK source with a refresh cooldown
  (`NimbusReactiveJwtDecoder.withJwkSource`) where that matters.

## Redisson from reactive code

For projects that use Redisson (4.8.0 and 4.9.0, run against one Redis 8 node):

- **The reactive key scan ignores `limit`.** `redisson.reactive().keys.getKeys(KeysScanOptions.defaults().pattern("k:*").limit(5))`
  returned all 50 matching keys; the synchronous `keys` returned 5. Cut the `Flux` with `.take(5)`.
- **A value the codec cannot decode is not an outage.** With `JsonJackson3Codec`, a value written by
  another tool made the reactive `get()` fail with Jackson's `StreamReadException` and the synchronous one with a
  `RedisException` caused by it; a server that was down gave `RedisConnectionException`. Look for
  `tools.jackson.core.JacksonException` in the cause chain before you report Redis as unavailable. The next
  command on the same client worked.
- One such value fails a whole synchronous multi-key read (`buckets.get(...)`) and a whole batch, although
  the batch's other commands ran: a write in it was applied.

## Testing the real chain

Unit specs that construct one filter and stub `GatewayFilterChain` cannot see the defects above.

- **Count subscriptions, not calls.** A stub that counts calls to `filter(...)` misses a Mono that is
  built once and subscribed twice (a reused `val`, a `retry`, a fallback that resubscribes). Model
  the real chain:

```kotlin
class CountingChain(private val downstream: () -> Mono<Void> = { Mono.empty() }) : GatewayFilterChain {
    val runs = AtomicInteger()

    override fun filter(exchange: ServerWebExchange): Mono<Void> =
        Mono.defer {
            runs.incrementAndGet()
            downstream()
        }
}
```

- **Test the authenticated branch without a context** by writing the authentication into the
  Reactor context:
  `filter.filter(exchange, chain).contextWrite(ReactiveSecurityContextHolder.withAuthentication(JwtAuthenticationToken(jwt, emptyList())))`.
  The two-argument `JwtAuthenticationToken` constructor marks the token authenticated.
- **One spec through the real chain**, with a backend stub on a real socket. Slow and failing
  backends, duplicate runs and CORS on 401 only show up here. The application's security chain must
  let `/api/**` through: with the security starters and no chain of your own, Boot's default
  security answers 401.

```kotlin
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
class GatewayChainSpec : BehaviorSpec() {
    @LocalServerPort
    private var port: Int = 0

    init {
        extensions(SpringExtension())
        afterSpec { backend.disposeNow() }

        given("a backend slower than the filter's check deadline") {
            then("the client still gets the full response") {
                val result =
                    WebTestClient.bindToServer().baseUrl("http://localhost:$port")
                        .responseTimeout(Duration.ofSeconds(10)).build()
                        .get().uri("/api/slow").exchange().returnResult(String::class.java)
                result.status shouldBe HttpStatus.OK
                result.responseBody.collectList().awaitSingle().joinToString("") shouldBe "done"
            }
        }
    }

    companion object {
        private val backend: DisposableServer =
            HttpServer.create().host("127.0.0.1").port(0).route { routes ->
                routes.get("/api/slow") { _, response ->
                    response.sendString(Mono.delay(Duration.ofMillis(1500)).map { "done" })
                }
            }.bindNow()

        @JvmStatic
        @DynamicPropertySource
        fun route(registry: DynamicPropertyRegistry) {
            registry.add("spring.cloud.gateway.server.webflux.routes[0].id") { "stub" }
            registry.add("spring.cloud.gateway.server.webflux.routes[0].uri") { "http://127.0.0.1:${backend.port()}" }
            registry.add("spring.cloud.gateway.server.webflux.routes[0].predicates[0]") { "Path=/api/**" }
        }
    }
}
```

- **Keep each list element in one property source.** Boot binds an indexed list from the
  highest-precedence source that has any element of it. With `issuers[0].issuer` in
  `@SpringBootTest(properties = ...)` and `issuers[0].jwks-uri` in a `@DynamicPropertySource`, the
  bound element had only `jwks-uri`, and an `issuers[1]` set only in the annotation was dropped: the
  whole list came from the dynamic source. Put the whole list in one source.
- Class-annotation arguments do not see companion members by simple name:
  `@SpringBootTest(properties = ["x=$C"])` with `C` in the spec's companion is an unresolved
  reference, private or not. Qualify it (`GatewayChainSpec.C`) or declare the const at top level.
- Kotest 6: `override fun extensions()` does not compile (it is final); call `extensions(...)` in
  `init`, or use `@ApplyExtension` ([testing](testing.md#kotest-specs-with-spring)).
- Give each case its own client identity (for example its own `X-Forwarded-For` when the
  `RemoteAddressResolver` trusts it) so per-IP limits in one spec do not leak between cases.

## Gotchas

- Agent orders a `GlobalFilter` at `-200` "before Spring Security" - order numbers do not cross from the gateway chain to `WebFilter`s; Security always runs first.
- Agent puts `switchIfEmpty(chain.filter(exchange))` after a branch that already called `chain.filter` - `Mono<Void>` never emits a value, so the remaining filters run twice.
- Agent wraps `chain.filter(...).awaitSingleOrNull()` in `withTimeout` meant for a pre-check - every slower backend response is cut off: a 500, or an empty 200 when a catch-all fallback re-runs the chain.
- Agent's fallback calls `chain.filter` again from `catch (e: Exception)` - backend connection errors and timeouts re-run the chain (an HTTP 5xx answer does not), and cancellation is caught too.
- Agent compares `pathWithinApplication().value()` with a configured path - percent-encoded variants pass the matchers and reach the backend but skip the check.
- Agent configures `globalcors` and expects CORS on Security's 401 - stage 1 responses never reach the gateway's CORS handling; add `cors { }` to the security chain.
- Agent copies `globalcors` into the security chain and later changes the origins with `/actuator/refresh` - the gateway refreshes, the chain keeps the startup copy and answers first; copy again on `RefreshRoutesResultEvent`.
- Agent declares a `CorsConfigurationSource` bean for another purpose in a reactive security app - the security chain applies it even without `cors { }`.
- Agent switches to `NoOpServerRequestCache` to keep gateway filters on the event loop under HTTP Basic - the default password check has already moved the request to `boundedElastic`; it works for bearer tokens, and for anonymous requests only with `NoOpServerSecurityContextRepository` as well.
- Agent imports `org.springframework.security.config.annotation.web.invoke` in a WebFlux app - that is the servlet DSL; use `org.springframework.security.config.web.server.invoke`.
- Agent uses `fromTrustedIssuers` with JWK-set-only issuers - it requires OIDC discovery or RFC 8414 metadata; build the managers with the constructor.
- Agent puts `@Order` on the `@Bean` method of a lambda `GlobalFilter` - the gateway ignores it and runs the filter last, just before routing.
- Agent adds response headers after the chain (`chain.filter(exchange).then(Mono.fromRunnable { })`) - before `NettyWriteResponseFilter` the response is already committed; use `beforeCommit`.
- Agent copies routes or CORS under `spring.cloud.gateway.*` from older docs - Gateway 5.0 and 5.1 bind only `spring.cloud.gateway.server.webflux.*`; the old keys are ignored silently.
- Agent adds the `CircuitBreaker` route filter without a time limiter setting - every backend slower than 1 s gets 504.
- Agent sets `trusted-proxies: ".*"` - client-sent `X-Forwarded-*` values are kept and appended, so the leftmost entry is attacker-controlled.
- Agent leaves CSRF on in a bearer-token gateway - token-less POSTs to `permitAll` routes (login) get 403.
- Agent builds per-issuer decoders with `withJwkSetUri(...).build()` and relies on `audiences` - hand-built decoders check neither `iss` nor `aud`; set the validators.
- Agent expects RFC 9068 `at+jwt` access tokens to pass the default validators - every default decoder accepts only `typ` `JWT` or none; pass a `JwtTypeValidator` that allows `at+jwt` and `application/at+jwt`.
- Agent relies on a `GlobalFilter` rate limiter to protect JWT verification - requests with unknown `kid`s fail before it and each one refetches the JWK set.
- Agent returns a `Mono` from inside `mono { }` instead of awaiting it - `.then()` drops the value, so that `Mono` is never subscribed and its body is never written.
- Agent stubs `GatewayFilterChain` with a counter on calls - a Mono built once and subscribed twice counts once; count inside `Mono.defer`.
- Agent splits one list element between `@SpringBootTest(properties)` and `@DynamicPropertySource` - the list binds from one source and the element loses fields.
- Agent raises Boot and expects the Gateway fixes with it - Spring Cloud has its own BOM; raise `spring-cloud-dependencies` too and check the resolved Gateway version.
- Agent enables `LocalResponseCache` on a route whose upstream sets cookies - Gateway 5.1.0 hands one client's cookie to the next, 5.1.1 never caches the route; strip the cookie upstream only if the response is the same for every caller (or `Vary` names the header that selects it), otherwise leave the route uncached.
- Agent passes `limit` to Redisson's reactive `getKeys` - it is ignored and every match is returned; use `take(n)`.
- Agent treats every Redisson exception as "Redis is down" - an undecodable value fails too; check the cause chain for `JacksonException`.

## Official sources

- [Spring Cloud Gateway reference](https://docs.spring.io/spring-cloud-gateway/reference/)
- [Spring Security reactive resource server](https://docs.spring.io/spring-security/reference/reactive/oauth2/resource-server/jwt.html)
- [Spring Security reactive CORS](https://docs.spring.io/spring-security/reference/reactive/integrations/cors.html)
- [Spring Framework: WebFlux request mapping (URI patterns)](https://docs.spring.io/spring-framework/reference/web/webflux/controller/ann-requestmapping.html)
