# Security: resource server, filter chains, request signatures

Spring Security 7 on Boot 4.2 for Kotlin services: JWT resource servers, authorization rules,
custom signature-verification filters, and security tests. Behavior re-run on Security 7.2.0 or 7.2.1 (Boot
4.2.0 or 4.2.1) says so. The examples are servlet (`HttpSecurity`); for WebFlux and Spring Cloud Gateway (`ServerHttpSecurity`, filter order, CORS on 401, multi-issuer
reactive JWT) read [webflux-gateway](webflux-gateway.md). Error-response shape for 401/403 is in
[web-errors](web-errors.md#security-errors-are-not-controller-errors); Actuator exposure is in
[config-observability](config-observability.md#actuator-and-health).

Contents: [Filter chain in Kotlin](#filter-chain-in-kotlin) ·
[JWT resource server](#jwt-resource-server) ·
[Authorization beyond URLs](#authorization-beyond-urls) ·
[Custom request-signature filters (webhooks)](#custom-request-signature-filters-webhooks) ·
[Client address behind a proxy](#client-address-behind-a-proxy) ·
[Passwords and secrets](#passwords-and-secrets) · [Testing security](#testing-security) ·
[Gotchas](#gotchas)

## Filter chain in Kotlin

```kotlin
import org.springframework.core.annotation.Order
import org.springframework.security.config.annotation.web.invoke // required for the Kotlin DSL

@Configuration
@EnableMethodSecurity
class SecurityConfig {
    @Bean
    @Order(1)
    fun apiChain(http: HttpSecurity): SecurityFilterChain {
        http {
            securityMatcher("/api/**")
            csrf { disable() }                                  // stateless bearer-token API only
            sessionManagement { sessionCreationPolicy = SessionCreationPolicy.STATELESS }
            authorizeHttpRequests {
                authorize("/api/public/**", permitAll)
                authorize("/api/admin/**", hasAuthority("SCOPE_admin"))
                authorize(anyRequest, authenticated)
            }
            oauth2ResourceServer { jwt { } }
        }
        return http.build()
    }
}
```

- Use the Kotlin DSL (`http { }`). It needs the `org.springframework.security.config.annotation.web.invoke`
  import; without it `http { }` does not resolve and agents fall back to Java-style chains.
- Security 7 has only the lambda/DSL style: `and()`, `authorizeRequests()`, `antMatchers()`,
  `mvcMatchers()`, and `WebSecurityConfigurerAdapter` are gone (still absent from the 7.2.1 jars).
- **Deny by default, across chains.** `anyRequest` inside a chain only covers the requests that chain's
  `securityMatcher` selected. The example chain above secures `/api/**` only; every other path (and
  Actuator) gets no authentication and no security headers from it. Add a last catch-all chain:

```kotlin
@Bean
@Order(Ordered.LOWEST_PRECEDENCE)
fun defaultChain(http: HttpSecurity): SecurityFilterChain {
    http {
        authorizeHttpRequests {
            authorize(DispatcherTypeRequestMatcher(DispatcherType.ERROR), permitAll) // keep error statuses
            authorize("/actuator/health/**", permitAll)
            authorize(anyRequest, denyAll)
        }
    }
    return http.build()
}
```

  (`securityMatcher` selects the chain; `authorize(...)` matchers decide access inside it.) Give the
  `/api/**` chain a lower `@Order` value so it is tried first. Verified (Security 7.1.1, 7.2.0 and 7.2.1):
  with only the `/api/**` chain, `GET /other` reached the controller unauthenticated (200); with the
  catch-all it is 403.
- **Permit the error dispatch in a deny-all chain.** A status set with `sendError` (a filter's 401 or
  413, a `ResponseStatusException` that no exception handler renders, a firewall rejection) is rendered
  by a second dispatch to `/error`.
  That dispatch is matched against the chains again, falls into the catch-all, and is denied: the client
  receives 403 with an empty body instead of the real status (verified on Security 7.1.1, 7.2.0 and 7.2.1). The first
  rule above (`jakarta.servlet.DispatcherType`,
  `org.springframework.security.web.util.matcher.DispatcherTypeRequestMatcher`; the Kotlin DSL has no
  `DispatcherType` overload) restores 401, 413, 503 and the firewall's 400.
- **Several chains:** each chain needs a `securityMatcher`, and chains are tried in `@Order`. A chain
  without a matcher matches every request; if any chain is ordered after it, Security 7 refuses to
  start (`UnreachableFilterChainException`, 7.2.0 and 7.2.1 measured). Put the catch-all chain last, with the
  highest order.
- **CORS** for APIs called from browsers: preflight `OPTIONS` requests carry no token, so CORS must run
  before authentication. Add `cors { }` to the chain and a `CorsConfigurationSource` bean with the
  exact origins, methods, and headers. `permitAll` on `OPTIONS` alone does not produce CORS response
  headers.
- Disable CSRF only for stateless APIs that authenticate with a header token. Browser flows with
  cookies or sessions need CSRF protection. For a SPA with cookie auth, a cookie token repository alone
  is not enough: follow Security's SPA recipe (a request handler that deals with deferred and
  BREACH-masked tokens) and refresh the token after login and logout.
- **Do not put a session login and `oauth2ResourceServer` on the same chain** (CVE-2026-59458, fixed in Security
  7.2.1). On 7.2.0 a request with one user's session and another user's bearer token ran as the token's user
  with the session user's authorities added, and passed that user's `hasRole` rules. 7.2.1 merges the two only when
  both have the same `Authentication.getName()`. A separate `STATELESS` chain for the API merged nothing on
  either version.
- **Use one `*` per origin pattern** in `allowedOriginPatterns`, for CORS and WebSocket (CVE-2026-59495, fixed in
  Framework 7.1.1). With two or more, matching a long `Origin` took disproportionate CPU time on 7.1.0. Reducing
  the wildcards widens the pattern: `https://*.example.com` matches `a.example.com` and `a.b.example.com`,
  `https://*.*.example.com` only the second. If the wider set is not intended, list the origins or keep the
  narrower pattern on 7.1.1.
- **Spring Session in a war** (CVE-2026-59466, fixed in Boot 4.2.1). On 4.2.0 the session cookie was not marked
  `Secure` on HTTPS unless the container's `SessionCookieConfig.isSecure()` was `true`. In a war, set
  `Secure`, `HttpOnly` and `SameSite` explicitly and assert the `Set-Cookie` header in a test
  (`org.springframework.boot.session.autoconfigure.DefaultCookieSerializerCustomizer`):

  ```kotlin
  @Bean
  fun sessionCookie() = DefaultCookieSerializerCustomizer {
      it.setUseSecureCookie(true)
      it.setUseHttpOnlyCookie(true)
      it.setSameSite("Lax")
  }
  ```

- Any custom `SecurityFilterChain` replaces Boot's defaults, including Actuator protection
  ([config-observability](config-observability.md#actuator-and-health)).

## JWT resource server

```yaml
spring:
  security:
    oauth2:
      resourceserver:
        jwt:
          issuer-uri: https://idp.example.com/realms/main
          audiences: orders-api
```

- Starter: `spring-boot-starter-security-oauth2-resource-server`.
- `issuer-uri` validates the `iss` claim and discovers the JWK set. **Set `audiences`** too; without
  it, any token the issuer minted for another API is accepted by yours.
- **These properties configure only Boot's own `JwtDecoder`.** Once you define a `JwtDecoder` bean
  (custom key source, local public key, extra validation), `audiences` and the other
  `spring.security.oauth2.resourceserver.jwt.*` validation settings are **ignored** (verified on
  Boot 4.2.0 and 4.2.1: with `audiences` set, Boot's own decoder answered 401 for a wrong `aud`; next to a
  `JwtDecoder` bean the same token got 200). Add the validators yourself:

```kotlin
// Boot 4 package: org.springframework.boot.security.oauth2.server.resource.autoconfigure.OAuth2ResourceServerProperties
@Bean
fun jwtDecoder(props: OAuth2ResourceServerProperties): JwtDecoder {
    val issuerUri = requireNotNull(props.jwt.issuerUri) { "spring.security.oauth2.resourceserver.jwt.issuer-uri must be set" }
    return NimbusJwtDecoder.withIssuerLocation(issuerUri).build().apply {
        setJwtValidator(
            DelegatingOAuth2TokenValidator(
                JwtValidators.createDefaultWithIssuer(issuerUri),
                JwtClaimValidator<List<String>>(JwtClaimNames.AUD) { aud -> "orders-api" in aud },
            ),
        )
    }
}
```

`issuerUri` is nullable (JSpecify `@Nullable`), so Kotlin needs the explicit check. The `aud` lambda
needs none: Security 7.2's `JwtClaimValidator` fails a missing claim before it calls the predicate
(bytecode), and Kotlin 2.5 reports an `aud != null` there as "Condition is always 'true'". Verified on
Security 7.2.0 and 7.2.1 with a local key: wrong `aud`, wrong `iss`, and a missing `aud` are all rejected (401).
- Signature keys are fetched from the JWK set URI and cached. A token with an unknown key ID triggers a
  refetch; if the IdP is unreachable at that moment, validation fails for those requests. Rotation
  works when the IdP publishes the new key before signing with it and keeps the old one until old
  tokens expire. Set a timeout on the JWK fetch and test rotation and IdP-outage behavior. Tokens are
  validated with a default clock skew of 60 seconds.
- **Several issuers (multi-tenant):** never build a decoder from whatever `iss` the token claims. Keep
  an allowlist of issuers (`JwtIssuerAuthenticationManagerResolver` with explicit issuers), validate
  audience per issuer, and identify users by `(iss, sub)`, not `sub` alone. `fromTrustedIssuers(...)`
  builds each decoder with `JwtDecoders.fromIssuerLocation`, which needs issuer metadata, OIDC
  discovery or RFC 8414 (it tries `{issuer}/.well-known/openid-configuration`, then two host-relative
  well-known paths; Security 7.1 and 7.2). A JWK-set-only issuer throws `IllegalArgumentException`
  out of the filter chain on every request, and every token repeats the discovery requests (all three
  when each path answers 404, re-run on 7.2.1; a 5xx or a connection failure ends the lookup at that
  path, 7.1 only), because only a successful lookup is cached. The client sees 401 with a `Bearer`
  challenge that carries no `error` (on 7.2 only a `resource_metadata` parameter) when `/error`
  requires authentication (the error dispatch is anonymous), or 500 when `/error` is permitted, never
  `invalid_token`. For issuers that publish only a JWK set, pass your own issuer-to-manager lookup to
  the constructor (the reactive form is in [webflux-gateway](webflux-gateway.md#reactive-security-defaults-and-jwt)).
  An issuer outside the list gets 401 `invalid_token` without a network call (7.2.0 and 7.2.1, measured).
- **Authorities mapping:** by default the `scope`/`scp` claim becomes `SCOPE_<value>` authorities.
  Roles in other claims (Keycloak `realm_access.roles`, Auth0 custom namespaces, Entra `roles`) are
  **ignored** until you map them with a `JwtAuthenticationConverter`. `hasRole("ADMIN")` checks for
  `ROLE_ADMIN`; `hasAuthority("SCOPE_admin")` checks the scope. Mixing them up denies everything
  (or, with a too-broad converter, grants too much).

```kotlin
@Bean
fun jwtAuthenticationConverter() = JwtAuthenticationConverter().apply {
    setJwtGrantedAuthoritiesConverter { jwt ->
        val scopes = JwtGrantedAuthoritiesConverter().convert(jwt).orEmpty()
        val roles = (jwt.getClaimAsMap("realm_access")?.get("roles") as? List<*>)
            .orEmpty().filterIsInstance<String>().map { SimpleGrantedAuthority("ROLE_$it") }
        scopes + roles
    }
}
```

- Read the principal in controllers with `@AuthenticationPrincipal jwt: Jwt` and derive user IDs from
  stable claims (`sub`), not from email or display names.
- Validating the token is not the whole check: a disabled or deleted user can still hold a valid
  token until it expires. Check account state where it matters.
- Issuing your own JWTs is a different job (authorization server). If a project must, use the
  Nimbus-based `JwtEncoder`/`JwtDecoder` that ship with the resource server starter, keep keys out of
  code, and keep token lifetimes short; do not copy jjwt 0.11-era examples.

## Authorization beyond URLs

- URL rules answer "may this caller use this endpoint". Ownership and tenant checks ("may this caller
  see **this** order") belong in the service or in method security with the resource at hand.
- Method security (`@PreAuthorize`) requires `@EnableMethodSecurity` and works through proxies: the
  same self-invocation and `final` rules as transactions apply
  ([transactions](transactions.md#proxy-rules-in-kotlin)). A denial throws
  `AuthorizationDeniedException` inside MVC; make sure a catch-all handler rethrows it
  ([web-errors](web-errors.md#error-responses-with-problemdetail-rfc-9457)).
- SpEL in `@PreAuthorize` refers to Kotlin parameter names (resolved through Kotlin reflection;
  verified on Kotlin 2.5.0 / Security 7.2.1 in a module without the Spring Boot Gradle plugin, whose
  classes carry no `MethodParameters`; the Boot plugin turns `-java-parameters` on). The expression is
  a string, so renaming a parameter breaks it silently.
  Keep expressions short, move the logic into a testable bean
  (`@PreAuthorize("@orderAccess.canRead(#id, authentication)")`), and cover it with a denial test.
- `kotlin("plugin.spring")` does not open classes for `@PreAuthorize` itself; it opens Spring
  stereotypes. A class without a stereotype, created through a `@Bean` method, stays final, and the
  context **fails to start** (`AopConfigException: Could not generate CGLIB subclass ... final class`;
  Boot 4.2.0 and 4.2.1 measured, with the class implementing an interface) under Boot's default class-based
  proxying; with `spring.aop.proxy-target-class=false` the same class got a JDK proxy and started.
  Annotate it with a stereotype or declare it `open`, and keep a test that expects the denial.
- Custom `AuthorizationManager` implementations: Security 7 has only
  `authorize(authentication: Supplier<out Authentication?>, context): AuthorizationResult` (an
  override with that signature compiles on 7.2.1). Older examples that override `check(...)` do not
  compile.
- The security context is thread-bound. `@Async`, custom executors, and coroutines do not carry it
  unless propagated; resolve the principal on the request thread and pass it along
  ([coroutines](coroutines.md#spring-integration)).

## Custom request-signature filters (webhooks)

Webhook providers sign the raw body, but each has its own header, signed input, and encoding. For
example Slack signs `v0:<timestamp>:<body>` and sends `v0=<hex>` in `X-Slack-Signature`; GitHub sends
`X-Hub-Signature-256: sha256=<hex>` with no signed timestamp. Implement the provider's documented
contract (or use its SDK); the filter below shows the shape only.

```kotlin
class SignatureVerificationFilter(
    private val secret: ByteArray,
    private val clock: Clock,
    private val maxBodyBytes: Int, // the provider's documented maximum payload size
) : OncePerRequestFilter() {
    override fun doFilterInternal(request: HttpServletRequest, response: HttpServletResponse, chain: FilterChain) {
        // 1. Cheap header checks before touching the body
        val timestamp = request.getHeader("X-Timestamp")?.toLongOrNull()
        val signature = request.getHeader("X-Signature")?.let(::decodeProviderSignature) // null if malformed
        if (timestamp == null || signature == null || abs(clock.instant().epochSecond - timestamp) > 300) {
            response.sendError(HttpServletResponse.SC_UNAUTHORIZED)
            return
        }
        // 2. Bounded read: an unauthenticated caller must not make you buffer an arbitrary body
        val body = if (request.contentLengthLong > maxBodyBytes) null else request.inputStream.readNBytes(maxBodyBytes + 1)
        if (body == null || body.size > maxBodyBytes) {
            response.sendError(HttpServletResponse.SC_REQUEST_ENTITY_TOO_LARGE)
            return
        }
        // 3. MAC over the exact bytes received
        if (!MessageDigest.isEqual(expectedMac(secret, timestamp, body), signature)) {
            response.sendError(HttpServletResponse.SC_UNAUTHORIZED)
            return
        }
        chain.doFilter(CachedBodyRequest(request, body), response)
    }
}

class CachedBodyRequest(request: HttpServletRequest, private val body: ByteArray) : HttpServletRequestWrapper(request) {
    override fun getInputStream(): ServletInputStream {
        val input = body.inputStream()
        return object : ServletInputStream() {
            override fun read(): Int = input.read()
            override fun read(b: ByteArray, off: Int, len: Int): Int = input.read(b, off, len)
            override fun isFinished(): Boolean = input.available() == 0
            override fun isReady(): Boolean = true
            override fun setReadListener(listener: ReadListener): Unit = throw UnsupportedOperationException()
        }
    }
    override fun getReader(): BufferedReader = BufferedReader(InputStreamReader(inputStream, characterEncoding ?: "UTF-8"))
    override fun getContentLengthLong(): Long = body.size.toLong()
    override fun getContentLength(): Int = body.size
}
```

- **Check headers, then the size, then the MAC.** Reading the whole body first lets anyone without a
  valid signature make every replica buffer an arbitrarily large request. `Content-Length` can be
  absent (chunked) or wrong, so also cap the read itself (`readNBytes(limit + 1)`).
- **Verify the raw bytes before JSON parsing.** Re-serializing a parsed body changes whitespace and
  field order, so the signature no longer matches.
- The servlet body can be read once. Wrap the request in a class that replays the bytes you read, as
  above. `ContentCachingRequestWrapper` caches only **after** someone reads it, so it does not help a
  filter that must read first (in Framework 7 it also requires an explicit cache limit argument).
- **Form-encoded webhooks** (`application/x-www-form-urlencoded`, for example Slack slash commands and
  interactions): `getParameter*` merges query-string and body parameters, and the query-string values
  come first. When the provider signs only the body (as Slack does), a replayed, correctly signed
  request with an added `?payload=...` can then hand the controller an unsigned value. Once the filter has consumed the stream, the container may not see the
  body parameters at all. Override the `getParameter*` methods in the wrapper to parse the signed body
  only.
- Compare signatures with `MessageDigest.isEqual` (constant time), not `==`, and compare the same
  representation: decode the provider's hex/base64 signature (and strip prefixes such as `v0=` or
  `sha256=`) before comparing with the raw MAC bytes.
- Check the timestamp window (replay protection) with an injected `Clock`, where the provider signs a
  timestamp.
- **Deduplicate retries with the provider's stable identifier**, which differs per provider: GitHub's
  `X-GitHub-Delivery` stays the same on redelivery. For Slack, do not key on the timestamp or the
  signature: whether a retry carries new ones is not in the Events API documentation, and retry
  headers were never captured. Use the event ID (`event_id`, Events API) or a body hash.
  Forget a failed attempt only if its side effects were rolled back or are idempotent, so the
  provider's retry can succeed without duplicating work.
- **Register the filter once.** A `Filter` that is also a `@Component`/`@Bean` is registered by Boot
  as a servlet filter **and** again when you add it to the security chain. A plain `Filter` then runs
  twice per request. A `OncePerRequestFilter` runs only once (its "already filtered" attribute skips
  the second call), but which of the two positions executes it depends on filter order, so it may run
  outside the place in the chain you intended. Either add it to the chain only and disable the servlet
  registration (`FilterRegistrationBean(filter).apply { isEnabled = false }`), or register it only as
  a servlet filter.
- **Limit the filter to the webhook path the way the server maps it.** `shouldNotFilter` that compares
  `request.requestURI` (raw: still percent-encoded and carrying `;` path parameters) with `startsWith`
  can be bypassed. Spring MVC matches each path segment after percent-decoding it and removing `;`
  parameters, so `/webhook%73/slack` or `/webhooks;a=b/slack` skips the check and still reaches the
  controller (verified on Tomcat 11 and Jetty 12 with Boot 4.1, and on Tomcat 11.0.27 and 11.0.30
  with Boot 4.2). Select the path with a servlet mapping
  (`FilterRegistrationBean(filter).apply { urlPatterns = listOf("/webhooks/*") }`; the container maps
  the decoded, normalized path, and every variant that reached the controller ran the filter), or with a
  dedicated `SecurityFilterChain` whose `securityMatcher` covers the webhook paths (its firewall rejects
  the rest). If you must decide in code, compare the decoded path without `;` parameters and default to
  verifying.

### Responding to webhook deliveries

- **The response status is the provider's retry instruction.** A provider that retries treats a
  timeout or a non-success status as "deliver again" (which statuses count differs: Slack's Events API
  retries any non-2xx, including your filter's 401 and 413, unless the response sets
  `x-slack-no-retry: 1`), and a 2xx as "done". Policies differ: Slack retries a failed or slow (over
  3 s) delivery a few times, Stripe retries for days, and GitHub does not redeliver automatically. Read
  the provider's documented policy before choosing statuses.
- **Answer 2xx only for an event that is durably recorded or already processed.** Store the event
  (keyed by the provider's stable ID) and acknowledge within the provider's time limit, then process it
  from the store. A 2xx for an event held only in memory or in an executor queue loses it when that
  work fails.
- A retry can arrive while the first delivery is still being processed. If the first attempt can still
  fail, do not answer the retry with a plain 2xx from an in-memory "seen" set: that acknowledges an
  event nobody has finished. Either record before acknowledging (above), or answer a retryable status
  until the first attempt completes, if the provider retries.
- With several replicas, deduplication needs shared state (a unique key in the database) written in
  the same transaction as the handler's changes; an in-memory set is per instance.
- For event deliveries, the sender decides on retries from the status alone; a ProblemDetail body is
  for API clients. Some provider interactions do read the body, with their own contract (Slack's URL
  verification `challenge`, a modal submission's `response_action`), so keep those responses as the
  provider documents them. Check the status that actually reaches the sender on webhook paths: a
  Kotlin `@ExceptionHandler` that returns `Unit` answers 200 ([web-errors](web-errors.md#status-mapping)), and a deny-all catch-all chain without the
  error-dispatch rule turns every `sendError` status into 403 ([above](#filter-chain-in-kotlin)).

## Client address behind a proxy

Applies when code decides on `request.remoteAddr`: loopback-only or allowlisted endpoints, rate limits,
audit records. Whether `remoteAddr` is the socket peer or the value of `X-Forwarded-For` / `Forwarded`
is a server setting, and its default depends on where the application runs. This section covers the
servlet stack with Boot's own auto-configuration and no `ForwardedHeaderFilter` bean of yours (Boot
steps aside for one, and `none` does not remove it; from source). Requests were run on Jetty 12 with the default
`X-Forwarded-*` naming; the table's factory column and everything about other servers is from bytecode.

| `server.request.header.forwarded.strategy` (Boot 4.2) | Who sets `remoteAddr` | `forwardedRequestHeaders` on the server factory |
|---|---|---|
| unset (and the pre-4.2 key unset too), no cloud platform detected (from source; not run) | nobody: it stays the socket peer | `null` |
| unset (and the pre-4.2 key unset too), cloud platform detected (run on Kubernetes) | the web server, from the header | set |
| `web-server` | the web server, from the header | set |
| `framework` | Spring's `ForwardedHeaderFilter`, registered at `HIGHEST_PRECEDENCE`, from the header family that `server.request.header.forwarded.naming` selects (default `X-Forwarded-*`); it also removes the forwarded headers | `null` |
| `none` | nobody: it stays the socket peer | `null` |

- **Pin `none` when an address check must see the socket peer.** With the key unset, the same build
  ignores the header on a laptop and trusts it on Kubernetes, where any caller that reaches the pod can
  then claim to be `127.0.0.1`. With header handling on, `remoteAddr` is the claimed client address, never
  the proxy's, so it cannot prove the request came through the proxy. When a trusted proxy does sit in
  front, let only the proxy reach the application (network policy, listener binding) and have it
  overwrite the forwarded headers it receives; then the client address is usable.
- **(Boot 4.2) Configure the header family with properties, not with a filter bean.** Behind Spring Cloud
  Gateway 5.1.1 with `trusted-proxies`, MVC on Tomcat and WebFlux on Reactor Netty both got the client address
  with `strategy=framework` (default naming, or `server.request.header.forwarded.naming=rfc7239` for the standard
  `Forwarded` header) and with `strategy=web-server` (default naming). `web-server` with `rfc7239` works on
  Reactor Netty and fails at startup on Tomcat. If you have to register the bean yourself to read `Forwarded`,
  use `ForwardedHeaderFilter(true)`, on WebFlux `ForwardedHeaderTransformer(true)` in a bean named
  `forwardedHeaderTransformer` (Framework 7.1).
- **Assert the address the application sees, over a socket.** With `rfc7239`, a request with
  `Forwarded: for=203.0.113.7;proto=https` has to report that address, and one without the header the socket
  peer. Repeat it through the real proxy, once with a client address it should pass on and once without.
- **`framework` defeats a filter that rejects requests carrying a forwarded header.** The header is
  gone and `remoteAddr` already holds its value when a filter ordered after `HIGHEST_PRECEDENCE` runs.
  Measured on Jetty 12 with a loopback-only filter that also rejects `X-Forwarded-For`: under `none` and
  `web-server` a loopback request with `X-Forwarded-For: 127.0.0.1` was rejected by the header check;
  under `framework` it passed the address gate.
- **(Boot 4.2) The key was renamed.** `server.forward-headers-strategy` (`native`, `framework`, `none`)
  is deprecated for `server.request.header.forwarded.strategy` (`web-server`, `framework`, `none`).
  The old key alone still works as a fallback (from source; not run). Setting both stops startup ("The following configuration
  properties are mutually exclusive"), and an environment variable `SERVER_FORWARD_HEADERS_STRATEGY` left
  in a deployment counts as the old key. Move the key everywhere in one change: YAML, manifests, launch
  scripts.
- **A test that asserts the factory has no forwarded-header handling cannot tell `none` from
  `framework`.** Both leave `forwardedRequestHeaders` `null`. Bind `ServerProperties` from the shipped
  YAML and assert `request.header.forwarded.strategy` is `ForwardedHeaderStrategy.NONE`
  (`org.springframework.boot.web.server.autoconfigure`), and keep a control case that shows the header
  winning with the key absent and `spring.main.cloud-platform=kubernetes`.
- **(Boot 4.2) A server factory built by hand in a test needs `ServletWebServerFactoryCustomizer` for
  this setting.** In 4.1 the server-specific customizer applied it (`JettyWebServerFactoryCustomizer`;
  run on Jetty only); in 4.2 the servlet customizer does. A harness that applies only the
  server-specific one never turns header handling on, so its "stays off" assertions pass whatever the
  configuration says. The control case above is what catches it.

## Passwords and secrets

- Use `PasswordEncoderFactories.createDelegatingPasswordEncoder()` (bcrypt by default, upgradable) for
  stored passwords. Never compare secrets with `==`.
- API keys and signing secrets come from configuration (`${ENV}`), never from code or committed YAML.
  Treat a secret that ever reached git history as leaked.

## Testing security

```kotlin
mockMvc.get("/api/orders/1") {
    with(jwt().jwt { it.claim("sub", "user-1") }.authorities(SimpleGrantedAuthority("SCOPE_orders.read")))
}.andExpect { status { isOk() } }
```

- `spring-security-test` provides `jwt()`, `user()`, `csrf()` request post-processors and
  `@WithMockUser`. `jwt()` bypasses signature validation; it tests authorization, not token parsing.
  Test the decoder (issuer, audience, expiry) separately, for example against a locally generated key.
- **`jwt()` does not run the application's `JwtAuthenticationConverter`.** Without `.authorities(...)`
  it maps only `scope`/`scp` to `SCOPE_*`; with `.authorities(...)` the request carries exactly the
  listed authorities. A test that grants `ROLE_ADMIN` directly therefore passes when the role mapping
  is broken, and one that sets only the role claim gets 403 when the mapping is right (Security 7.2.0,
  `@WebMvcTest`: a converter that lowercased the role sent a real signed token to 403 while the
  `.authorities(SimpleGrantedAuthority("ROLE_ADMIN"))` test stayed 200). Route the test claims
  through the application's converter bean:

```kotlin
mockMvc.get("/api/admin") {
    with(jwt().jwt { it.claim("realm_access", mapOf("roles" to listOf("ADMIN"))) }
        .authorities { jwtAuthenticationConverter.convert(it).authorities })
}.andExpect { status { isOk() } }
```

  (`jwtAuthenticationConverter` is the injected bean; `convert` is non-null in Security 7.2, so `!!`
  draws a warning.) This test got 403 with the broken converter and 200 with the correct one.
- In `@WebMvcTest`, add `spring-boot-starter-security-test` and `@Import` the security configuration,
  or the slice tests Boot's defaults instead of your rules ([testing](testing.md#web-layer-webmvctest)).
- Cover per protected endpoint: no token (401), wrong authority (403), right authority (2xx), and for
  ownership rules another user's resource (403 or 404, as designed).
- Signature filters: the expected signatures in the spec come from an independent tool, not from
  the production signer ([testing](testing.md#tests-that-lock-in-bugs)). Cover a valid signature,
  tampered body, stale timestamp, replayed request, a provider
  retry of a request already processed (deduplicated whatever timestamp it carries), an oversized
  body (rejected without reading it all), percent-encoded and
  `;`-parameter variants of the webhook path, and for form-encoded webhooks an added query parameter.
  Run path variants against the real embedded server (a `RANDOM_PORT` test with a client that sends the
  path verbatim). MockMvc applies neither the container's normalization to filter mappings nor its
  rejections, and its String URL templates encode `%` again: `mockMvc.get("/webhook%73/slack")` requests
  `/webhook%2573/slack`, gets 404 (400 when Spring Security's firewall is in the MockMvc chain;
  Security 7.2.0 and 7.2.1 measured), and hides the bypass. If you use MockMvc, pass a `URI`
  (`mockMvc.get(URI("/webhook%73/slack"))` kept `/webhook%73/slack`).

## Gotchas

- Agent writes `http { }` without importing `org.springframework.security.config.annotation.web.invoke` - the Kotlin DSL does not resolve.
- Agent uses `authorizeRequests()`, `antMatchers()`, `.and()`, or `WebSecurityConfigurerAdapter` - removed in Security 7.
- Agent adds a catch-all chain (no `securityMatcher`) before other chains - Security 7 fails to start; order it last.
- Agent configures `issuer-uri` without `audiences` - tokens for other APIs are accepted.
- Agent defines a `JwtDecoder` bean and relies on `audiences`/`issuer-uri` properties for validation - they no longer apply; add validators.
- Agent uses `hasRole` with roles from a custom claim and no converter - authorities are only `SCOPE_*` by default.
- Agent disables CSRF for a cookie/session-based browser app - CSRF protection is needed there.
- Agent verifies a webhook signature over re-serialized JSON - verify the raw body.
- Agent reads the whole webhook body before checking headers and size - anyone can make every replica buffer huge requests; check headers, cap the read.
- Agent scopes a signature filter with `requestURI.startsWith` - percent-encoded or `;`-parameter path variants skip it; match the path the container maps.
- Agent adds a deny-all catch-all chain without permitting the ERROR dispatch - every `sendError` status (401, 413, 503) reaches the client as 403.
- Agent reads form-webhook values with `getParameter` - query-string values come first and are unsigned; parse the signed body.
- Agent answers a webhook 2xx before the event is durable - the provider will not retry, and a later failure loses the event.
- Agent compares signatures with `==` - use `MessageDigest.isEqual`.
- Agent dedups webhook retries by the timestamp or signature (whether a Slack retry changes them is undocumented and was not observed) - use the provider's stable ID (`event_id`) or a body hash.
- Agent compares a raw MAC with the provider's hex/base64 header string - decode and strip prefixes first.
- Agent secures only `/api/**` with one chain - add a last catch-all chain that denies by default.
- Agent adds `permitAll` for `OPTIONS` instead of configuring CORS - preflight gets no CORS headers.
- Agent copies an `AuthorizationManager.check(...)` override - Security 7 only has `authorize(...)`.
- Agent builds a JWT decoder from the token's own `iss` - allowlist issuers.
- Agent uses `fromTrustedIssuers` with a JWK-set-only issuer - every token repeats discovery and ends in `IllegalArgumentException` (401 with a challenge that has no `error`, or 500 when `/error` is permitted); pass your own lookup to the constructor.
- Agent annotates a security filter with `@Component` and also adds it to the chain - registered twice (plain `Filter` runs twice; `OncePerRequestFilter` may run at the wrong position).
- Agent gates an endpoint on `request.remoteAddr` and leaves the forwarded-header strategy unset - on Kubernetes the address comes from `X-Forwarded-For`; pin `none`, or let only the proxy reach the application.
- Agent adds the Boot 4.2 forwarded-strategy key while `server.forward-headers-strategy` stays in YAML or in an environment variable - startup fails on mutually exclusive properties; replace, do not add.
- Agent asserts only that the server factory has no forwarded-header handling - `framework` passes that too; assert the bound strategy.
- Agent tests only the happy path with `jwt()` - add 401/403 cases and test the decoder separately.
- Agent grants the expected role with `jwt().authorities(...)` to test a custom claim-to-role mapping - the application's `JwtAuthenticationConverter` never runs, so a broken mapping passes; derive the authorities through the converter bean.
- Agent adds `oauth2ResourceServer` to the form-login chain - on Security 7.2.0 a token request picks up the authorities of the session that comes with it; use a separate `STATELESS` chain and 7.2.1.
- Agent writes `https://*.*.example.com` as an origin pattern - several wildcards cost CPU time on Framework 7.1.0; use one if the wider match is intended, otherwise list the origins.

## Official sources

- [Spring Security Kotlin configuration](https://docs.spring.io/spring-security/reference/servlet/configuration/kotlin.html)
- [OAuth2 resource server JWT](https://docs.spring.io/spring-security/reference/servlet/oauth2/resource-server/jwt.html)
- [Method security](https://docs.spring.io/spring-security/reference/servlet/authorization/method-security.html)
- [Testing with MockMvc](https://docs.spring.io/spring-security/reference/servlet/test/mockmvc/index.html)
