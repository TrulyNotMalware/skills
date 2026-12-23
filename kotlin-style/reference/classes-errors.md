# Classes, errors and tooling

Applies to Kotlin 2.5.0 on JVM 21 (runtime results also on JVM 25). Each pitfall names what
reports it: a compiler diagnostic, a detekt rule, or **nothing**; ktlint 1.8 and 2.0 report none of them.
detekt notes follow [types](types.md): "type resolution" means detekt 2.0 with
`--analysis-mode full`, and "opt-in" means inactive in the default configuration. Gradle
statements were measured on Gradle 9.9.3 with the Kotlin Gradle plugin 2.5.0 unless they name
another version; the warning counts per output mode are the same on 9.9.4.

Contents: [Data classes](#data-classes) · [Constructors and properties](#constructors-and-properties) ·
[Extension functions](#extension-functions) · [Exceptions](#exceptions) · [Tooling](#tooling) ·
[Gotchas](#gotchas)

## Data classes

A data class derives `equals`, `hashCode`, `toString`, `componentN` and `copy` from the properties
of its **primary constructor**, and only from those.

```kotlin
import java.time.LocalDate

@ConsistentCopyVisibility
data class DateRange private constructor(val from: LocalDate, val to: LocalDate) {
    init {
        require(!from.isAfter(to)) { "from $from is after to $to" }
    }

    companion object {
        fun of(from: LocalDate, to: LocalDate): DateRange = DateRange(from = from, to = to)
    }
}

data class Credentials(val user: String, val password: String) {
    override fun toString(): String = "Credentials(user=$user, password=***)"
}
```

- **A property in the body is not part of the data.** `var note: String = ""` declared in the
  class body is ignored by `equals`, `hashCode` and `toString`, and `copy()` resets it to its
  initializer. Put every value that belongs to the record in the primary constructor. detekt
  `DataClassShouldBeImmutable` (opt-in) reports any `var` in a data class.
- **`toString` prints every constructor property**, passwords and tokens included, into logs,
  exception messages and user-facing text. Override `toString` (as `Credentials` above) or wrap
  the secret in a type whose `toString` redacts it. **Nothing** reports it.
- **Arrays have no value equality.** For an `Array` property the generated `equals` compares array
  references, while `hashCode` and `toString` use the contents: two instances with equal arrays
  print the same and hash the same but are not equal, and the hash code changes when the array is
  mutated. Kotlin 2.5 gives no warning. Use `List`.
- `copy()` is shallow: a `MutableList` property is shared between the original and the copy, and
  a change through one shows in both. **Nothing** reports it. Keep data class properties immutable.
- A data class with `var` properties used as a `HashMap` key or `HashSet` element becomes
  unreachable after a mutation (`contains` and `remove` return `false`). detekt
  `DataClassShouldBeImmutable` (opt-in).
- **`copy()` ignores a private constructor in Kotlin 2.5.** With `private constructor`, outside
  code can still call `copy(...)` and skip the factory. Kotlin 2.5 still only warns
  (`DATA_CLASS_COPY_VISIBILITY_WILL_BE_CHANGED_WARNING` on the class,
  `DATA_CLASS_INVISIBLE_COPY_USAGE_WARNING` at the call); the 2.4 message named language version
  2.5 for the error, the 2.5 message says "a future release". Annotate the class
  `@ConsistentCopyVisibility`; then `copy` has the constructor's visibility (`INVISIBLE_REFERENCE`
  at an outside call). `copy()` does run the primary constructor, so `init { require(...) }`
  also rejects an invalid copy.
- Data classes are for values. Do not use them for JPA entities or other objects with identity
  (see the kotlin-spring-boot skill).

## Constructors and properties

- **A constructor parameter without `val`/`var` declares no property.** It is visible only in
  property initializers and `init` blocks (and stays alive if a lambda created there captures it).
  In `class AppException(message: String, code: ErrorCode, detail: String) : RuntimeException(message)`,
  nothing uses `code` and `detail`, so they are dropped. Kotlin 2.5 gives no warning. detekt 1.23
  `UnusedPrivateProperty` (default) reports it unless any call anywhere passes that name as a
  named argument. detekt 2.0.0-alpha.7 and alpha.8 report it as `UnusedParameter` (default, type resolution),
  also when a call names the argument; alpha.6 reported `UnusedPrivateProperty` and a named call to
  that class hid it. Declare `val` for what must be kept:

  ```kotlin
  enum class ErrorCode { NOT_FOUND, CONFLICT }

  class AppException(message: String, val code: ErrorCode, val detail: String? = null) : RuntimeException(message)
  ```

- **Do not read or call overridable members during construction.** A base-class initializer runs
  before the subclass's: with `open val size: Int = 1` read by `val captured = size` in the base
  class and `override val size: Int = 9` in the subclass, `captured` is `0`, not `1` or `9`; for an
  overridden `open val name: String` it is `null`, despite the non-null type. Kotlin 2.5 gives no
  warning. Keep initializers and `init` blocks to final members and constructor
  parameters.
- Initialize state in the primary constructor or in property initializers; use `init` blocks for
  validation. Prefer constructor parameters with defaults to secondary constructors.
- **An `object` is one instance per JVM (per class loader).** Mutable state in an `object` or a
  companion object survives between tests in the same Gradle test JVM, across test classes, and
  test order is not guaranteed. Keep `object`s stateless, or reset them explicitly in tests.

## Extension functions

- **A member always wins over an extension with the same signature.** `fun Account.close()`
  declared as an extension is never called if `Account` has a member `close()`; the compiler warns
  (`EXTENSION_SHADOWED_BY_MEMBER`) at the extension.
- **Extensions are resolved statically**, by the declared type of the receiver expression: with
  `fun Base.name()` and `fun Derived.name()`, a `val b: Base = Derived()` calls `Base.name()`.
  Use a member (or an interface method) when behaviour must depend on the runtime type.
  **Nothing** reports it.
- Put an extension next to the type or the feature it serves; a file of unrelated extensions on
  `String` or `Any` hides where behaviour lives.

## Exceptions

- `require(cond)` throws `IllegalArgumentException` ("Failed requirement." without a message
  lambda), `check(cond)` and `error(msg)` throw `IllegalStateException`, `requireNotNull` throws
  `IllegalArgumentException` and `checkNotNull` `IllegalStateException`. Pass a message lambda:
  `require(amount > 0) { "amount must be positive: $amount" }`.
- **`TODO()` throws `NotImplementedError`, which is an `Error`.** `catch (e: Exception)` does not
  catch it, so an unfinished branch reached in production escapes the usual error handling. Do
  not leave `TODO()` on reachable paths; throw `UnsupportedOperationException` where an operation
  is intentionally unsupported. detekt `NotImplementedDeclaration` (opt-in).
- **`runCatching` catches `Throwable`.** That includes `OutOfMemoryError`, `StackOverflowError`
  and, in coroutines, `CancellationException`: inside a cancelled coroutine,
  `runCatching { delay(1_000) }` returns a failure and the code after it keeps running until the
  next suspension point. Use `try`/`catch` with the exception types you can handle.
- **`catch (e: Exception)` around suspending calls swallows cancellation at every suspension
  point**: in a cancelled coroutine the body ran on to its end, catching the cancellation each
  time. Rethrow it first:

  ```kotlin
  import kotlin.coroutines.cancellation.CancellationException

  suspend fun refreshAll(ids: List<String>, refresh: suspend (String) -> Unit, onFailure: (String, Exception) -> Unit) {
      for (id in ids) {
          try {
              refresh(id)
          } catch (e: CancellationException) {
              throw e
          } catch (e: Exception) {
              onFailure(id, e)
          }
      }
  }
  ```

  `CancellationException` extends `IllegalStateException`, so `catch (e: IllegalStateException)`
  swallows it too. The broad `catch (e: Exception)` above is deliberate (one failed id must not stop
  the others) and still triggers detekt `TooGenericExceptionCaught` (default); suppress it there
  with a reason. detekt 2.0 `SuspendFunSwallowedCancellation` (opt-in, type resolution) reports the
  swallowed cancellation, but also a `catch (CancellationException)` that logs before rethrowing,
  because it demands an immediate rethrow, although cancellation propagates (detekt 2.0.0-alpha.7 and
  alpha.8). detekt 1.23.8 has the rule but missed both cases on
  Kotlin 2.5 code. Structured concurrency and dispatchers are covered by the coroutines reference
  of the kotlin-spring-boot skill.
- **`catch (e: Exception)` and `runCatching` also catch `InterruptedException`**, and by then the throw has
  already cleared the thread's interrupt flag. Blocking code that treats it as an ordinary failure keeps
  running, and a later `Thread.currentThread().isInterrupted` check in the same loop never fires. Rethrow
  it, or call `Thread.currentThread().interrupt()` before handling it as a failure. With Spring's
  `TransactionTemplate`, a rethrown checked exception from the callback comes back as
  `UndeclaredThrowableException`, so restore the flag there and return a failure instead. detekt's
  `TooGenericExceptionCaught` flags the broad `catch`, not the lost interrupt.
- **An interrupt can arrive as an `IOException`.** A read from a JDK `HttpClient` body taken with
  `BodyHandlers.ofInputStream()`, interrupted while it waits for data, threw `IOException` (message
  `java.lang.InterruptedException`, cause `InterruptedException`) with the interrupt flag set again
  (JDK 21.0.13 and 25.0.5, platform and virtual threads; the JDK 25 source closes the stream,
  re-interrupts and wraps). On a platform thread, the flag was still set in a `catch` outside
  `use { }` and through a `BufferedReader`, and a retried `HttpClient.send` with the flag still set
  threw `InterruptedException` at once. A `catch (e: IOException)` that retries or logs an I/O
  failure turns a cancellation into an error. Check the flag first; either stop and leave it set, or
  clear it and throw `InterruptedException`, as the JDK's own blocking methods do:

  ```kotlin
  import java.io.IOException
  import java.io.InputStream

  fun readLines(body: InputStream, onLine: (String) -> Unit, onFailure: (IOException) -> Unit) {
      try {
          body.bufferedReader().useLines { lines -> lines.forEach(onLine) }
      } catch (e: IOException) {
          if (Thread.interrupted()) {
              throw InterruptedException("interrupted while reading the body").apply { initCause(e) }
          }
          onFailure(e)
      }
  }
  ```

  `HttpClient.send` itself, interrupted while it waits for the response headers, throws a plain
  `InterruptedException` with the flag cleared, as above.
- Never catch `Throwable` or `Error`. Close resources with `use { }`. Two shapes are the exceptions: catch an
  `Error` only to log or record it and rethrow the same instance, or translate it at a framework boundary
  that would otherwise stop a whole consumer on it (the Kafka listener case in the kotlin-spring-boot
  skill's messaging reference). An `Error` that becomes a `Result.failure`, a `FAILED` status or a retry
  disguises a broken JVM as one failed item.

## Tooling

What each tool contributed in the probes behind this skill (about 55 snippets):

| Tool | Reported | Did not report |
|---|---|---|
| Compiler (default) | `NO_ELSE_IN_WHEN`, `UNCHECKED_CAST`, `CAST_NEVER_SUCCEEDS`, `EXTENSION_SHADOWED_BY_MEMBER`, identity on boxed numbers, `DUPLICATE_BRANCH_CONDITION_IN_WHEN`, data class `copy` visibility, JSpecify nullability errors, ignored standard library results (`RETURN_VALUE_NOT_USED`, Kotlin 2.5) | platform types, nullable templates, overflow, unused constructor parameters, ignored results of the module's own functions and of `copy()`, `else` in `when`, `runCatching`, positional destructuring |
| Compiler, opt-in | `explicitApi()`: missing visibility and return types; `-Xreturn-value-checker=full`: also own functions and `copy()` (Kotlin 2.4 needs `=check` for the default set); `-Xname-based-destructuring=name-mismatch`: positional destructuring | |
| ktlint 1.8, 2.0 | formatting only | every semantic pitfall |
| detekt (default rules) | `UnsafeCallOnNullableType`, `HasPlatformType`, `UnsafeCast` (never-succeeding casts), `TooGenericExceptionCaught`, `UnusedPrivateProperty` (1.23) or `UnusedParameter` (2.0.0-alpha.7 and alpha.8) for unused constructor parameters, `InvalidRange`, `ImplicitDefaultLocale` | most rules below need type resolution |
| detekt (opt-in) | `NullableToStringCall`, `ElseCaseInsteadOfExhaustiveWhen`, `DataClassShouldBeImmutable`, `DontDowncastCollectionTypes`, `LateinitUsage`, `NotImplementedDeclaration`, `NamedArguments`, `SuspendFunSwallowedCancellation` (2.0), `UnnamedParameterUse` (2.0) | |

```kotlin
kotlin {
    jvmToolchain(21)
    compilerOptions {
        allWarningsAsErrors = true
        freeCompilerArgs.add("-Xrender-internal-diagnostic-names")
    }
}
```

On Kotlin 2.4, also add `-Xreturn-value-checker=check`; Kotlin 2.5 runs that check by default.

- **Read warnings from a build without errors, in Gradle's default output.** The compiler prints
  no warnings for a module that also has errors (Kotlin 2.5; `-Xreport-all-warnings` keeps them),
  so they appear only once the errors are fixed. By default Gradle prints every warning as a plain
  `w: file:line` line (43 of 43). With `--warning-mode all` it renders them as "Problem found"
  blocks and shows at most 15 **per diagnostic** without saying so (15 of 22
  `RETURN_VALUE_NOT_USED` and 15 of 19 `USELESS_CAST` in one build, Gradle 9.8.2, 9.9.3 and 9.9.4). The
  mode can also come from `org.gradle.warning.mode=all` in `gradle.properties`, or from a
  convention plugin or init script that writes it, so check before counting: a `w:` count of 0
  next to problem blocks means the mode is on, and 15 blocks of one diagnostic means the list was
  cut. `build/reports/problems/problems-report.html` has the same cap: it lists 15 locations per
  diagnostic and only a count of the rest, so it is not a complete list either.
  `--warning-mode=summary` printed the `w:` lines like the default on Gradle 9.8.2, 9.9.3 and
  9.9.4 (Kotlin Gradle plugin 2.4.21 and 2.5.0); with plugin 2.4.10 on Gradle 9.8.0 it printed them
  nowhere. `-Xrender-internal-diagnostic-names` adds the diagnostic name
  (`[RETURN_VALUE_NOT_USED]`) in both modes.
- **Warnings are printed only when the task compiles.** An UP-TO-DATE `compileKotlin` prints none,
  and so does one restored from the build cache: with `org.gradle.caching=true`, `clean` followed
  by a build reported `compileKotlin FROM-CACHE` and no warnings. `--rerun-tasks` and
  `compileKotlin --rerun` compiled and printed all of them with the cache on, as did `clean` with
  `--no-build-cache`. Use one of those before concluding there are no warnings.
- `allWarningsAsErrors` turns every warning, deprecations included, into an error. Enable it on a
  codebase that builds without warnings; on an existing one, fix or explicitly suppress the
  current warnings first. **Moving such a build to Kotlin 2.5** (language version 2.5) adds the
  return value checker's warnings, including `getOrPut` and `first()` called only for their side
  effect, and each one fails the build. Assign deliberate discards to `val _`, or, where detekt
  2.0.0-alpha.7 or older also analyses the code, put `@Suppress("RETURN_VALUE_NOT_USED")` on the
  statement (both pass `-Werror`); or
  set `-Xreturn-value-checker=disable` until they are fixed.
- **detekt on Kotlin 2.5**: detekt 1.23.8 (the latest stable release, built on the Kotlin 2.0
  compiler) analyses 2.5 sources without type resolution, but with `--classpath` it cannot read
  Kotlin 2.5 metadata ("can read versions up to 2.1.0"), logs that only under `--debug`, and
  silently misses findings that depend on standard library types (the same findings as with a
  Kotlin 2.4 classpath). Its CLI flag `--all-rules` had no effect; activate opt-in rules in the
  configuration file instead. detekt 2.0.0-alpha.8 (built on Kotlin 2.5.0) resolves Kotlin 2.5
  code with `--analysis-mode full` plus `--classpath` and honours `--all-rules`; without the classpath it
  prints "There were N compiler errors found during analysis" and the type-resolved rules stay silent.
  alpha.7 (built on 2.4.10) does so only without the syntax that is new in 2.5: `val _ = …` and both new destructuring forms are compiler
  errors in its analysis ("There were N compiler errors found during analysis. This affects accuracy
  of reporting."). alpha.7 moved the rules about the
  standard library (`DontDowncastCollectionTypes`, `UseCheckNotNull`, `UnnecessaryLet` and more)
  into a new `standard-library` rule set; a configuration that still lists one under its old rule
  set fails with "is misspelled or does not exist" (exit 3) while configuration validation is on,
  the default; with `config: validation: false` it exits 0 without a message.
- **New destructuring syntax and the tools.** Kotlin 2.5 at language version 2.5 accepts `val [a, b] = pair`
  and `(val x, val y) = point` without a flag (Kotlin 2.4 needed `-Xname-based-destructuring`; a
  2.5 compiler with `-language-version 2.4` rejects both).
  ktlint 1.8 rejects a file with either form ("Not a valid Kotlin file"), detekt 1.23.8 crashes on
  the bracket form and misreads the name-based form (a false `UnusedParameter`), and detekt
  2.0.0-alpha.7 parses both but reports them as compiler errors in `--analysis-mode full`. Keep the new
  forms out of code that these versions still check; ktlint 2.0.0 lints and formats both forms, and
  detekt 2.0.0-alpha.8 analyses them without an error.
- ktlint enforces formatting from `.editorconfig`. Do not hand-format against it; run its format
  task. Suppress a rule in `.editorconfig`, not with scattered `@Suppress`.
- **ktlint `function-signature` picks one line or one parameter per line by code style.** With
  `ktlint_official`, a signature with two or more parameters must be multiline even when it fits;
  on one line it fails with "Newline expected after opening parenthesis". Only a one-parameter
  signature that fits is folded. With `intellij_idea` or `android_studio` and `max_line_length`
  set, every signature that fits must stay on one line, and parameters wrapped one per line fail
  with "No whitespace expected between opening parenthesis and first parameter name". Without
  `max_line_length` those two styles leave the layout alone.
  `ktlint_function_signature_rule_force_multiline_when_parameter_count_greater_or_equal_than`
  moves the threshold. `ktlint_official` behaves as if it were 2, and the other styles force no
  count (same results on ktlint 1.5, 1.8 and 2.0). Two exceptions: a signature that contains a comment is
  left as it is, and `ktlint_official` wraps even a single parameter that has an annotation (2.0). Let the
  format task choose the wrapping instead of copying the layout from a project with another code style.
- **Moving to ktlint 2.0: renamed rule ids are ignored in `.editorconfig` without a message.** `no-semi`
  is now `semicolon` and `context-receiver-list-wrapping` is `context-parameter-list-wrapping`;
  `condition-wrapping` and `discouraged-comment-location` are gone. With `ktlint_standard_no-semi =
  disabled`, 1.8.0 accepted `val a = 1;` inside a function and 2.0.0 `--format` removes the semicolon.
  The renamed rule also reports less: of seven unnecessary semicolons in one file, 1.8.0 reported all and
  2.0.0 two (after a local declaration and an expression-body function, not after an import or a top-level
  or member property). An old id in `@Suppress("ktlint:standard:no-semi")` is reported ("is unknown or not loaded").
- **The Gradle plugin decides which ktlint runs.** ktlint-gradle 15.0.1 still runs ktlint 1.5.0 without
  a message until `ktlint { version.set("2.0.0") }`; kotlinter 6.0.0 runs 2.0.0. ktlint-gradle 14.2.0
  with that setting and Spotless 8.12.0 with `ktlint("2.0.0")` fail with "Could not find
  com.pinterest.ktlint:ktlint-cli:2.0.0".
- **ktlint 2.0.0 `--format` can break the indentation of a comment.** Several comment lines between an
  annotation and a class member are moved above the annotation, and every line after the first lands in
  column 0; a second run and the lint task accept the result (1.8.0 moved them correctly). Put such a
  comment above the annotation before upgrading. Otherwise 2.0.0 changed little in code that
  1.8.0 had formatted: nothing in three codebases (587 files), 6 of 400 files in a fourth.

## Gotchas

- Agent adds a `var` in a data class body - it is ignored by `equals`/`toString`, and `copy()` resets it.
- Agent puts a password or token in a data class - `toString` writes it to logs and messages.
- Agent uses an `Array` property in a data class - equal contents are not `equal`; no warning in Kotlin 2.5.
- Agent relies on a private constructor of a data class to enforce a factory - `copy()` bypasses it unless the class has `@ConsistentCopyVisibility`.
- Agent writes a constructor parameter without `val` and never uses it - the value is dropped silently.
- Agent reads an `open` property in a base-class initializer - it sees the subclass value as uninitialized (`0`/`null`).
- Agent keeps mutable state in an `object` - it leaks between tests and requests.
- Agent defines an extension with the same signature as a member - the extension is never called.
- Agent expects an extension to dispatch on the runtime type - it dispatches on the declared type.
- Agent leaves `TODO()` reachable - `NotImplementedError` escapes `catch (e: Exception)`.
- Agent wraps a call in `runCatching` - it also catches `Error`s and coroutine cancellation.
- Agent swallows an `InterruptedException` in `catch (e: Exception)` or `runCatching` - the flag is already cleared, so the loop's later `isInterrupted` check never fires and the work runs on.
- Agent catches `IOException` around a JDK `HttpClient` `ofInputStream()` read and retries or logs it - an interrupt arrives as that `IOException`, with the flag set again; check the flag first, and clear it with `Thread.interrupted()` before throwing `InterruptedException`.
- Agent catches `Exception` (or `IllegalStateException`) around suspending calls - cancellation is swallowed at every suspension point.
- Agent judges warnings from a build that also has compile errors - the warnings are not printed.
- Agent counts warnings after `clean` with the build cache on - the compile comes FROM-CACHE and prints none.
- Agent counts warnings from `--warning-mode all` or the problems report - both stop at 15 per diagnostic.
- Agent moves an `allWarningsAsErrors` build to Kotlin 2.5 - ignored results such as a statement `getOrPut` now fail it.
- Agent trusts detekt 1.23.8 with type resolution on Kotlin 2.5 code - it silently misses findings.
- Agent copies a detekt 2.0.0-alpha.6 config to alpha.7 or alpha.8 - rules moved to `standard-library` and the old keys fail validation.
- Agent wraps function signatures by hand in the layout of another project - `ktlint_official` wants two or more parameters one per line, `intellij_idea` folds every signature that fits.
- Agent keeps `ktlint_standard_no-semi = disabled` in `.editorconfig` with ktlint 2.0 - the rule is now `semicolon`, the old key is ignored without a message.
- Agent raises the ktlint-gradle plugin to 15 and reports ktlint 2.0 - the plugin runs ktlint 1.5.0 until `version` is set.

## Official sources

- [Data classes](https://kotlinlang.org/docs/data-classes.html)
- [Extensions](https://kotlinlang.org/docs/extensions.html)
- [Exceptions](https://kotlinlang.org/docs/exceptions.html)
- [Compiler options in the Kotlin Gradle plugin](https://kotlinlang.org/docs/gradle-compiler-options.html)
- [ktlint](https://ktlint.github.io/ktlint/) and [detekt](https://detekt.dev/)
