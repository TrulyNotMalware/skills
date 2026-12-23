---
name: python-fastapi
description: >
  Conventions and pitfalls for Python + FastAPI backends (Pydantic v2, SQLAlchemy 2 async, pytest).
  Use when writing, reviewing, refactoring, or debugging FastAPI code: lifespan, Depends and yield
  dependencies, routing, request and response models, forms, def vs async def, middleware, Pydantic
  validators and settings, SQLAlchemy AsyncSession, transactions, MissingGreenlet, pagination,
  Alembic migrations, asyncio tasks, cancellation and timeouts, exception handlers, streaming,
  generator endpoints and JSON Lines, SSE, WebSockets, background jobs, httpx and retries, JWT auth,
  CORS, webhooks, SSRF, logging, metrics, tracing, health checks, Kafka (aiokafka), Redis and arq,
  tests (pytest-asyncio, TestClient, AsyncClient, DB fixtures), pyproject,
  dependency versions and CVEs, uv, ruff, mypy, uvicorn and fastapi run. Also use when FastAPI "silently does the wrong thing" (a write that is not
  committed, a handler that blocks every request, a test that passes while the real server fails).
  Not for Django or Flask.
---

# Python + FastAPI

FastAPI code fails quietly more often than loudly. The framework accepts almost any function
signature, runs sync and async code side by side, and sends the response before default request-scoped
dependency cleanup runs. Most agent mistakes come from code that imports, starts, and passes
direct-call unit tests, but behaves differently once a real request goes through the ASGI stack,
or once the process runs under a real server with more than one worker. This skill lists those
cases. Read the matching reference file before editing that area.

## Target versions

Verified 2026-09-30 by running code, extended 2026-10-13 to 2026-10-26 (FastAPI 0.162), and
re-verified 2026-12-03 on Python 3.15.2 (3.14.10 for comparison, macOS arm64), FastAPI 0.165.0,
Starlette 1.10.0, Pydantic 2.14.4, pydantic-settings 2.16.3, uvicorn 0.55.0, SQLAlchemy 2.1.9,
httpx 0.29.0, httpx2 2.17.0, pytest 9.2.0, pytest-asyncio 1.5.0, sse-starlette 3.7.1 and
opentelemetry-instrumentation-fastapi 0.66b3 (HTTP, ORM-on-SQLite, tooling and server claims run
against real uvicorn on asyncio and uvloop, h11 and httptools; claims that need PostgreSQL 17,
Redis 8.12, Docker or nginx re-run with asyncpg 0.32, redis-py 8.2 and arq 0.25 and 0.28; Kafka
claims re-run with aiokafka 0.15 against Kafka 4.3, three brokers),
and extended 2026-12-04 on FastAPI 0.165.1 (0.146 to 0.150, 0.155, 0.161.1 and 0.162.0 for
version boundaries), uvicorn 0.55.0, opentelemetry-sdk 1.45.3, python-jose 3.5.0, pytest-xdist
3.8.0, pip 26.3 and uv 0.13.12 (the statements added that day; the passlib and bcrypt statements
re-run on passlib 1.9.6 and bcrypt 5.1.0, except the hashing time).
Re-verified 2026-12-23 on Python 3.15.3, FastAPI 0.168.4 (0.166 to 0.168.3 for boundaries), Starlette
1.11.2, uvicorn 0.58.0, SQLAlchemy 2.1.10, SQLModel 0.0.51, httpx2 2.18.1, sse-starlette 4.0.1,
redis-py 8.2.1, opentelemetry-sdk 1.46.2 with instrumentation-fastapi 0.67b2, pytest-xdist 3.9.0,
fastapi-cli 0.0.35 and uv 0.14.0. Not re-run then, and still tagged with the older versions: Alembic,
pagination plans, arq, Kafka, tenacity, nginx, Docker `CMD`, gunicorn, and SSRF over HTTP/2.
Version-bound statements in this skill and its references are tagged `(FastAPI 0.168)` or similar;
when the project upgrades, re-check those first.

| Component | Baseline | Notes |
|---|---|---|
| Python | 3.15 | From 3.14: lazy annotations (PEP 649), `asyncio.get_event_loop()` no longer creates a loop. 3.15: UTF-8 mode by default. Every stack package installs from cp315 wheels; older pins build from source (pydantic 2.13, uvloop 0.22, asyncpg 0.31) or fail (orjson 3.11) |
| FastAPI | 0.168.x | Starlette 1.11; `Depends(scope=...)` from 0.121, `scope="lifespan"` from 0.166 (0.165 accepts it and runs the dependency per request), `Depends(max_concurrency=...)` from 0.163, `max_body_size` from 0.164, `form_limits` from 0.165 (not in 0.162 to 0.164), `Annotated` aliases in `dependencies=` from 0.167, `@contextmanager` dependencies from 0.168; native OpenTelemetry (`telemetry=`), whose exporter auto-setup is opt-in from 0.143 (`FASTAPI_OTEL_AUTO_CONFIGURE=true` or `auto_configure`); fastapi-cli 0.0.35 |
| Pydantic | 2.14.x | pydantic-settings 2.16 |
| SQLAlchemy | 2.1.x async | asyncpg 0.32; `greenlet` only through the `asyncio` extra |
| Server | uvicorn 0.58 | `--workers` spawns, it does not fork; `--timeout-lame-duck` (0.57+) does not end open streams |
| HTTP client | httpx 0.29 | Starlette 1.11 prefers `httpx2` (2.18) for `TestClient`; `fastapi[standard]` installs both from 0.144; see testing |
| Tests | pytest 9.2, pytest-asyncio 1.5 | anyio 4.16 underneath |
| Auth | PyJWT 2.15, bcrypt 5.1 | passlib 1.7.4 does not work with bcrypt 5; passlib 1.9.5 and 1.9.6 do |
| Messaging, cache | aiokafka 0.15, redis 8.2, arq 0.25 | the arq 0.25 worker does not start on Python 3.14 or 3.15 unless a loop is set first; arq 0.28 fixes it but requires `redis<6` (pip refuses it next to redis-py 8) |
| Tooling | ruff 0.17, mypy 2.5, uv 0.14 | |
| Where the project uses them | Alembic 1.20, tenacity 9.2, SQLModel 0.0.51, asyncer 0.0.20 | |

The project's own files win over this table. Read `pyproject.toml`, the lock or requirements files,
and the root `AGENTS.md`/`CLAUDE.md` before changing anything version- or convention-related.
Check the installed versions (`pip list`), not the declared ranges.

### Choosing a version

Before a version goes into a manifest, and whenever one is raised, check it for published
vulnerabilities. A clean scanner run is not enough:

1. Put the candidate into the manifest on a scratch copy or branch, lock, and scan the result, not the
   old lock: `uv lock && uv audit --locked` (uv 0.14, experimental; transitive packages and the `dev`
   group included, for every platform in the lock). For a fully pinned requirements file:
   `pip-audit --disable-pip --no-deps --strict -r requirements.txt` (2.10); without `--disable-pip` it
   builds source distributions, which runs their code, and it skips lines whose marker excludes the
   machine it runs on. Read the output, not only the exit code: `1` also means a stale lock
   (`uv audit --locked`) or a failed connection (`pip-audit`). Without `--locked`, `uv audit` rewrites
   a stale `uv.lock`; with `--frozen` it audits the stale one and says nothing.
2. Read the project's own advisories. They reach the scanners' databases late or not at all: for
   FastAPI 0.163.1, Starlette 1.10.0, SQLAlchemy 2.1.9, Pydantic 2.13.0, httpx2 2.17.1 and
   python-multipart 0.0.34, each covered by an advisory in its repository, both tools reported nothing.

   ```sh
   gh api --paginate 'repos/Kludex/starlette/security-advisories?state=published&per_page=100' \
     --jq '.[] | .ghsa_id as $id | .vulnerabilities[]? |
       [$id, .package.name, .vulnerable_version_range, .patched_versions] | @tsv'
   ```

3. Take the newest patch release of the line. When you stay on an affected version, name the advisory
   and the condition it needs (feature used, input an attacker controls) in your report.

Minimum versions on the current release lines, by the advisories published at the last verification:
FastAPI 0.163.2, Starlette 1.11.2, Pydantic 2.14.2, SQLAlchemy 2.1.10 (2.0.59 on the 2.0 line), httpx2 2.18.0,
python-multipart 0.0.36, PyJWT 2.15.0, opentelemetry-api 1.45.2.

## Workflow

1. **Read the project's existing patterns first.** Find one existing router, service, model and
   test and follow their style (dependency aliases, error shape, settings access, test client).
   Consistency with the codebase beats this skill's defaults.
   FastAPI ships its own agent skill inside the package (`fastapi/.agents/skills/fastapi/`, from
   0.133.1), matched to the installed version; `python -c "import fastapi, pathlib;
   print(pathlib.Path(fastapi.__file__).with_name('.agents'))"` prints where it is. Use it for
   current API shapes and style. This
   skill adds what fails silently; where the two differ on behavior (`fastapi run` for a service
   that streams, `def` as the default for dependencies), follow the measured statement here.
2. **Open the relevant reference** from the table below before writing code in that area.
3. **Verify through the ASGI stack, not around it.** Dependency resolution, response filtering,
   parameter sources, and cleanup order are invisible to tests that call the handler function
   directly. Prove a change with a request through a test client.
4. **Know what the in-process test clients hide.** They re-raise server exceptions, buffer streams
   and run background tasks before returning (`TestClient.stream()` is the exception from
   Starlette 1.9: it returns at once, runs background tasks only after the body is read to the end,
   and never runs them if the `with` block exits early), ignore timeouts and do not enforce
   `Content-Length`.
   For shutdown, streaming, disconnects, timeouts and anything about workers, run a real server.
5. Run the project's linter, type checker and tests before reporting completion.

When **diagnosing** (unexpected `422`, a value that is not persisted, a hanging service, startup
state that is missing, flaky tests), gather evidence before editing: the full traceback from the
server log, the exact request, the installed versions, and whether the code runs on the event loop
or in a worker thread. To find what blocks the loop, run the server with `PYTHONASYNCIODEBUG=1`:
asyncio logs each step that holds the loop longer than 100 ms and its duration, under the stdlib
loop and uvloop alike. The task it names is uvicorn's request cycle, not the route, so match the
time against the access log. A `dictConfig` with `disable_existing_loggers=True` silences it unless
the config lists the `asyncio` logger. Report the broken mechanism, the concrete reason, the minimal
fix, and how you verified it. Do not add `try/except`, retries, or `def` in place of `async def`
just to make a symptom disappear.

## Always-on rules

- Annotate every function completely: each parameter and the return type, `-> None` included, in
  handlers, dependencies, private helpers, tests and fixtures alike. Give containers their type
  arguments (`list[str]`, not `list`). Never leave an annotation out because it is "obvious".
- Declare dependencies and parameters with `Annotated[...]`; give reused dependencies a module-level
  alias.
- Create clients, engines, pools, producers and consumers once in `lifespan`, or in a
  `scope="lifespan"` dependency (FastAPI 0.166+), and close them there.
  No `@app.on_event`, nothing loop-bound at import time.
- `async def` handlers call only awaitable I/O. Blocking calls go to a `def` handler or the
  threadpool; CPU-bound work goes to another process.
- Finish the commit before sending a success response: in the handler/service, or in a
  `scope="function"` dependency's exit code. Default request-scoped exit code is cleanup only.
- Separate request and response models. Every handler declares its response type; ORM objects are
  never the response model.
- Read configuration through a dependency, not from a module-level object.
- No process-local state for anything that must be shared between workers.
- Every task started with `asyncio.create_task` has an owner that keeps the reference, observes
  its failure, and cancels it at shutdown.
- Every network client has explicit timeouts; every cache key has a TTL; every message consumer
  and job is idempotent.

## Reference routing

| Task touches... | Read |
|---|---|
| App factory, `lifespan`, lifespan dependencies, `Depends` and `yield` dependencies, `max_concurrency`, route order and trailing slashes, router prefixes, `app.frontend()`, response filtering and returned instances, `ORJSONResponse`, `def` vs `async def`, threadpool size, calling async code from `def`, middleware, context variables, annotations | [reference/fastapi-basics.md](reference/fastapi-basics.md) |
| Pydantic v2 models, validators, coercion and strict mode, SQLModel table models, PATCH with `exclude_unset`, aliases, serialization and subclass instances, NaN, shared serializers, request body shapes, explicit `null`, forms, empty fields and checkboxes, optional parameter models, `BaseSettings`, environment variables, `NoDecode`, URL settings | [reference/pydantic-models.md](reference/pydantic-models.md) |
| Async engine and session, commit and rollback, savepoints, connection pool, batch jobs and per-item savepoints, concurrent queries, relationship loading, pagination, `MissingGreenlet`, server defaults and `onupdate`, `Enum`/`JSONB`/datetime columns, Alembic migrations and autogenerate | [reference/sqlalchemy-async.md](reference/sqlalchemy-async.md) |
| Background tasks and task ownership, cancellation, timeouts, `gather` vs `TaskGroup`, bounding fan-out, `to_thread`, executors and context variables, client disconnects, shutdown, Python 3.14+ loop API | [reference/asyncio-concurrency.md](reference/asyncio-concurrency.md) |
| Exception handlers and matching, error body shape, `422` input echo, status codes without bodies, error headers | [reference/web-errors.md](reference/web-errors.md) |
| `StreamingResponse`, generator endpoints and JSON Lines, Server-Sent Events, WebSockets and disconnect cleanup, `BackgroundTasks`, long-running jobs (`202` + status endpoint, enqueue after commit) | [reference/streaming-background.md](reference/streaming-background.md) |
| Calling other services with `httpx`: client lifecycle, cookie jar, timeouts (per read, pool), exception hierarchy, retries and tenacity, redirects, streaming pass-through | [reference/http-clients.md](reference/http-clients.md) |
| Bearer tokens and JWT verification, FastAPI security schemes, scopes and authorization, password hashing (bcrypt 5, passlib), request body size and form limits, `python-jose`, CORS and CSRF, proxy headers and client IP, webhook signatures and dedupe, SSRF and user-supplied URLs | [reference/security.md](reference/security.md) |
| Logging configuration and uvicorn loggers, structlog context, Prometheus labels, where to measure, multi-worker registries, OpenTelemetry (native and contrib, 0.143 auto-setup, metric cardinality limit, span export timeout), health and readiness endpoints and their status codes and timeouts | [reference/config-observability.md](reference/config-observability.md) |
| Kafka with `aiokafka`: producer lifecycle and `send` futures, idempotence, consumer groups and offsets, commits and redelivery, heartbeats and blocking, poison messages, transactional outbox | [reference/kafka-aiokafka.md](reference/kafka-aiokafka.md) |
| Redis with `redis.asyncio`: client defaults, timeouts and retries, bytes vs str, TTL pitfalls, locks, pipelines, rate limits and failing closed; job queues (`arq`) | [reference/redis-cache-queues.md](reference/redis-cache-queues.md) |
| pytest-asyncio modes and loop scopes, `TestClient` vs `AsyncClient`, lifespan in tests, `dependency_overrides`, database fixtures with rollback, pytest-xdist, what to assert; framework-free pytest and mock pitfalls are in python-style | [reference/testing.md](reference/testing.md) |
| `pyproject.toml`, extras and dependency groups, lock files and uv (`--locked`, `--frozen`, `uv run`, `uv format`, `uv check`), several package indexes and dependency confusion, ruff (`ASYNC`, `FAST`, `RUF006`), mypy with the pydantic plugin, uvicorn workers and proxy flags, `--root-path`, own signal handlers, `fastapi run`, container basics | [reference/packaging-tooling.md](reference/packaging-tooling.md) |

## Gotchas

These are the failures that start fine and pass direct-call unit tests. Each reference file has its
own, longer list.

- Agent commits after `yield` in a default request-scoped session dependency - the response is sent
  first, so a failed commit still returns `200`.
  See [fastapi-basics](reference/fastapi-basics.md#dependencies-with-yield).
- Agent adds `lifespan` next to existing `@app.on_event` handlers - those handlers silently stop
  running.
- Agent uses `Depends(get_client, scope="lifespan")` on FastAPI 0.165, or overrides it after
  `TestClient` has started - no error: a new client per request, or the real client in the test.
  See [fastapi-basics](reference/fastapi-basics.md#lifespan-dependencies).
- Agent calls blocking code (`requests`, `time.sleep`, sync drivers, password hashing) in an
  `async def` handler - every request of the process waits.
- Agent calls an `async def` function without `await` - nothing runs and nothing is raised.
- Agent declares a list parameter without `Query()` - it becomes a request body and the query string
  is ignored.
- Agent adds `from __future__ import annotations` to a module with locally defined models - they
  become query parameters and the application still starts.
- Agent sets `docs_url=None` for production - `/redoc` and `/openapi.json` stay public; use
  `openapi_url=None`.
- Agent returns an updated ORM entity with an `onupdate=func.now()` column - the commit succeeded,
  the response is `500`. See [sqlalchemy-async](reference/sqlalchemy-async.md#server-generated-values).
- Agent puts `ConfigDict(strict=True)` on a request model with `Decimal`, `UUID` or `datetime`
  fields - every request is rejected with `422`.
- Agent keeps the default `422` body on an endpoint that receives credentials - a missing sibling
  field echoes the password back. See [web-errors](reference/web-errors.md#validation-errors).
- Agent starts work with `asyncio.create_task` and drops the reference - failures are unobserved,
  and under SIGTERM the task vanishes without `finally`.
- Agent returns a `StreamingResponse` (or an sse-starlette response) over an endless generator that
  never awaits - after one client disconnects the event loop spins and the service stops answering.
- Agent writes a generator endpoint (a handler that yields) without a `response_class` - the bytes
  are sent as JSON Lines, or every request fails with `500` when the app or router sets a
  `default_response_class`; an `HTTPException` before the first `yield` arrives as `200` with an
  empty body. See [streaming-background](reference/streaming-background.md#generator-endpoints).
- Agent serves `fastapi.sse` or returned `StreamingResponse` endpoints through `fastapi run` - on
  SIGTERM it waits for each open stream to end, for an endless one until SIGKILL; it has no
  `--timeout-graceful-shutdown`. Start uvicorn directly.
- Agent retries httpx calls on `ConnectionError`, `TimeoutError` or `OSError` (as popular guides
  suggest) - httpx exceptions derive from none of them; nothing is retried.
  See [http-clients](reference/http-clients.md#retries).
- Agent sets `timeout=10` on an httpx call to bound it - the timeout is per read; a dripping
  response runs as long as it likes.
- Agent derives the client IP with `--forwarded-allow-ips '*'` or the wrong hop of
  `X-Forwarded-For` - each client picks its own address and its own rate-limit bucket.
- Agent verifies a webhook signature over the parsed model, or records the event id in its own
  commit before the effect - signatures never match, or a failed event is never retried.
- Agent checks a user-supplied URL's host and then lets httpx resolve it again, or sends the pinned
  request on a shared client - DNS rebinding reaches internal addresses, or another hostname rides
  the first one's TLS connection unchecked.
  See [security](reference/security.md#server-side-request-forgery).
- Agent lets a database or Redis error escape a readiness check or an auth rate limiter - `500`
  after a minute, or no answer at all from a stalled database, instead of a fast `503`; or unlimited
  logins when it fails open.
- Agent awaits cleanup in a streaming generator's `finally` - after a client disconnect the first
  `await` is cancelled and the rest is skipped, unlogged. See
  [streaming-background](reference/streaming-background.md#streamingresponse).
- Agent pins a version because the scanner reported nothing - advisories published only in the
  project's repository do not reach it. See [Choosing a version](#choosing-a-version).
- Agent combines `allow_origins=["*"]` with `allow_credentials=True` - any origin gets credentialed
  access; nothing rejects it.
- Agent points Alembic's `target_metadata` at `Base.metadata` without importing the model modules -
  autogenerate writes a migration that drops every table.
  See [sqlalchemy-async](reference/sqlalchemy-async.md#migrations-alembic).
- Agent uses a session- or module-scoped engine with pytest-asyncio's default loop scopes -
  asyncpg errors in every test or every second test, often without mentioning event loops.
- Agent tests only by calling handler functions, or trusts a green in-process test for behavior
  that depends on the server - dependency, validation, streaming and shutdown defects never appear.
- Agent proves task cleanup through `TestClient` - the client cancels leftover tasks itself when its
  loop closes, so a missing `owner.close()` stays invisible. See [testing](reference/testing.md#gotchas).
- Agent installs its own SIGTERM handler in `lifespan` to flush telemetry before exit - it replaces
  uvicorn's: the in-flight request gets `500` and the shutdown code never runs, or the process
  ignores SIGTERM. See [packaging-tooling](reference/packaging-tooling.md#serving).
- Agent declares a form checkbox as `bool = True` - an unchecked box sends nothing, so it can never
  be `False`. See [pydantic-models](reference/pydantic-models.md#forms-and-parameter-models).

## Maintaining this skill

When bumping the target versions: update the table above, then grep this directory for version tags
(`FastAPI 0.`, `Starlette 1.`, `Pydantic 2.`, `SQLAlchemy 2.`, `Python 3.`, `pytest-asyncio`,
`pytest 9`, `pytest-xdist`, `PyJWT`, `python-jose`, `bcrypt`, `passlib`, `pip 26`, `httpx 0.`, `httpx2`, `aiokafka`, `redis 8`, `arq`, `ruff 0.`, `uvicorn 0.`, `fastapi-cli`,
`uv 0.`, `Alembic`, `alembic`, `tenacity`, `SQLModel`, `sqlmodel`, `asyncer`, `sse-starlette`,
`structlog`, `prometheus-client`, `opentelemetry`, `respx`) and re-verify each tagged statement by
running it.
