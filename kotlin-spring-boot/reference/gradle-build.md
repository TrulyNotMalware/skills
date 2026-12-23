# Gradle Kotlin DSL builds for Spring Boot

Multi-module Gradle builds with the Kotlin DSL (Gradle 9.x, Kotlin 2.5, Boot 4.2). Plugin and flag
basics are in [kotlin-spring-basics](kotlin-spring-basics.md#build-setup-gradle-kotlin-dsl).
Statements that name Boot 4.2.1 or Gradle 9.9.4 were run there; an older tag means not re-run.

Contents: [Know who owns each version](#know-who-owns-each-version) ·
[Importing the Spring Boot BOM](#importing-the-spring-boot-bom) ·
[Choosing and overriding versions](#choosing-and-overriding-versions) ·
[Multi-module structure](#multi-module-structure) ·
[Kotlin compiler configuration](#kotlin-compiler-configuration) ·
[Excluding dependencies](#excluding-dependencies) ·
[Build behavior and verification](#build-behavior-and-verification) · [Gotchas](#gotchas)

## Know who owns each version

Before changing any version, find its authority:

| What | Usually owned by |
|---|---|
| Gradle itself | `gradle/wrapper/gradle-wrapper.properties` (change with `./gradlew wrapper --gradle-version X`). Use 9.9.4 or later: 9.9.3 has GHSA-586q-8676-p43g and GHSA-882j-w269-vr32 |
| Plugins (Boot, Kotlin, ktlint) | `plugins { }` in the root script, `pluginManagement` in `settings.gradle.kts`, or a version catalog |
| Spring-managed libraries (Spring, Jackson, Hibernate, Kafka, Testcontainers, kotlinx-coroutines, Kotlin stdlib) | The Spring Boot BOM |
| Everything else | Version catalog (`gradle/libs.versions.toml`) or `extra` properties in the root script |
| JDK | Toolchain (`jvmToolchain(N)`) plus the foojay resolver in `settings.gradle.kts` |

- Remove an explicit version before adding one. If the BOM manages a library, a hard-coded version
  in a module can change the tested combination; whether it wins depends on the mechanism below.
- Align library **families**, not single artifacts (all of Jackson, all of Netty, Kotlin stdlib +
  reflect, and the kotlinx-coroutines modules). Coroutines has its own version numbering: choose a
  release compatible with Kotlin, not the compiler's version number. Mixed family versions compile
  and then fail at runtime with `NoSuchMethodError`/`NoClassDefFoundError`.

## Importing the Spring Boot BOM

Two mechanisms, with different override rules. Check which one the build uses.

| Mechanism | How | Overriding one managed version |
|---|---|---|
| Gradle platform | `implementation(platform(SpringBootPlugin.BOM_COORDINATES))` | Gradle conflict resolution picks the **highest** requested version: an explicit higher version wins, an explicit **lower** version loses to the BOM. Boot's `xxx.version` properties do **not** apply |
| `io.spring.dependency-management` plugin | Applied alongside the Boot plugin | Set the BOM property, e.g. `extra["kotlin-coroutines.version"] = "1.11.0"`. An explicitly declared version wins in both directions (Maven-style) |

- `enforcedPlatform(...)` forces the BOM's versions over everything, including higher versions other
  dependencies need, and a library published with it imposes that on its consumers. Use a plain
  `platform` for anything reusable.
- Do not switch mechanisms as a side effect. They resolve differently (the dependency-management
  plugin can downgrade a version another BOM asked for; a platform lets the highest requested version
  win).
- Property names are the BOM's own (read them from the `spring-boot-dependencies` POM): for example
  `kotlin.version`, `kotlin-coroutines.version`, `jackson-bom.version`.
- **Boot 4.2.1's BOM defaults to Kotlin 2.4.21**, behind a Kotlin Gradle plugin 2.5. What ends up on
  the runtime classpath with plugin 2.5.0 (Gradle 9.9.4, measured):

  | Build | `kotlin-stdlib` | `kotlin-reflect` |
  |---|---|---|
  | `platform(...)`, `kotlin("reflect")` declared without a version | 2.5.0 | 2.5.0 |
  | `platform(...)`, `kotlin-reflect` only transitive (`jackson-module-kotlin`) | 2.5.0 | 2.4.21, no message at compile or run time |
  | dependency-management plugin and Boot plugin, `kotlin.version` unset | 2.5.0 | 2.5.0 (the Boot plugin sets `kotlin.version` to the Kotlin plugin's version) |
  | dependency-management plugin with `mavenBom(SpringBootPlugin.BOM_COORDINATES)`, no Boot plugin (a library module) | 2.5.0 | 2.4.21, but `compileKotlin` fails first: `KotlinToolchainsImpl could not be instantiated`. `extra["kotlin.version"] = "2.5.0"` fixes both |
  | dependency-management plugin, `extra["kotlin.version"] = "2.4.21"` | 2.5.0 | 2.4.21, but `compileKotlin` fails first: `NoClassDefFoundError: org/jetbrains/kotlin/components/ClassLoadersCache` |

  The last two rows fail because the property also manages the compiler artifacts the Kotlin plugin
  resolves for itself (`kotlin-compiler-embeddable` 2.5.0 → 2.4.21 next to `kotlin-build-tools-impl`
  2.5.0). Under the dependency-management plugin, `kotlin.version` must equal the Kotlin plugin's
  version: leave it unset where the Boot plugin is applied, set it where it is not (declaring
  `kotlin("reflect")` there does not help: still 2.4.21 and the same failure). Either way, confirm the
  effective alignment rather than assuming it:
  `./gradlew :app:dependencyInsight --dependency kotlin-stdlib --configuration runtimeClasspath`
  (stdlib and `kotlin-reflect` should match the compiler you build with; check coroutines separately
  against its own BOM and Kotlin compatibility).
- **Every module that uses Spring needs the BOM**, including test-only and library modules. A module
  without it resolves whatever versions transitive dependencies ask for. That module's classpath can
  then carry an old Spring (for example `spring-core` 5.3.31 from an old `spring-data-commons`) while
  the application module resolves 7.x, even after Boot was upgraded. (Within one classpath Gradle
  picks one version per artifact, but different Spring artifacts can still end up on different
  versions.) (Maven `optional` dependencies are not
  inherited, so not every old library drags Spring in; check with `dependencyInsight`.) Apply the BOM in the shared convention, not per module.

## Choosing and overriding versions

- **Check the resolved version against the publisher's advisories**, for a new version and for the one
  the BOM gives you. Print it, then read the advisories (Spring projects publish at
  [spring.io/security](https://spring.io/security), most others in their repositories, one per artifact for
  Jackson):

  ```sh
  ./gradlew :app:dependencyInsight --dependency tools.jackson.core:jackson-databind --configuration runtimeClasspath
  for repo in FasterXML/jackson-core FasterXML/jackson-databind; do
    gh api --paginate "repos/$repo/security-advisories" \
      --jq '.[] | .ghsa_id as $id | .vulnerabilities[] | [$id, .package.name, .vulnerable_version_range, .patched_versions] | @tsv'
  done
  ```

- **A clean scan or a quiet release note is not evidence.** Nine days after publication, OSV and the GitHub
  advisory database had no entry for the advisories against Jackson 3.1.9 (`tools.jackson.core`), and six
  days after for those against Boot 4.2.0, Framework 7.1.0 and Security 7.2.0; the release notes of Boot
  4.2.1 and Framework 7.1.1, which fix the Spring ones, do not mention a CVE. The spring.io page shows only
  the newest 25 entries, which can all be from one day; `https://spring.io/sitemap-0.xml` lists every one.
- **Boot 4.2.1 still manages Jackson 3.1.9 and 2.21.9.** 3.1.10 and 2.21.10 fix three advisories
  (conditions and effects as published, not run):
  - GHSA-qfgh-52x5-cx93, `jackson-core`: untrusted JSON parsed from bytes, as Spring MVC and WebFlux do;
    excessive CPU use.
  - GHSA-wvjw-39xc-4jxc, `jackson-databind`: nested polymorphic values; excessive CPU and memory use.
  - GHSA-6rrf-47c2-6jh9, `jackson-databind`: deduction-based polymorphic typing; the type validator's check
    for unsafe base types is bypassed.

  A Boot 4.2.1 MVC application ran with 3.1.10. Raising a managed version before the next Boot release
  (measured on Boot 4.2.1):

  | Build | Override | Resolved |
  |---|---|---|
  | dependency-management plugin | `extra["jackson-bom.version"] = "3.1.10"`, `extra["jackson-2-bom.version"] = "2.21.10"` | 3.1.10, 2.21.10 |
  | `platform(...)` | the same `extra` properties | 3.1.9, 2.21.9; the build passes without a message |
  | `platform(...)` | `implementation(platform("tools.jackson:jackson-bom:3.1.10"))`, `implementation(platform("com.fasterxml.jackson:jackson-bom:2.21.10"))` | 3.1.10, 2.21.10 |
  | `enforcedPlatform(...)` | the same two platforms | 3.1.9, 2.21.9; `kotlin-stdlib` and `kotlin-reflect` are also forced down to 2.4.21 |

- Set the `extra` properties at project level, in the module or in the root project. Inside
  `dependencies { }`, `extra` belongs to that block: the build passed and 3.1.9 stayed
  (`project.extra["jackson-bom.version"]` works there).
- Raise the family through its BOM, not one artifact: under the dependency-management plugin an explicit
  `jackson-core:3.1.10` left `jackson-databind` at 3.1.9.
- Remove the override when Boot catches up. Under the dependency-management plugin a stale one holds the
  library back (`jackson-bom.version` 3.1.8 on Boot 4.2.1 resolved 3.1.8); under `platform` the higher
  version wins.
- **Each BOM is raised on its own.** Boot 4.2.1 with `spring-cloud-dependencies:2026.0.0` still resolves
  Gateway 5.1.0 (2026.0.1 brings 5.1.1), and `extra["spring-framework.version"] = "7.1.1"` on Boot 4.2.0
  (dependency-management plugin; under `platform` it does nothing) leaves Security at 7.2.0. Prefer the
  newest Boot patch, and print the resolved versions again afterwards.

## Multi-module structure

```text
settings.gradle.kts          // include("domain", "application", "infrastructure"), foojay toolchain resolver
build.gradle.kts             // plugin versions (apply false) + shared conventions
domain/                      // pure Kotlin, no Spring
application/                 // Spring app: the only module with the Boot plugin's bootJar
infrastructure/              // adapters (JPA, Kafka, HTTP clients)
```

- Declare plugin versions once in the root `plugins { }` with `apply false`, then apply without
  versions in modules.
- Shared configuration: prefer **convention plugins** (`build-logic/` included build, or `buildSrc`)
  over `subprojects { }`/`allprojects { }`. Cross-project configuration works, but it blocks Gradle's
  isolated projects, is harder to reason about, and root-level blocks such as `kotlin { }` configure
  only the root project. Follow the existing structure; do not migrate as a side effect.
- In a `build-logic` included build, plugins used by convention scripts are ordinary
  `implementation` dependencies of `build-logic` (for example
  `implementation("org.jetbrains.kotlin:kotlin-gradle-plugin:2.5.0")`). Root `apply false`
  declarations do not reach it, a version catalog must be imported into it explicitly, and catalog
  aliases cannot be used in a precompiled script's `plugins { }` block.
- **Apply the Spring Boot plugin only to the application module.** In a library module without a main
  class, `assemble`/`build` fail on `bootJar` ("Main class name has not been configured"). Where the
  plugin applies, the ordinary jar gets the classifier `plain` (`lib-plain.jar`), next to the boot jar
  when there is a main class (Boot 4.2.1, measured). Libraries need `java-library` plus the BOM. If the
  plugin must stay, disable `bootJar` there (`tasks.named("bootJar") { enabled = false }`); `assemble`
  then builds only `lib-plain.jar`.
- `api` vs `implementation`: `api` leaks the dependency to consumers' compile classpath. Use
  `implementation` unless the type appears in the module's public API. Leaked dependencies make
  conflicts appear only in downstream modules.
- Shared test data across modules: `java-test-fixtures` (`src/testFixtures`), consumed with
  `testImplementation(testFixtures(project(":domain")))`. The fixtures source set has its own
  configurations: a BOM declared on `implementation` does not reach it. Add
  `testFixturesImplementation(platform(...))` (or `testFixturesApi(platform(...))` when consumers need
  the constraints).
- Keep `domain` free of Spring (no BOM-managed Spring dependencies) if the architecture says so, and
  let the build enforce it; a stray `implementation("org.springframework:spring-context")` is
  easier to catch in review than a package import. Dependencies also arrive from shared build logic:
  a root `subprojects { dependencies { ... } }` block or a convention plugin adds them to `domain`
  without any change in its own build file. Guard the boundary with a test that fails when it breaks:
  an architecture test (ArchUnit, Konsist) for imports, plus a check that forbidden classes are absent
  from the module's test runtime classpath (`Class.forName` expecting `ClassNotFoundException`), which
  catches dependencies injected by shared build logic.

## Kotlin compiler configuration

```kotlin
// in each module's build file or a convention plugin, not the root build of a multi-module project
kotlin {
    jvmToolchain(25)
    compilerOptions {
        freeCompilerArgs.addAll("-Xjsr305=strict")
    }
}
```

- `jvmToolchain(25)` also sets the bytecode target to 25: the artifacts will not run on a Java 21
  runtime. Match the toolchain (or `jvmTarget`) to the JDK in the deployed image. The toolchain is not
  the JVM that runs Gradle itself (the daemon JVM is configured separately).
- **A module without a toolchain compiles with the JDK that runs Gradle**, and its bytecode target
  follows that JDK. The same sources then produce Java 21 bytecode on one machine and Java 25 on
  another. Set the toolchain in every module (a root `kotlin { }` block reaches only the root project)
  and check the result with `javap -v` (`major version`) on a module class.
- Do not add `-Xjvm-default=...`: Kotlin 2.2 replaced it with `-jvm-default` and made generating JVM
  default methods for interface functions the default. On 2.4 and 2.5 the old flag is only a
  deprecation warning but still takes effect (`-Xjvm-default=all` drops the `DefaultImpls` classes, a
  binary compatibility change; checked on 2.5.0).
- Use `compilerOptions { }`. The old `kotlinOptions { }` block no longer compiles with the Kotlin
  Gradle plugin 2.4 or 2.5 (build-script compilation error); it was deprecated earlier in 2.x.
- The Kotlin Gradle plugin version, the Kotlin stdlib version, and Boot's managed Kotlin version must
  agree. If the build pins the plugin to a newer Kotlin than Boot manages, make sure the stdlib and
  `kotlin-reflect` follow the plugin (under a plain `platform` they do when declared as
  `kotlin("reflect")` without a version). A `kotlin-reflect` that arrives only transitively stays at the BOM's version
  under a plain `platform` (2.4.21 with Boot 4.2.1 and Kotlin 2.5.0; 2.3.21 with Boot 4.1.1 and
  Kotlin 2.4.10), without a warning ([table above](#importing-the-spring-boot-bom)).
- Annotation processing: `spring-boot-configuration-processor` (IDE metadata for
  `@ConfigurationProperties`) needs **kapt** in Kotlin; it has no KSP processor. kapt is in
  maintenance mode and slows builds. Add it only if the project wants the metadata.

## Excluding dependencies

- A per-dependency `exclude` applies to **that declaration only**. If another dependency brings the
  same artifact in through a different path (for example a starter that itself depends on
  `spring-boot-starter-web`), the excluded artifact is back.
- Find every path with `./gradlew :app:dependencyInsight --dependency tomcat-embed-core --configuration runtimeClasspath`.
- Verify the packaged result, not the declaration: `unzip -l app/build/libs/app.jar | grep tomcat`.
- Prefer declaring the pieces you need over a starter plus exclusions. `configurations.all { exclude }`
  works but hides the intent; use it deliberately and comment why.
- **In Boot 4 the library alone does not switch a feature on.** Auto-configuration moved out of
  `spring-boot-autoconfigure` into per-technology modules that the starters bring. With
  `org.flywaydb:flyway-core` (or `org.liquibase:liquibase-core`) and no `spring-boot-starter-flyway`
  (`-liquibase`), the application compiles and starts and no migration runs: no history table, no
  Flyway or Liquibase entry in the conditions report (Boot 4.2.1, H2; the starter migrated). A
  library-only declaration carried over from a Boot 3 build is the usual cause. Declare the starter,
  or the Boot module when you declare pieces (`spring-boot-flyway` alone migrated and brought
  `flyway-core`, and `spring-boot-liquibase` alone did the same with `liquibase-core`).

## Build behavior and verification

- **Non-UTF-8 locale and non-ASCII test names (Gradle 9.7.0, Linux containers):** `:test` fails with
  "Could not generate test report ... Malformed input or input contains unmappable characters" when
  the daemon runs under a non-UTF-8 locale (`LC_CTYPE=POSIX`, common in containers; `sun.jnu.encoding`
  is then `ANSI_X3.4-1968`) and a test name contains a non-ASCII character (an em dash was enough). No
  result XML is written either, so the run proves nothing. Rerun with `LC_ALL=C.UTF-8`; in the Linux
  container where this was seen, Gradle started a fresh daemon for the new locale. On macOS (Temurin
  25) the failure does not occur, since `sun.jnu.encoding` stays `UTF-8` under `POSIX`, and the same
  daemon was reused for every locale. If a rerun still fails, `./gradlew --stop` first.

- Run verification builds with warnings visible, as two runs: `./gradlew build --console=plain` for
  Kotlin `w:` lines and `./gradlew build --warning-mode all --console=plain` for Gradle
  deprecations. Without `--warning-mode all`, Gradle prints only a one-line "Deprecated Gradle
  features were used" summary, and `-q` hides even that, so "no warnings" from a quiet build is not
  evidence. (Kotlin compiler diagnostics for build scripts are a separate channel and can be hard
  errors regardless of warning mode.) The flag has a cost for Kotlin sources: Gradle then renders
  compiler warnings as "Problem found" blocks and shows at most 15 per diagnostic without a notice
  (15 of 22 and 15 of 19 on Gradle 9.9.4 with KGP 2.5.0, also 9.8.2 and KGP 2.4.21; Gradle 9.7.1
  with Kotlin 2.4.10 stopped at 15 too), and `build/reports/problems/problems-report.html` gives
  only a count past those 15. The default output listed every `w:` line. Read Kotlin warnings from a
  run without the flag that actually compiles: an UP-TO-DATE `compileKotlin` prints none, and with
  `org.gradle.caching=true` neither does one restored FROM-CACHE after `clean`. Add `--rerun-tasks`
  (or `compileKotlin --rerun`, or `clean` with `--no-build-cache`).
- Deprecated Kotlin DSL forms to avoid in new code (Gradle 9.7.0 to 9.9.4 warn about all three,
  "scheduled to be removed in Gradle 10"; 9.5.1 is silent): `val x: String by extra`, `val x by extra("1.2.3")` and
  `val t by tasks.getting`. Use `extra["x"] as String` and `tasks.named<T>("x") { }`. If Dependabot
  updates versions in the build script, declare them in a form its parser reads (a version catalog,
  `extra["x"] = "1.2.3"`, or `extra.set("x", "1.2.3")`) and keep the reads separate; test a new form
  before relying on it.
- Configuration cache: if the project enables it (`org.gradle.configuration-cache=true`), task actions
  must not access `Project` at execution time or capture unsupported objects; pass values through
  providers and task inputs. Separately, prefer lazy task APIs (`tasks.register`/`named`) over eager
  ones (`tasks.create`/`getByName`) for configuration time.
- `gradle.properties` is often machine-specific (heap sizes, daemon options) and sometimes
  git-ignored. CI jobs that do not generate it run with default heaps: pass the needed JVM options on
  the command line in CI (`-Dorg.gradle.jvmargs=... -Pkotlin.daemon.jvmargs=...`).
- Budget memory as a whole: the Gradle daemon, the Kotlin compile daemon (which inherits Gradle's
  heap settings unless configured, and can be more than one), and parallel test workers. A tool that
  runs inside the compiler (static analysis) raises the compiler's needs.
- `kotlin.incremental=false` turns off incremental compilation (on by default); it is independent of
  the build cache.
- `FROM-CACHE` means the task's inputs matched an existing cache entry. It is weak evidence either
  way: inputs can match an earlier state, and normalization can reuse results across dependency
  changes. Verify a dependency change by the resolved versions (`dependencyInsight`), not by task
  outcomes.
- If the build uses dependency locking or verification metadata (`gradle.lockfile`,
  `gradle/verification-metadata.xml`), update them intentionally: `--write-locks` per affected
  project/configuration (a root invocation does not cover every subproject), and review new checksums
  instead of regenerating blindly.
- Boot's layered jar puts project-module dependencies in the `application` layer by default; custom
  layers are needed only if module jars should be cached separately in images.

## Gotchas

- Agent adds a hard-coded version for a BOM-managed library - remove it and let the BOM decide.
- Agent sets `extra["xxx.version"]` in a build that imports the BOM as a `platform()` - the property is ignored.
- Agent adds a new module without the BOM - old transitive Spring/Jackson versions appear on its classpath.
- Agent applies the Spring Boot plugin to library modules - `bootJar` expects a main class.
- Agent uses `api` by default - dependencies leak into every consumer.
- Agent excludes a transitive artifact on one declaration and calls it done - check other paths and the packaged jar.
- Agent verifies with `./gradlew -q build` and reports "no warnings" - quiet mode hides them.
- Agent writes `kotlinOptions { }` (compile error on KGP 2.4+) or `by extra` (deprecated) - use `compilerOptions { }` and `extra["x"]`.
- Agent sets `extra["kotlin.version"]` to the BOM's Kotlin under the dependency-management plugin while the Kotlin plugin is newer - `compileKotlin` fails with `NoClassDefFoundError` because the compiler artifacts get downgraded too; leave it unset or equal to the plugin version.
- Agent imports the Boot BOM with `mavenBom(...)` in a library module without the Boot plugin while the Kotlin plugin is newer than the BOM's Kotlin - `compileKotlin` fails there; set `extra["kotlin.version"]` to the plugin's version.
- Agent raises a vulnerable library with `extra["x.version"]` in a `platform()` build, or trusts a scanner that reports nothing - the old version stays without a message; add the library's own BOM as a second `platform` and print the resolved version.
- Agent declares a lower version than the BOM under `platform()` expecting a downgrade - the higher BOM version wins; use `strictly` or the BOM property with the dependency-management plugin.
- Agent puts compiler options in a root `kotlin { }` block of a multi-module build - only the root project gets them.
- Agent adds kapt for the configuration processor without being asked - it slows every build.
- Agent declares `flyway-core` or `liquibase-core` alone in a Boot 4 build - it starts without migrating; add `spring-boot-starter-flyway` or `spring-boot-starter-liquibase`.

## Official sources

- [Spring Boot Gradle plugin](https://docs.spring.io/spring-boot/gradle-plugin/index.html)
- [Gradle: sharing build logic (convention plugins)](https://docs.gradle.org/current/userguide/sharing_build_logic_between_subprojects.html)
- [Gradle: platforms and BOMs](https://docs.gradle.org/current/userguide/platforms.html)
- [Kotlin Gradle plugin compiler options](https://kotlinlang.org/docs/gradle-compiler-options.html)
