# skills

Claude Code skills, written and maintained by one person for the stacks they work on. Each skill states general practice for a pinned version of a stack and leads with
the mistakes that compile, start and pass unit tests anyway. Every claim was run on the pinned
versions before it was written down; the version table at the top of each `SKILL.md` says what
was verified and when.

## Skills

| Skill | Scope |
| --- | --- |
| [go-style](go-style/SKILL.md) | How to write Go, framework-independent: errors and nil, slices, maps, strings, JSON and time, goroutines, context and sync, tests, naming and API shape, and which of go vet, staticcheck, golangci-lint, gopls and go fix reports each pitfall. |
| [go-service](go-service/SKILL.md) | Go services and long-running daemons on the standard library: net/http routing, handlers, server timeouts and shutdown, HTTP clients, database/sql with SQLite and pgx, auth, config, slog and telemetry, a log-following daemon, Kafka (franz-go) and Redis (go-redis), tests. |
| [kotlin-spring-boot](kotlin-spring-boot/SKILL.md) | Kotlin + Spring Boot 4 backends: beans and configuration, JPA and Hibernate 7, transactions, web and ProblemDetail, WebFlux and Spring Cloud Gateway filters, security, HTTP clients, scheduling and executors, coroutines, Kafka and outbox, Modulith, observability, tests, Gradle. |
| [kotlin-style](kotlin-style/SKILL.md) | How to write Kotlin on the JVM, framework-independent: null safety, idioms, classes, collections, exceptions, ktlint and detekt findings. |
| [python-fastapi](python-fastapi/SKILL.md) | Python + FastAPI backends: dependencies and lifespan, Pydantic v2, SQLAlchemy 2 async and Alembic migrations, asyncio, errors, streaming and generator endpoints, security, observability, Kafka and Redis, tests, packaging with pip or uv. |
| [python-style](python-style/SKILL.md) | How to write Python, framework-independent: complete type annotations, idioms, conventions, ruff and mypy configuration, and what ty or pyright do not report. |
| [review-remediation](review-remediation/SKILL.md) | Stack-independent: how to act on an existing review without breaking things, including fix interactions and parallel workers. |

Each skill is one directory: `SKILL.md` (the version table, the always-on rules, a routing table,
and a `Gotchas` list) plus `reference/*.md` with the details, which Claude loads through the
routing table only.

## Install

Symlink a skill into `~/.claude/skills/` (user scope) or copy it into a project's
`.claude/skills/`. A symlink picks up edits immediately.

```sh
git clone https://github.com/TrulyNotMalware/skills ~/workspace/skills
ln -s ~/workspace/skills/kotlin-spring-boot ~/.claude/skills/kotlin-spring-boot
```

## Checking a skill

```sh
python3 scripts/check-skill.py                 # every skill, plus a privacy scan of the top-level Markdown files
python3 scripts/check-skill.py python-fastapi  # one skill
```

The script checks relative links and anchors, the frontmatter, the description length limit of
the Agent Skills specification, table column counts, the routing table, stray `.omc/` state, and
that nothing machine-specific (home directory paths, e-mail addresses, the author's wiki, skills
that live only on the author's machine, dated incident notes) or project-specific (names listed
in the git-ignored `scripts/private-terms.txt`) appears in the text.

## Reading list

The skills were written after reading these repositories. They are cloned under `references/`
for reading and are not part of this repository:

- https://github.com/piomin/claude-ai-spring-boot (Apache-2.0)
- https://github.com/rrezartprebreza/spring-boot-skills (MIT)
- https://github.com/yalishevant/kotlin-backend-agent-skills (MIT)
- https://github.com/rishapgandhi/python-skills (MIT)
- https://github.com/manikosto/claude-code-python-stack (no license file)
- https://github.com/awesome-skills/code-review-skill (MIT)
- https://github.com/fastapi/fastapi, the agent skill bundled in `fastapi/.agents/skills/fastapi` (MIT)
- https://github.com/zhanymkanov/fastapi-best-practices (no license file; used as a topic checklist only)
- https://github.com/Kludex/fastapi-tips (no license file; used as a topic checklist only)
- https://github.com/wshobson/agents, `plugins/python-development` (MIT)
- https://github.com/astral-sh/claude-code-plugins (Apache-2.0 or MIT)
- https://github.com/trailofbits/skills, `plugins/modern-python` (CC BY-SA 4.0; used as a topic checklist only)
- https://github.com/google/styleguide, `pyguide.md` (CC BY 3.0)
- https://github.com/wdm0006/python-skills, `skills/python` (MIT)
- https://github.com/samber/cc-skills-golang (MIT)
- https://github.com/JetBrains/go-modern-guidelines (Apache-2.0)
- https://github.com/cxuu/golang-skills (Apache-2.0)
- https://github.com/spf13/go-skills (MIT)
- https://github.com/google/styleguide, `go/` (CC BY 3.0)
- https://github.com/uber-go/guide (Apache-2.0)
- https://github.com/teivah/100-go-mistakes (CC BY-NC-ND 4.0; used as a topic checklist only, no text
  or examples taken)
- https://github.com/pydantic/skills (MIT)
- https://github.com/ollygarden/opentelemetry-agent-skills, `skills/otel-python` and `skills/otel-go`
  (Apache-2.0)
- https://github.com/dash0hq/agent-skills (Apache-2.0)
- https://github.com/Jeffallan/claude-skills, `fastapi-expert` and `python-pro` (MIT)
- https://github.com/simonw/research, `starlette-1-skill` (no license file; used as a topic checklist
  only)
- https://github.com/a-pavithraa/springboot-skills-marketplace (MIT)
- https://github.com/Kotlin/kotlin-agent-skills (Apache-2.0)
- https://github.com/santimattius/structured-coroutines (Apache-2.0)
- https://github.com/github/awesome-copilot, the Kotlin and Spring Boot skills (MIT)
- https://github.com/sivaprasadreddy/sivalabs-agent-skills (MIT)
- https://github.com/JetBrains/skills (no root license file; used as a topic checklist only)
- https://github.com/obra/superpowers, the code-review and verification skills (MIT)
- https://github.com/sammcj/agentic-coding (Apache-2.0)

## AGENTS.md

`AGENTS.md` is the author's working procedure for writing and verifying these skills. It is in
Korean and assumes the author's machine; `CLAUDE.md` imports it so that Claude Code follows it in
this checkout. If you clone the repository to use the skills, you can ignore or delete both.

## License

MIT, see [LICENSE](LICENSE).
