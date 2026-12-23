# Project layout, dependencies, linting, type checking, serving

Applies to Python 3.15, ruff 0.17, mypy 2.5, uvicorn 0.58, uv 0.14, fastapi-cli 0.0.35. Follow
the project's existing tooling (`pip` + `requirements.txt`, `uv`, hatch, ...) rather than
introducing another; this file lists what each tool silently does or does not check.

Contents: [Dependencies](#dependencies) · [Linting with ruff](#linting-with-ruff) ·
[Type checking with mypy](#type-checking-with-mypy) · [Serving](#serving) · [Gotchas](#gotchas)

## Dependencies

- Declare the extras you rely on: `sqlalchemy[asyncio]` (without it, importing
  `sqlalchemy.ext.asyncio` fails), `pyjwt[crypto]` for RS256/ES256, `uvicorn[standard]` for
  `httptools`/`uvloop`/`websockets`, `httpx[http2]` for HTTP/2, `pydantic[email]` for `EmailStr`.
  A missing extra fails at first use, not at install, and not always loudly: without
  `pyjwt[crypto]`, `jwt.decode(token, algorithms=["RS256"])` raises `InvalidAlgorithmError`, a
  subclass of `InvalidTokenError`, so the usual `except InvalidTokenError: raise 401` turns a
  missing package into "every token is invalid".
- Pin what you deploy. Ranges in `pyproject.toml` describe compatibility; the deployed set comes
  from a lock file (`uv.lock`, `requirements.txt` from `pip-compile`/`pip freeze`) and is installed
  with `pip install --require-hashes` or `uv sync --locked`. A `Dockerfile` that runs
  `pip install fastapi` builds a different application every week.
- In a uv project (uv 0.13 and 0.14), `uv sync --locked` fails when `uv.lock` no longer matches
  `pyproject.toml`. `uv sync --frozen` skips that check and installs the stale lock with exit 0,
  without a dependency added to `pyproject.toml` since. Use `--locked` in CI and image builds. A
  plain `uv run` re-locks after a `pyproject.toml` edit and rewrites `uv.lock`; in CI run
  `uv run --locked` or set `UV_LOCKED=1`. From uv 0.14 `UV_LOCKED=1` and `UV_FROZEN=1` also stop
  `uv run script.py` for a script with inline metadata and no lock file of its own (exit 1); 0.13
  printed a warning and ran it unlocked.
- `uv sync` is exact: it uninstalls a package added with `uv pip install` (a plain `uv run` keeps
  it), and `--no-dev` uninstalls the `dev` group, which `uv sync` otherwise installs. `uv export`
  includes the `dev` group unless given `--no-dev`, so a `requirements.txt` exported for
  production carries the test tools (uv 0.13 and 0.14).
- `uv format` does not run the project's Ruff: with `ruff==0.16.10` locked and installed, uv 0.13.12
  and 0.14.0 resolved their own default range (`>=0.15, <0.16`), downloaded Ruff 0.15.22 and
  formatted with that; with `--offline` it fails (exit 2) even after an online run, unless
  `--version` names a Ruff that uv has already downloaded. Run `uv run ruff format` when the project
  pins Ruff, or pass `uv format --version <pinned>` (uv still downloads its own copy of that
  version). `uv check` (experimental) runs the project's ty only when ty is a project dependency or
  in the `dev` group; with ty in another group (`lint`, synced with `--group lint`) uv ignored it
  and downloaded the newest `ty<2` (ty 1.0.0 pinned; uv 0.13.12 ran 1.1.0, uv 0.14.0 ran 1.5.0).
- **Two indexes, one package name (dependency confusion).** pip with `--index-url` and
  `--extra-index-url` installs the highest version found on any of them: an internal `acme-utils`
  1.0.0 lost to a public 99.0.0, whichever index held which (pip 26.3). uv takes the first index
  that has the package and checks `--extra-index-url` **before** `--index-url`: the internal index
  as the extra one gave 1.0.0, the internal index as `--index-url` with the public one as extra gave
  99.0.0, and `--index-strategy unsafe-best-match` brings back pip's behaviour (uv 0.13.12 and
  0.14.0, the flag on `uv pip install`, `index-strategy` under `[tool.uv]` for `uv sync`). In a uv
  project an internal index listed before the public one wins, but once it lacks the package the
  resolution falls through to the public index. Pin each internal package the project depends on
  directly to its index, so that the resolution fails instead:

```toml
[[tool.uv.index]]
name = "internal"
url = "https://pypi.internal.example/simple"
explicit = true

[tool.uv.sources]
acme-utils = { index = "internal" }
```

- `[tool.uv.sources]` covers only the project's direct dependencies. With `acme-app` (internal,
  pinned as above) requiring `acme-utils`, and `acme-utils` not in the project's `dependencies`,
  `uv lock` took `acme-utils` 99.0.0 from the public index without a warning, also with its own
  `sources` entry; an `explicit` index is not consulted for a package that reaches the resolver
  only through another package. The same project without `explicit`, internal index listed
  first, got 1.0.0 (uv 0.13.12 and 0.14.0). List every internal package, transitive ones included, in
  `dependencies` with a `sources` entry (that gave 1.0.0), and check `uv.lock` for internal names
  whose `source` is the public registry.

- Development tools in `[dependency-groups]` (PEP 735) are not extras. When `dev` is a group,
  `pip install -e ".[dev]"` prints `WARNING: ... does not provide the extra 'dev'`, exits 0 and
  installs the project and its runtime dependencies but none of the group (pip 25.0.1, 25.2,
  26.2). Install a group with `pip install --group dev` (pip 25.1 or
  later; pip 25.0 rejects the option, and does not run on Python 3.15 at all) or with `uv sync`.
- `requires-python = ">=3.14"` in `pyproject.toml` is enforced only when the project itself is
  installed (`pip install .`); `pip install -r requirements.txt` never reads it, and pip ignores
  `.python-version`. uv uses `.python-version` to pick the interpreter (uv 0.13 and 0.14): a pin
  outside `requires-python` fails `uv sync` and `uv run` (exit 2, no `.venv`) but is only a warning
  for `uv venv`, which creates the mismatched venv. A pinned interpreter that is not installed is
  downloaded first; with `UV_PYTHON_DOWNLOADS=never` the command fails with "No interpreter found"
  instead. Set both, and pin the interpreter in the image.
- FastAPI's `standard` extra installs `httpx` (`<1.0`) and, from 0.144, `httpx2` as well (0.143
  had `httpx` only), so `TestClient` uses `httpx2`
  ([testing](testing.md#httpx-and-httpx2)). It also installs `python-multipart`,
  `email-validator`, `uvicorn[standard]`, `pydantic-settings`, `pydantic-extra-types`, the
  OpenTelemetry SDK and OTLP exporter, `jinja2`, and the `fastapi` CLI
  (`standard-no-fastapi-cloud-cli` leaves the cloud CLI out). Without `python-multipart`,
  declaring `Form()`, `File()` or `UploadFile` raises
  `RuntimeError: Form data requires "python-multipart"` at route decoration, at import time.
  `uvicorn` without `[standard]` starts without complaint, but a WebSocket upgrade is served as
  plain HTTP with only a warning (`No supported WebSocket library detected`).
- `pip check` reports broken requirement graphs; run it in CI after install.

## Linting with ruff

```toml
[tool.ruff]
line-length = 100
target-version = "py315"

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP", "SIM", "ANN", "ASYNC", "FAST", "RUF006", "T20"]
```

- `ANN` enforces the rule that no annotation is left out: every parameter (`ANN001`), `*args` and
  `**kwargs` (`ANN002`, `ANN003`), and every return type including `-> None` on `__init__`
  (`ANN201`-`ANN206`), in tests and fixtures too. It also flags `Any` (`ANN401`); keep that on and
  silence it per line where `Any` is really meant. `ANN` and mypy overlap but neither replaces the
  other (ruff 0.17, mypy 2.4 and 2.5): mypy `strict` accepts `def __init__(self, x: int):` without
  `-> None`, and ruff accepts bare `list` and `dict`, which mypy rejects as missing type
  arguments. Run both.

- Put `select` under `[tool.ruff.lint]`. Top-level `select` still works but ruff prints a
  deprecation warning on every run, and the two locations do not merge.
- `ASYNC` catches blocking calls inside `async def` (`time.sleep`, `open`, `subprocess`,
  `requests`) but only in `async def`: a `def` route with the same call is not a finding, and
  neither is a blocking call hidden in a helper function.
- `FAST002` flags `Depends()`/`Query()`-style defaults declared without `Annotated`; `FAST003` flags a path parameter
  missing from the handler signature (the route works and the value is silently ignored).
  `FAST001` (redundant `response_model`) does **not** fire under `target-version = "py314"` or
  `"py315"`, or with `from __future__ import annotations`, in ruff 0.17; do not rely on it.
- `RUF006` flags `asyncio.create_task(...)` whose result is discarded
  ([asyncio-concurrency](asyncio-concurrency.md#tasks-and-ownership)).
- ruff does not know about per-request `httpx.AsyncClient()`, sessions shared across tasks,
  commits after `yield` in default request-scoped dependencies, or missing `Query()` on list
  parameters. Those need review or tests.

## Type checking with mypy

```toml
[tool.mypy]
python_version = "3.14"
strict = true
plugins = ["pydantic.mypy"]

[tool.pydantic-mypy]
init_typed = true
init_forbid_extra = true
warn_required_dynamic_aliases = true
```

- Without the plugin, mypy already checks model constructors through pydantic's
  `dataclass_transform` (`Item(name=1)` and a misspelled keyword are both errors). **Enabling
  `pydantic.mypy` without `init_typed` and `init_forbid_extra` is weaker than no plugin**: the
  generated `__init__` takes `Any`, so `Item(name=1)` passes and a misspelled keyword is reported
  only as a missing argument. Set both options whenever the plugin is on.
- `strict = true` requires return annotations on every `def`, including route handlers. A handler
  with neither a return annotation nor `response_model=` has no response model at all: nothing
  is filtered or validated and the OpenAPI schema for the response is empty (`{}`). Annotate
  return types with the response model; mypy then also checks what the handler returns.
- mypy does not check `Depends()` at all: `Depends(...)` returns `Any` and `Annotated` metadata
  is ignored, so a dependency returning `str | None` injected into a `str` parameter passes
  `--strict`. Only direct calls of the dependency function are type-checked.
- Import errors inside functions (`from missing import x` in a function body) compile, pass
  `py_compile`, and survive importing the module; they fail only when the function is first
  called. mypy reports them.

## Serving

- `uvicorn --workers N` **spawns** fresh interpreters: each worker imports the application
  itself, so import-time state is duplicated, not shared. gunicorn with `--preload` forks after
  import and does share import-time engines and clients with the children. Either way, create
  them in `lifespan`. `--reload` disables `--workers` (a warning is logged and one worker runs).
- With several workers there is no shared memory: rate limits, caches, job tables and metrics
  registries are per process ([config-observability](config-observability.md#metrics)).
- `--proxy-headers` is on by default but trusts `X-Forwarded-*` only from
  `--forwarded-allow-ips` (default `127.0.0.1,::1`). In a container behind a load balancer the
  proxy's address is not loopback, so `request.client.host` is the proxy and
  `request.url.scheme` is `http` ([security](security.md#other-headers-and-hosts)).
- Behind a proxy that strips a path prefix, give the prefix to the server: `uvicorn --root-path
  /api` sets `scope["root_path"]`, so `url_for` and the OpenAPI `servers` carry `/api`.
  `FastAPI(root_path=...)` is deprecated (FastAPI 0.146, 0.165 and 0.168) and emits a
  `FastAPIDeprecationWarning`, a `UserWarning`: `-W error::DeprecationWarning` lets it pass, while a
  pytest run with `filterwarnings = error` fails where the app is built (opentelemetry-api 1.45.3).
  With opentelemetry-api 1.46, importing FastAPI 0.165.1 itself emits a `DeprecationWarning` for
  `opentelemetry._logs`, so both runs fail at the import unless that message is ignored; FastAPI
  0.166 and later import without it.
- `--timeout-graceful-shutdown` bounds in-flight requests and background tasks at shutdown, not
  the `lifespan` shutdown code, which uvicorn awaits without any limit afterwards; without the
  flag uvicorn waits for requests and tasks without limit too, and Kubernetes then sends SIGKILL after
  `terminationGracePeriodSeconds` ([asyncio-concurrency](asyncio-concurrency.md#tasks-and-ownership)).
- `--timeout-lame-duck N` (uvicorn 0.57+, off by default) keeps accepting and answering for N seconds
  after SIGTERM or SIGINT, each response with `Connection: close`, and starts the shutdown above
  only then. The times add up: lame duck, graceful timeout and `lifespan` code together must fit
  into `terminationGracePeriodSeconds` (a lame duck of 2 s and 4 s of `lifespan` code took 6.2 s).
  A second Ctrl+C ends it and skips the `lifespan` shutdown code; a second SIGTERM changes nothing
  (uvicorn 0.58). Open streams: [streaming-background](streaming-background.md#server-sent-events).
- `--limit-concurrency N` returns `503` beyond the limit instead of queueing (it counts open
  connections, so the effective bound is `N - 1`); without it, load queues on the event loop and
  the threadpool with no back-pressure. The `N - 1` holds for connections that arrive spread out:
  with a limit of 3, five slow requests 0.1 s apart got `200, 200, 503, 503, 503`, but of the
  same five at once 0 to 2 were served, varying from run to run (h11 and httptools, uvicorn 0.55
  and 0.58). A burst larger than the limit can be rejected entirely.
- Containers: run as a non-root user; set `PYTHONUNBUFFERED=1`, or buffered stdout output
  (`print`, `sys.stdout.write`) is lost on SIGKILL and `os._exit` when stdout is a pipe
  (`logging.StreamHandler` flushes after every record and is not affected; stderr is line
  buffered, so only a partial last line is lost); and make the stop signal reach Python. A
  shell-form `CMD` runs under `/bin/sh -c`, and whether the shell replaces itself with the last
  command depends on the shell. Debian's dash (the `/bin/sh` of the `python:*-slim` images,
  bookworm and trixie) never does, so even a plain `CMD uvicorn app:app ...` leaves `sh` as
  PID 1; bash 5.2 (`SHELL ["/bin/bash", "-c"]`) and busybox ash (alpine images) exec the last
  command, also after `&&`, `;` or `export`; a pipeline keeps the shell in all three. macOS's
  `/bin/dash` does exec it, so check inside the image, not on the host. A shell at PID 1 ignores
  SIGTERM and does not forward it: `docker stop` waited its 10 s and killed the container
  (exit 137), and the lifespan shutdown never ran (uvicorn 0.55 in `python:3.15-slim` and
  `python:3.14-slim` on trixie, bash 5.2.37, `python:3.15-alpine`). Use the `exec` form, or
  `exec uvicorn ...` as the last command (stopped in 0.3-0.4 s, exit 0).
- Do not take SIGTERM or SIGINT away from uvicorn (for example to flush telemetry, as popular guides
  suggest). A handler installed in `lifespan` replaces uvicorn's own. Measured with one request in
  flight in a single process (uvicorn 0.55 and 0.58, FastAPI 0.165 and 0.168; the uvicorn CLI on
  asyncio and uvloop with SIGTERM and SIGINT, `uvicorn.run()` on asyncio with SIGTERM; every
  combination behaved the same):

| Own handler | It calls `sys.exit(0)` | In-flight request | `lifespan` shutdown code | Process |
|---|---|---|---|---|
| none | - | `200` | runs | ends by the re-raised SIGTERM (`-15`), or exits `0` after SIGINT |
| `signal.signal` at import time, single process | yes or no | `200` | runs, then the handler runs | exits `0` |
| `signal.signal` in `lifespan` | yes | `500` | skipped | exits `0` |
| `loop.add_signal_handler` in `lifespan` | yes | `500` | skipped | exits `0` |
| either of the two in `lifespan` | no | `200` | skipped | keeps serving until SIGKILL |

  With `--workers 2` the worker imports the app after uvicorn installed its handlers, so the
  import-time handler behaved like the `lifespan` rows: `500` and no shutdown code with
  `sys.exit(0)`, and without it the workers kept serving until SIGKILL (`--reload` loads the app
  in a child process the same way and behaved the same on uvicorn 0.55).
  Flush in the `lifespan` shutdown code instead
  ([config-observability](config-observability.md#tracing)).
- When the image is built with `uv sync --no-dev` and started with `uv run ...`, uv syncs again
  before running and installs the `dev` group (uv 0.13 and 0.14, measured outside a container). That
  needs the network at startup and changes the environment that was built. Start with
  `uv run --no-sync`, set `UV_NO_SYNC=1`, or exec the program from `.venv/bin`.
- `fastapi run` (fastapi-cli 0.0.32, 0.0.34 and 0.0.35) has no `--timeout-graceful-shutdown`,
  `--limit-concurrency` or `--log-config` option and passes none of them to uvicorn (0.0.35 adds only
  `--timeout-keep-alive`, also as `FASTAPI_TIMEOUT_KEEP_ALIVE`); when stdout is a TTY it installs
  its own log config (from source, not run). `UVICORN_TIMEOUT_GRACEFUL_SHUTDOWN=1` does not help:
  only uvicorn's own CLI reads `UVICORN_*` variables. With one open stream, `fastapi run` was
  still running 8 s after SIGTERM in 3 of 3 runs, while the uvicorn CLI exited after 1.2 s. When
  the app streams, runs background tasks or needs a log config, start `uvicorn` directly.

## Gotchas

- Agent installs `sqlalchemy` without `[asyncio]` - `ImportError`; `pyjwt` without `[crypto]` - every RS256 token is rejected as invalid.
- Agent adds `Form()`/`File()` parameters without `python-multipart` - startup error.
- Agent puts `select` at the top level of `[tool.ruff]` - deprecation warning on every run; entries do not merge with `lint.select`.
- Agent trusts `ASYNC` rules to find blocking calls - only direct calls inside `async def` are found.
- Agent relies on `FAST001` - it is silent on Python 3.14 targets.
- Agent trusts mypy to type-check `Depends()` results - it does not.
- Agent enables the pydantic mypy plugin without `init_typed` and `init_forbid_extra` - checking gets weaker than without the plugin.
- Agent leaves a route handler without a return annotation and without `response_model` - no filtering, no validation, empty response schema.
- Agent creates engines or clients at import time - duplicated per spawned uvicorn worker, shared across gunicorn `--preload` forks.
- Agent uses in-process caches or rate limits with `--workers` - per-process state.
- Agent deploys behind a load balancer with default `--forwarded-allow-ips` - client address and scheme are wrong.
- Agent writes a shell-form `CMD uvicorn ...` on a `python:*-slim` image - dash keeps `sh` as PID 1, SIGTERM is dropped and the container is killed after the grace period; use the exec form.
- Agent omits `PYTHONUNBUFFERED=1` and logs with `print` - the last lines before a kill are missing.
- Agent runs uvicorn without `[standard]` and adds WebSocket routes - upgrades are answered as plain HTTP with a warning.
- Agent puts `select` at both levels of the ruff config - `lint.select` wins and the top-level entries are dropped.
- Agent installs from ranges in the image build - a different dependency set per build.
- Agent installs with `uv sync --frozen` in CI or the image build - a dependency added to `pyproject.toml` but not locked is silently missing; use `--locked`.
- Agent starts the container with `uv run` after `uv sync --no-dev` - uv installs the dev group at startup; use `uv run --no-sync` or `.venv/bin`.
- Agent exports production requirements with a plain `uv export` - the dev group is included; add `--no-dev`.
- Agent adds a package with `uv pip install` in a uv project - the next `uv sync` uninstalls it; use `uv add`.
- Agent installs dev tools with `pip install -e ".[dev]"` when `dev` is a dependency group - a warning, exit 0, the dev tools are not installed; use `--group dev`.
- Agent serves with `fastapi run` when the app streams or runs background tasks - there is no way to pass `--timeout-graceful-shutdown`, `--limit-concurrency` or a log config, and `UVICORN_*` variables are ignored.
- Agent installs a SIGTERM handler in `lifespan` (`signal.signal` or `loop.add_signal_handler`) to flush before exit - it replaces uvicorn's: in-flight requests get `500` and the shutdown code is skipped, or, if the handler does not exit, the process ignores SIGTERM until SIGKILL.
- Agent adds `--timeout-lame-duck` and leaves `terminationGracePeriodSeconds` unchanged - it is added to the graceful timeout and the `lifespan` code; SIGKILL can land before the shutdown code finishes.
- Agent adds a public index as `--extra-index-url` next to an internal one with pip - the highest version on either index wins; a public package with the internal name is installed.
- Agent passes the internal index as `--index-url` and the public one as `--extra-index-url` to uv - uv checks the extra index first; pin internal packages with an `explicit` index and `[tool.uv.sources]`.
- Agent pins only the direct internal dependency with `[tool.uv.sources]` - an internal package it requires resolves from the public index without a warning; declare transitive internal packages as direct dependencies too.
- Agent runs `uv format` in a project that pins Ruff - uv downloads its own Ruff (0.15.x with uv 0.13.12 and 0.14.0); format with `uv run ruff format`.
- Agent passes `root_path=` to `FastAPI()` - deprecated (FastAPI 0.146, 0.165 and 0.168); the `UserWarning` fails `filterwarnings = error` test runs; use the server's `--root-path`.

## Official sources

- [Python Packaging User Guide: pyproject.toml](https://packaging.python.org/en/latest/guides/writing-pyproject-toml/)
- [ruff: Settings](https://docs.astral.sh/ruff/settings/)
- [ruff: FastAPI rules](https://docs.astral.sh/ruff/rules/#fastapi-fast)
- [Pydantic: mypy plugin](https://docs.pydantic.dev/latest/integrations/mypy/)
- [uvicorn: Settings](https://uvicorn.dev/settings/)
- [uvicorn: Deployment](https://uvicorn.dev/deployment/)
