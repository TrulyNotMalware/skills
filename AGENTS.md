# skills — 개인 스킬 저작 저장소

준호가 직접 만들고 유지보수하는 Claude Code 스킬의 원본 저장소. 여기서 작성하고 `~/.claude/skills/<skill>` 로 심볼릭 링크해 배포한다(수정이 즉시 반영된다).

**이 저장소는 공개돼 있다(2026-10-07).** 이 파일은 저작자가 스킬을 쓰고 검증하는 절차이며 저작자의 노트북(`~/workspace/llm_wiki`, `~/infra`)을 전제로 한다. 스킬만 쓰는 사람에게는 `README.md`(영어)로 충분하다. 공개 전 점검은 `python3 scripts/check-skill.py`(인자 없이) — 스킬 본문·최상위 md·mods 소스에 홈 경로, 이메일, 위키 경로(스킬 본문은 「author's wiki」 문구, 저장소 밖 스킬 이름, 날짜 붙은 사건 메모도), `scripts/private-terms.txt`(git 미추적)의 프로젝트·회사 이름이 있으면 실패한다. `references/`, `.omc/`, `claude/`, mod 의 생성물은 `.gitignore` 로 제외된다.

**저작자 노트북이 아닌 기기에서 작업할 때 (2026-10-08)**: 위키와 `~/infra` 는 노트북에만 있다. 그 기기의 전역 지시(CLAUDE.md)와 `local-infra` 스킬이 위키·인프라를 쓰는 법을 정해 두었으면 그쪽이 이 파일보다 우선한다. 「참조 파일 하나를 만드는 절차」 8단계의 위키 기록은 그 기기의 위키 수정 요청 경로로 넘기고(넘길 내용은 8단계와 같다: 참고 자료, 검증 결과, 뒤집힌 주장, 교훈), 「검증 환경」의 "`~/infra` 를 묻지 않고 기동" 대신 사용자에게 노트북에서 켜 달라고 요청한다. 그 기기에 `scripts/private-terms.txt` 가 없으면 `check-skill.py` 가 이름 검사를 경고 없이 건너뛰므로 push 전에 사용자에게 알린다. **그 기기(클라우드 세션 포함)에서 온 PR 은 노트북에서 주장을 재현한 뒤 머지한다(2026-10-15).** PR #6 은 private-terms 검사와 바이트코드 대조만 하고 머지했는데, 직후 노트북 재현 레인 5개에서 문서 수정 후보 16건이 나왔다(컴파일 안 되는 표기 1, 틀린 원인 1, 나머지는 조건 누락). 측정 환경이 다르면(Linux 컨테이너의 locale 등) 결과가 갈리므로, 갈린 칸에는 플랫폼을 적는다. 재현이 끝나기 전에는 스킬 본문에 그 기기의 수치를 "measured" 로 단정하지 않는다.

## 구조

```
skills/
├── AGENTS.md / CLAUDE.md     # 이 문서 (CLAUDE.md 는 이 파일을 import 만 한다)
├── README.md / LICENSE       # 공개용 설명(영어)·MIT
├── .omc-workspace            # OMC 상태를 루트 .omc/ 한 곳에 모으는 마커 — 지우지 않는다
├── references/               # 웹에서 가져온 참고 저장소(clone). 읽기 전용, 수정·삭제 금지. git 미추적(README 에 목록)
├── claude/                   # 기타 참고 문서(복사본). git 미추적
├── scripts/check-skill.py    # 스킬 구조 검사 (링크·앵커·frontmatter·description 길이·표 열 수·안내표·stray .omc·비공개 문자열)
├── scripts/check-cves.py     # 버전 기준(scripts/cve-targets.toml)을 OSV·저장소 권고·spring.io 공지와 대조 — 「버전 올릴 때」 2단계
├── scripts/private-terms.txt # check-skill.py 가 잡을 프로젝트·회사 이름. git 미추적
├── mods/<mod-name>/          # Claude Code mod(함수 훅 플러그인). SKILL.md 없음, check-skill.py 대상 아님. 개인 인프라 전제라 git 미추적 — 아래 「mods」
└── <skill-name>/             # 스킬 하나 = 디렉터리 하나
    ├── SKILL.md              # 핵심(~150줄 이하): 대상 버전 표, 공통 규칙, 참조 안내표, Gotchas
    └── reference/*.md        # 주제별 상세. SKILL.md 의 안내표로만 로드된다
```

- 현재 스킬: `go-style` (Go 1.27 / go.mod `go` 1.26 / staticcheck 2026.2 / golangci-lint 2.16 / gopls 0.25 — 오류·nil·자료형·동시성·테스트·이름, 함정마다 잡는 도구, 프레임워크 무관), `go-service` (Go 1.27 / go.mod `go` 1.26.0 / modernc SQLite 1.64 / pgx 5.13 / golang-jwt 5.4 / franz-go 1.22 / go-redis 9.24 / otel 1.48 — net/http 서버·클라이언트·수명주기, database/sql, 인증, 설정·관측, 로그 수집 데몬, 테스트. stdlib 우선), `kotlin-spring-boot` (Boot 4.2 / Kotlin 2.5 / Gradle KTS / Kotest+MockK, WebFlux·Spring Cloud Gateway 2026.0 참조 포함), `kotlin-style` (Kotlin 2.5 / ktlint 2.0 / detekt 1.23·2.0 alpha — null 안전·관용구·클래스·예외, 프레임워크 무관), `python-fastapi` (Python 3.15 / FastAPI 0.168 / Pydantic 2.14 / SQLAlchemy 2.1 async / pytest-asyncio 1.5 / uv 0.14, 쓰는 프로젝트에 한해 Alembic 1.20·tenacity 9.2·SQLModel 0.0.51), `python-style` (Python 3.15 / ruff 0.17 / mypy 2.5 / pytest 9.2, ty 1.5·pyright 1.1.414 대비 — 타입 어노테이션·관용구·컨벤션·테스트 함정, 프레임워크 무관), `review-remediation` (스택 무관 절차 — 리뷰 지적 반영 순서·증거 규칙·병렬 워커. 버전 표 없음, 규칙마다 위키의 사건 기록이 근거). 이 줄은 요약이고 기준은 각 `SKILL.md` 의 버전 표다.
- 이력 로그는 이 저장소에 두지 않는다. 위키 `~/workspace/llm_wiki/wiki/tech/skills-authoring.md` 에만 남긴다(위키 규칙은 그 저장소의 CLAUDE.md).

## 작성 규칙

- **스킬 본문은 전부 영어.** 참고 자료가 중국어여도 번역·인용하지 않고 내용을 재구성한다. 사용자와의 대화는 한국어.
- 대상 버전은 사용자가 실제로 쓰는 스택을 따른다. 버전 의존 문장에는 버전을 명시하고, `SKILL.md` 상단 표에 한곳으로 모은다.
- 모델이 이미 아는 일반론보다 **그 스택에서 조용히 틀리는 것**(컴파일·기동되고 단위 테스트도 통과하는 결함)을 우선한다. 각 파일 끝에 `## Gotchas` (`- Agent ... - ...` 형식)를 둔다.
- **코드 스니펫은 한 줄이라도 컴파일해 본 뒤에 넣는다.** 리뷰 지적을 반영하며 즉석으로 쓴 스니펫이 컴파일되지 않은 일이 세 번 있었다(nullable 제약·Boot 4 패키지 이동·`T : Any` 제약). Boot 4 는 클래스 위치가 많이 바뀌었으므로 import 경로도 jar 에서 확인한다.
- **스킬 사이 상대 링크를 쓰지 않는다(2026-10-14).** 스킬은 하나씩 링크해 설치되므로 `../../다른-스킬/...` 은 단독 설치에서 깨진다. 다른 스킬은 산문으로 이름만 적는다(check-skill.py 는 저장소 안에서 링크를 풀어 통과시킨다).
- 규칙마다 **적용 전제**를 붙인다(예: "커스텀 CDC 릴레이일 때", "Kotlin 2.4 미만에서"). 한 설계에서 온 규칙이 다른 설계에 틀린 규칙이 되는 일이 있었다.
- **스킬 본문에 저자만 쓸 수 있는 것을 적지 않는다(2026-10-15).** 「author's wiki」 안내, 이 저장소 밖의 스킬 이름(`dependency-bump`, `local-infra`), 날짜 붙은 사건 메모("(2026-10-06, one project's presets: …)")가 스킬 7개에 22곳 있었다. 사건은 기전과 측정값만 남기고 날짜·프로젝트는 뺀다. 버전 표 아래 "Verified <날짜>" 줄은 검증 시점이므로 남긴다. check-skill.py 가 셋 다 잡는다. 사건 날짜·출처는 위키 `skills-authoring.md` 에만 둔다.
- **기준은 보편 관례다(2026-09-30).** 스킬은 어느 프로젝트에나 적용되는 일반 관례로 쓴다. 사용자 프로젝트는 대상 스택·버전을 정하는 데만 쓰고, 그 프로젝트 고유의 방식을 스킬 규칙과 엮지 않는다.
- 사용자의 실제 프로젝트는 관례 확인용으로 **읽기만** 한다. 민감 정보 규칙은 전역 CLAUDE.md 를 따른다(위키 domain/personal 내용을 스킬에 옮기지 않는다). 프로젝트·회사 이름은 `scripts/private-terms.txt` 에 적어 둔다 — 2026-10-07 공개 전 점검에서 프로젝트명이 SKILL.md 한 곳에 새어 있었고, 규칙만으로는 막지 못했다.

## 참조 파일 하나를 만드는 절차 (필수)

사용자가 요청한 흐름이다(2026-09-28·29). 단계를 건너뛰지 않는다.

1. **자료 수집** — `references/` 의 관련 스킬, 위키의 관련 경험 페이지, 사용자 프로젝트의 실제 관례.
2. **초안** — `reference/<topic>.md` 작성, `SKILL.md` 안내표·description 갱신.
3. **실행 검증** — 별도 에이전트가 scratch 프로젝트(Gradle 또는 venv)에서 주장을 실제로 돌린다(아래 "검증 환경").
4. **반영** — 틀린 것·빠진 조건을 고친다.
5. **Codex 리뷰** — `omc ask codex "<프롬프트>"` (raw `codex` CLI 를 직접 조립하지 않는다). 결과는 `.omc/artifacts/ask/` 에 저장된다.
6. **지적 재확인 후 반영** — 지적을 그대로 믿지 않는다. jar 바이트코드·메타데이터·실행으로 판정한다. 리뷰어끼리 결론이 반대면 둘 다 믿지 말고 소스/실행으로 판정한다.
7. **반영분 재검증** — 6단계에서 새로 쓴 문장·코드를 다시 실행 검증한다. 이 단계에서 실제 결함이 여러 번 나왔다(반영 중 쓴 스니펫이 컴파일 안 됨 등).
8. **위키 기록** — `skills-authoring.md` 이력(참고 자료, 검증 결과, 뒤집힌 주장, 교훈) + `log.md`, `bin/wikilint`, 커밋·push. **먼저 위키의 `git status` 를 본다** — `log.md`·`index.md` 가 수정 중이면 다른 세션이 위키를 쓰는 중이니 `skills-authoring.md` 에 자기 절만 추가하고, log·index·커밋은 건드리지 말고 그 세션에 통보한다(넣을 log 한 줄 포함). 위키 CLAUDE.md 「원격 접근」 의 같은 규칙(2026-10-06).

마무리 점검: `python3 scripts/check-skill.py <skill>` — 링크·앵커, frontmatter, description 1,024자 상한(Agent Skills 명세), 표 행의 열 수, 안내표 누락, 스킬 안의 `.omc/`, 비공개 문자열(홈 경로·이메일·위키·`private-terms.txt`)을 검사한다. 0 problem 이어야 끝. 100줄 넘는 reference 에 `Contents:` 목차가 없으면 경고만 낸다. 스크립트로 문서를 고칠 때는 표 행을 통째로 앵커로 잡는다 — 행 일부만 잡아 링크 열이 다음 행으로 밀린 일이 있었다(2026-10-01, 링크 검사는 통과).

## 검증 환경

- scratch 경로는 세션 scratchpad 아래(`.../scratchpad/<name>verify`). `~/workspace` 의 다른 프로젝트를 수정하지 않는다.
- Gradle wrapper 는 기존 scratch 프로젝트나 사용자 프로젝트에서 **복사**해 쓴다(원본 수정 금지). JDK 는 `~/.sdkman/candidates/java/`(21·25)에 있다.
- **노트북의 JDK 와 Go 는 PATH 에 없다 (2026-12-23).** `which go`·`/usr/libexec/java_home` 이 못 찾아도 설치돼 있다: Go 는 `~/sdk/go1.26.1` 과 `~/go/pkg/mod/golang.org/toolchain@*`(1.23~1.27), JDK 는 `~/.sdkman`. 「설치돼 있지 않다」 고 적기 전에 이 경로를 본다.
- **클래스패스 변형은 모듈을 분리**한다(예: Reactor 브리지 유무, 보안 스타터 유무). 한 클래스패스에 섞으면 다른 테스트의 결과가 바뀐다.
- **JVM 전역 상태**(Reactor `Hooks`, Logback `LoggerContext`, `ContextRegistry`)를 건드리는 테스트는 JVM 을 분리해 돌린다(`forkEvery = 1` 또는 개별 실행). 같은 JVM 의 앞 테스트가 뒤 테스트를 오염시킨 사례가 있다.
- **설정 조합마다 동작이 갈리는 주제(셧다운, 타임아웃, 전송 구현, 스레드 모델)는 처음부터 행렬로 측정하고 표로 쓴다.** "기다린다/안 기다린다" 같은 한 줄 요약이 가장 자주 틀렸다(2026-10-01: 셧다운 두 문장, read-timeout, watchdog). "모든 전송/모든 경우"는 측정한 범위로만 쓰고, 소스로만 본 칸은 "from source"·"not run" 으로 표시한다.
- **Kotlin 컴파일러 경고는 kotlinc 직접 실행이나 Gradle 기본 출력 + `--rerun-tasks` 로 센다**(특히 "경고 없음" 판정). Gradle 9.7 + Kotlin 2.4 에서 `--warning-mode all` 은 Kotlin 경고를 처음 15개만 보이고(안내 없음), UP-TO-DATE 태스크는 경고를 다시 내지 않으며, 오류가 있는 모듈은 경고를 아예 내지 않는다(`-Xreport-all-warnings` 로 유지). 2026-10-02 kotlin-style 검증에서 발견.
- **부정 판정("없다", "안 된다")은 환경을 함께 확인**한다. Boot 4 는 자동 구성이 모듈로 쪼개져 있어 "메타데이터에 속성이 없음"이 "그 모듈을 안 넣었음"일 수 있다.
- 검증에 DB·Kafka·Redis 가 필요하면 `~/infra` 를 **묻지 않고 기동**해 쓴다(2026-09-30 결정, 절차는 `local-infra` 스킬). 공용 인스턴스에는 검증 전용 DB·토픽 접두어를 만들어 쓰고 끝나면 지운 뒤, 스택을 내릴지 묻는다. `redis-cluster` 는 기동 시 호스트 포트 고갈 이슈가 있다(`~/infra/docs/issue-redis-cluster-bus-port-loop.md`) — 해결 전에는 임시 단일 컨테이너를 쓴다. Testcontainers 류는 컴파일 확인까지만 해도 된다.
- **scratch 는 재부팅에 사라진다**(`/private/tmp`). 검증 결과는 곧바로 스킬 본문·위키에 반영해 두고, 에이전트 보고는 "문제만, 짧게, 중요한 것 먼저"로 요청한다(긴 보고는 잘리고, 세션이 끊기면 나머지를 받을 수 없다).
- **컨테이너 안의 동작(셸 exec·시그널·PID 1·경로)은 대상 이미지 안에서 잰다 (2026-10-15).** macOS `/bin/dash` 는 마지막 명령을 exec 하고 `python:*-slim` 의 Debian dash 는 단일 명령도 exec 하지 않는다 — 호스트 셸로 잰 "dash 는 exec 한다" 가 스킬에 들어가 shell-form `CMD` 문장이 틀려 있었다(python-fastapi 10차).
- **사용량 한도를 같이 쓰는 검증 레인과 헤드리스 세션은 나눠 띄우고, 오래 도는 측정은 `caffeinate -i -s` 로 감싼다 (2026-10-15).** 2026-10-14 에 레인 4개와 헤드리스 세션 3개를 한꺼번에 띄우자 전부 같은 시각에 한도로 끊겼고(헤드리스 결과는 판정 불가), 노트북 잠자기가 다음 날 레인 하나를 76분 멈췄다. `-s` 는 AC 전원에서만 유효하므로(`man caffeinate`), 배터리 상태에서 뚜껑을 닫으면 그대로 잠든다. 2026-10-20 밤에는 이 때문에 헤드리스 세션 하나가 16시간 멈췄다. 또 Python `Popen.wait(timeout=…)` 는 macOS 에서 수면 시간을 세지 않으므로, 제한 시간은 `time.time()` 비교로 건다. 측정을 띄울 때 전원과 뚜껑 상태를 사용자에게 알린다. 레인이 결과를 파일로 바로 남겨 둔 것만 회수됐다 — 레인 브리프에 「결과는 진행하면서 파일에」 를 넣는다. **단 Agent 도구로 띄운 서브에이전트는 하네스가 보고서 파일 쓰기를 거부할 수 있다 (2026-10-21).** 거부 메시지는 "Subagents should return findings as text, not write report files" 였고, 작업용 사본·스크립트 쓰기는 허용됐다. 그러니 서브에이전트 레인은 결과를 반환 메시지로 짧게 받고, 호출한 세션이 받는 즉시 파일(또는 위키)에 옮긴다. 진행하면서 파일에 남기기는 헤드리스 세션(`claude -p`) 레인에만 기대한다.
- **Opus 검증 레인은 한 번에 3개 이하로 띄우고, 레인은 하위 에이전트를 띄우지 않게 한다 (2026-12-03).** 전 스킬 버전 올림에서 레인 6개를 동시에 띄우자 약 40분 만에 5시간 한도를 다 써서 5개가 같은 시각에 끊겼다. 3개씩 재개한 뒤에도 긴 Kotlin 측정 레인 하나가 한 번 더 끊겼다. 끊긴 레인은 `SendMessage` 로 트랜스크립트째 이어지고, 원시 출력을 scratch 파일로 남겨 둔 덕에 측정을 다시 하지 않았다. 다만 재개된 레인이 전에 띄워 둔 하위 에이전트의 보고는 그 레인이 아니라 **메인 세션**으로 왔고, 레인은 "보고 대기" 로 멈췄다. 그때는 메인이 보고를 파일로 저장해 경로를 레인에 넘겨 깨웠다. 레인 브리프에 「하위 에이전트를 띄우지 말 것」 을 넣고, 잘린 보고는 「n번부터 다시」 로 받는다.
- **레인의 마지막 보고는 4–5천 자 근처에서 잘린다 (2026-12-04).** 조사·초안 레인 여섯 개의 보고가 전부 중간에서 끊겼다. 레인에는 원장(`ledger.md`: 문장 위치·주장·프로브·명령·관측값)과 프로브를 `.omc/artifacts/<작업>/<레인>/` 에 쓰게 하고 마지막 메시지는 2,500자 안으로 받는다. 파일 쓰기가 거부되면 `SendMessage` 로 「70줄 이하씩 나눠 다시」 를 요청해 받는 즉시 파일로 옮긴다. 조사 레인이 「문서로 확인」 이라고 적은 주장은 초안 레인이 실행하면 자주 뒤집히므로(이번에 10건), 초안 브리프에 「조사 보고의 주장도 가설」 이라고 적는다.
- **「업스트림에 이슈 없음」 은 닫힌 이슈까지 검색어를 바꿔 두 번 이상 찾은 뒤에만 적는다 (2026-12-23).** 레인이 없다고 적은 것이 「의도한 동작」 으로 닫힌 이슈로 이미 있었다. 저장소 권고는 `gh api --paginate` 로 받는다 — 첫 쪽만 보면 Netty 는 165건 중 30건뿐이다.
- **문서를 스크립트로 줄바꿈하면 코드 블록이 HEAD 와 같은지 기계적으로 비교한다 (2026-12-23).** 자동 줄바꿈이 스니펫 두 곳을 깨뜨렸고 `check-skill.py` 는 통과했다.
- **같은 현상을 두 레인이 재면 무엇을 셌는지 문장에 적는다 (2026-12-03).** go1.27 의 본문 drain 뒤 재사용을 go-style 레인은 클라이언트 `GotConnInfo.Reused` 로 셌고(29/30), go-service 레인은 서버가 받은 연결 수로 셌다(0–8 %). 둘 다 맞았다. Transport 가 drain 된 연결을 넘기면서 새 다이얼도 시작했기 때문이다. 오류 핸들러 호출도 오버라이드한 메서드 하나(`handleOne`)로 세지 말고 결과(복구 로그·커밋 오프셋)와 일반 예외 대조군으로 판정한다 — Kafka 비동기 리스너의 `Error` 가 다른 경로로 들어와서 처음에는 "호출 없음" 으로 잘못 보였다.
- 버전·API 사실은 기억이 아니라 조회로: `~/.claude/skills/dependency-bump/scripts/latest-versions.sh`(Maven·Gradle 전용), 캐시된 jar(`~/.gradle/caches/modules-2/files-2.1`)의 `javap`, `META-INF/spring-configuration-metadata.json`. PyPI 는 `https://pypi.org/pypi/<pkg>/json`, 설치된 패키지의 소스와 `importlib.metadata`.

### Python 스킬을 검증할 때

- scratch venv 는 `python3.14 -m venv` + pip. **패키지 조합 변형은 venv 를 분리**한다(extra 유무, httpx 와 httpx2, 구버전 비교). 에이전트가 공용 venv 에 패키지를 추가하면 다른 검증 결과가 바뀐다.
- **"클라이언트가 실제로 받는 것"은 uvicorn 서브프로세스 + 소켓으로 확인**한다. in-process 테스트 클라이언트는 예외를 다시 던지고, 스트림을 버퍼링하고, 타임아웃과 `Content-Length` 를 검사하지 않는다. 종료 동작은 SIGTERM 과 SIGINT 를 둘 다 본다.
- **구현이 갈리는 축은 양쪽을 돌린다**: stdlib 이벤트 루프와 uvloop, httptools 와 h11, 대상 DB 와 SQLite. 한쪽 결과를 일반화해 틀린 일이 여러 번 있었다.
- 기본값은 설정 dict 가 아니라 **동작으로** 확인한다(멈춘 서버에 붙여 타임아웃 재기 등).
- 끝없이 도는 제너레이터·루프를 시험할 때는 서브프로세스로 띄우고 제한 시간 뒤 `kill -9` 한다(이벤트 루프가 점유돼 서버가 멈춘 적이 있다).
- **라이브러리가 동봉한 공식 스킬을 대조 기준으로 쓴다(2026-10-13).** FastAPI 는 0.133.1 부터 패키지 안에 `fastapi/.agents/skills/fastapi/` 를 넣는다(설치 버전과 일치). 공식 스킬이 권하는 모양(제너레이터 엔드포인트, `fastapi run`, `def` 기본)이 실행해 보면 조용히 틀리는 조건을 갖고 있었다 — 공식 권고도 실행으로 판정한다.
- **문서 코드 블록 스윕은 `.omc/artifacts/python-refs-2026-10-13/sweep.py`** (블록마다 compile·ruff·mypy --strict, `--changed-vs main` 이면 바뀐 블록만). 새 파일은 `git add -N` 을 해야 `git diff` 에 잡힌다 — 2026-10-14 새 testing.md 가 이 때문에 첫 스윕에서 빠졌다.
- **공용 PostgreSQL 에서 검증할 때 (2026-10-14)**: 검증 전용 DB(`skillverify_<태그>`)를 만들어 쓰고 끝나면 지운다. 그 DB 안에서 레인 여럿이 돌면 Alembic autogenerate 는 `env.py` 의 `include_name` 으로 자기 테이블만 보게 한다 — 안 그러면 다른 레인의 테이블에 `drop_table` 이 생성되고 `upgrade` 가 그것을 지운다. 서버가 멈추는 장애(정지·풀 고갈·회복)는 공용 인스턴스가 아니라 임시 컨테이너(`postgres:17-alpine`·`redis:8`, `docker pause/unpause`·`stop`·`rm -f`)로 재현한다. 이 맥에는 `timeout` 명령이 없다 — 걸릴 수 있는 프로브는 kill -9 래퍼로 감싼다.
- **mypy 는 번들 typeshed 로 판정한다.** typeshed main 이 `@contextmanager` 의 `Iterator` 반환을 deprecated 로 바꿨지만 mypy 2.3·2.4 는 조용했고 ty 0.0.86 만 실패했다(2026-10-13). 타입 규칙을 바꿀 근거는 최신 typeshed(`curl` 로 main 의 `.pyi`)와 ty·pyright 로도 확인한다.

### Go 스킬을 검증할 때 (2026-10-08 go-style, 2026-10-12 go-service)

- **go.mod `go` 줄 변형마다 모듈을 분리**한다. 같은 툴체인이라도 `go` 줄이 루프 변수·ServeMux 패턴·`rand.Seed`·vet 검사(loopclosure, stdversion, printf)를 바꾼다. 경계 판정은 세 가지로 적는다: 그 코드가 속한 모듈의 `go` 줄 / 메인 모듈의 `go` 줄(GODEBUG) / 툴체인.
- 옛 툴체인은 `GOTOOLCHAIN=go1.2X.Y go ...` 로 돌린다(모듈 캐시에 받아 둔다. 이때 `go` 줄은 툴체인보다 높으면 안 된다). 툴체인 경계 주장은 경계 앞뒤 툴체인을 둘 다 돌린다.
- **golangci-lint 의 "못 잡는다"는 `--uniq-by-line=false --allow-parallel-runners` 와 `max-issues-per-linter: 0`·`max-same-issues: 0` 으로만 판정한다.** 기본 `uniq-by-line` 은 한 줄에 다른 린터가 이미 낸 이슈를 지우고, 병렬 실행은 출력 없이 실패한다 — 두 프로브 레인이 각각 이 때문에 거짓 "none" 을 얻었다. `gopls check` 는 `-severity=hint` 를 줘야 modernizer 등 힌트가 보인다.
- `go test` 는 vet 의 일부(12개)만 돈다. "vet 이 잡는다"는 `go vet ./...` 결과로 판정한다.
- **서비스 동작은 실제 리스너와 원시 TCP 클라이언트로 행렬을 잰다**(2026-10-12 go-service). 같은 설정이라도 다음 요청을 보내는 시점(본문 drain 의 연결 재사용), 래퍼 체인 순서(`r.Pattern`·Flusher·Hijack), 본문을 EOF 까지 읽었는지(연결 끊김 감지)에 따라 결과가 갈렸다. 경쟁이 있는 칸은 한 번 측정값이 아니라 여러 번 돌린 범위로 쓴다 — 재검증에서 "항상 새 연결" 이 실은 0–36 % 재사용이었다.
- **문서 코드 블록은 보이는 그대로 컴파일되는지 기계적으로 훑는다**(`.omc/artifacts/go-service-2026-10-12/sweepfile.py`: 파일의 블록을 한 패키지로 묶고 goimports). `// ...` 생략이 쓰이는 정의를 가리거나 문장만 있는 조각이 Codex 두 번·재검증 한 번에 연달아 나왔다.
- 이 맥미니에서는 cgo 링크가 깨져 있다(CommandLineTools SDK 27.0 tbd). 빌드·테스트는 `CGO_ENABLED=0`, `go test -race` 는 그대로 돈다 — 초안 에이전트 셋이 "`-race` 는 cgo 필요" 라고 잘못 적었다.
- **이 맥미니의 기본 Go 와 `~/.local/bin` 도구는 스킬 기준보다 낡았다 (2026-12-04).** 기본 `go` 는 1.27.1 이고 go-style 의 「Patch releases」 표에 적힌 vet·JSON·`go fix`·net/http 버그가 그대로 있다. 측정은 `GOTOOLCHAIN` 을 스킬 기준 툴체인(2026-12-23 부터 `go1.27.5`)으로 고정한다. `~/.local/bin` 의 staticcheck 2026.2.1 은 go1.27.2 이상에서 export data 오류로 죽고, golangci-lint 는 2.14.0, gopls 는 0.23.0 이다. 기준 버전은 scratch 의 `GOBIN` 에 따로 설치해 쓰고, 「도구가 못 잡는다」 판정 전에 도구 버전을 출력해 확인한다.

### 헤드리스 실전 검증 (트리거·라우팅)

- 세션이 직접 띄운다: `env -u CLAUDECODE claude -p "<프롬프트>" --output-format stream-json --verbose --permission-mode acceptEdits --allowedTools Bash Read Edit Write Glob Grep Skill Agent`. 프롬프트에 스킬을 언급하지 않는다. `--permission-mode bypassPermissions` 는 자동 모드 분류기가 거부한다(2026-10-02). 그때 "사용자만 실행 가능"으로 잘못 결론냈고, 기존 방식은 허용됐다.
- 판정은 트레이스의 도구 호출로 한다. `Skill` 호출과 스킬 파일 읽기를 세는데, 세션이 Read 대신 Bash `grep`/`sed` 로 절만 읽는 경우가 많으니 그것도 센다(`.omc/artifacts/field-2026-10-02/trace.py`).
- **한 실행의 트레이스에 `result` 이벤트가 여러 개일 수 있다 (2026-10-20).** 메인 세션이 백그라운드 에이전트(OMC 리뷰어·검증자 등)를 기다리느라 턴을 두 번 끝내면, 실행 끝에 `result` 가 연달아 찍힌다. 이때 `total_cost_usd` 는 둘 다 세션 누적값이다. 그래서 비용은 최댓값으로 세고(합하면 두 배가 된다), `num_turns`·`duration_ms` 는 구간별 값을 더한다. `trace.py` 는 마지막 이벤트만 읽으므로 턴과 시간을 적게 센다. 플러그인을 비교할 때는 전역에 설치하지 말고 `--plugin-dir <경로>` 로 그 세션에만 얹어 A/B 를 잰다. 승인을 기다리는 흐름은 `--resume <session_id>` 로 같은 승인 문장을 보내 이어 간다. `--resume` 으로 이은 턴의 `total_cost_usd` 도 세션 누적값이다.
- **헤드리스 세션은 사용자 전역 설정의 쓰기 지시까지 실행한다 (2026-10-21).** 전역 CLAUDE.md 의 위키 기록·Codify 지시를 따라, scratch 에서 돌던 평가 세션이 실제 위키 페이지에 절을 추가했다. 그 뒤 `ListAgents` 로 다른 세션을 찾아 메시지까지 보냈다. 띄우기 전에 프롬프트나 `--append-system-prompt` 로 "작업 디렉터리 밖에 쓰지 말 것" 을 주고 `--disallowedTools SendMessage ListAgents` 를 붙인다(두 플래그는 Claude Code 2.1.305 에 있다. 실제 차단 효과는 아직 재지 않았다). 끝나면 트레이스에서 scratch 밖 경로에 대한 Write·Edit·Bash 를 전수 점검한다. 사용자 설정 자체가 필요 없는 비교라면 `--setting-sources project,local` 로 빼는 편이 깨끗하다(전역 CLAUDE.md·사용자 스킬·mod 가 모두 빠진다).
- 시드 결함은 투입 전에 실행으로 재현한다. **재현되지 않으면 스킬 문장부터 의심한다** — 2026-10-02 Hibernate 7.4 에서 "컬렉션 fetch join + 페이지네이션은 메모리 페이징" 이 이렇게 드러났다.

## Codex 리뷰 프롬프트 요령

- 대상 파일, 스택 버전, 조회 가능한 jar/클래스패스 경로를 준다.
- **이미 실행으로 확인된 사실을 나열**하고 "강한 반대 증거 없이는 다시 다투지 말라"고 적는다 — 토큰과 시간이 줄고 새 지적에 집중한다.
- "바이트코드 전체를 덤프하지 말고 출력은 작게"를 적는다(사용량 한도에 걸려 발견 0건으로 중단된 적이 있다).
- 출력 형식: 번호·심각도(wrong/misleading/missing/nit)·file:line·주장·근거·수정안.
- 한도에 걸리면 리셋 시각을 사용자에게 알리고, 대체 리뷰어로 갈지 기다릴지 묻는다.
- Codex 가 DB·브로커에 접근하지 못해 SQLite 나 소스 판독으로만 확인한 지적은 **대상 인프라에서 다시 실행해** 판정한다.
- 여러 파일을 순차 실행하는 스크립트에서 한도 감지는 오류 문구 전체(`hit your usage limit`)로 한다 — 프롬프트 안의 단어와 겹쳐 배치가 멈춘 적이 있다.

## 버전 올릴 때

1. `SKILL.md` 대상 버전 표 갱신(최신은 `latest-versions.sh` 로 조회). **좌표·저장소가 옮겨졌는지도 본다 (2026-12-23)**: ktlint 2.0.0 은 `com.pinterest.ktlint` 가 아니라 `io.github.ktlint.core` 로 나왔고, 옛 좌표만 조회해 「변화 없음」 으로 잘못 적었다. GitHub 릴리스의 최신 태그와 대조한다.
2. **고른 버전의 취약점 확인 (2026-12-23 사용자 요청: 버전을 고를 때 항상 CVE 를 확인한다).** `scripts/cve-targets.toml` 의 버전을 표와 맞추고 `python3 scripts/check-cves.py` 를 돌린다(약 20초, `gh` 로그인 필요). OSV, 각 저장소의 권고, spring.io 공지를 함께 대조한다. 종료 코드 0 없음 / 1 있음 / 2 출처를 못 읽음. **스캐너 0건을 근거로 쓰지 않는다**: 2026-12-23 에 OSV 와 GitHub 전역 DB 는 Spring 12-17 공지 24건과 Jackson·pgjdbc·Netty·SQLAlchemy·Starlette·Pydantic 의 저장소 권고를 하나도 몰랐다. Boot 4.2.1·Framework 7.1.1 의 릴리스 노트에도 CVE 언급이 없다. 걸리는 것은 고정 버전으로 기준을 올리고, 올릴 수 없으면(예: Boot BOM 이 관리하는 버전) 조건과 덮어쓰는 법을 스킬에 적는다. 스킬의 권고 문장은 옛 버전과 새 버전에서 재현한 뒤 조건·영향·수정 버전만 쓰고, 공격 입력은 쓰지 않는다. 업스트림에 보고되지 않은 결함은 스킬에 결함으로 적지 않고 사용자에게 알린다.
3. 스킬 디렉터리에서 버전 문자열을 grep 해 해당 문장만 재검증. 찾을 문자열은 각 `SKILL.md` 의 "Maintaining this skill" 절에 있다(Kotlin: `Boot 4`, `4.1`, `Framework 7`, `Hibernate 7`, `Jackson 3`, `Kotlin 2.`, `2.3.20`, `2.4`, `Spring Cloud 2025`, `Gateway Server WebFlux`, `Security 7.1` / Python: `FastAPI 0.`, `Starlette 1.`, `Pydantic 2.`, `SQLAlchemy 2.`, `Python 3.`, `httpx2`, `fastapi-cli`, `uv 0.`, `ty 0.`, `pyright 1.`, `typeshed` / Go: `go ≥`, `main go ≥`, `toolchain ≥`, `1.27`, `GODEBUG`, `SA`, `golangci`, `gopls`, `go fix` 등).
4. 위키 `skills-authoring.md` 의 "검증으로 뒤집힌 주장" 표 항목은 버전 경계에 걸린 것이 많다 — 우선 재실행.
5. 위키 이력에 한 줄.

## 배포

```sh
ln -s ~/workspace/skills/<skill> ~/.claude/skills/<skill>   # 최초 1회
```

심볼릭 링크라 이후 수정은 즉시 반영된다. 새 스킬을 만들면 링크를 만들고 스킬 목록에 뜨는지 확인한다.

**claude.ai(모바일·웹·데스크톱 채팅)에서도 쓰려면 따로 올린다 (2026-10-14).** `~/.claude/skills/` 는 claude.ai 로 올라가지 않는다. 저장소 루트에서 `zip -r <skill>.zip <skill>`(폴더가 ZIP 루트, 폴더명 = frontmatter `name`, `.omc`·`.DS_Store` 제외)로 묶어 claude.ai Customize > Skills > Add > Upload skill 에 넣는다(여러 ZIP 동시 가능). 7개 모두 frontmatter 수정 없이 보안 스캔을 통과했다. 주의 — (1) Overview·목록의 description 은 500자에서 잘려 보이지만 저장은 전문이다(되돌아온 사본으로 확인). (2) 올린 스킬은 몇 분 안에 `~/.claude/plugins/synced/<uuid>/<skill>/skills/<skill>/` 로 되돌아와 Claude Code 목록에 `<skill>:<skill>` 로 한 번 더 뜬다 — 심볼릭 링크 원본과 중복(2026-12-23 확인. 10월에는 `~/.claude/skills/synced/`, `anthropic-skills:<skill>` 이었다). 끄려면 사용자 설정 `syncClaudeAiSkills: false`. 재업로드 뒤에도 약 10분 안에 새 버전으로 바뀌며, 되돌아온 `SKILL.md` 는 frontmatter 의 여러 줄 `description: >` 이 한 줄 따옴표 문자열로 다시 쓰인 것 말고는 저장소와 같다(2026-10-19 실측). (3) 스킬을 고쳐도 claude.ai 쪽은 자동 갱신되지 않으므로 ZIP 을 다시 올린다. 같은 이름을 올리면 "already exists" 와 Replace/Skip 이 뜨고, Replace 는 스킬마다 확인 모달(현재·새 파일 줄 수 표시)을 거쳐 **같은 스킬의 새 버전**(v2, 이전 버전은 이력에 보존)이 된다 — 별도 스킬이 생기지 않는다(2026-10-19, 7개 실측). 7개를 한 화면에 넣어도 Replace 확인은 하나씩이다. 실측 기록은 위키 `skills-authoring.md` 「claude.ai 업로드」.

## mods — Claude Code 함수 훅 플러그인 (2026-10-07)

**개인 인프라(위키·`~/infra`·Tailscale·OrbStack)에 기대는 mod 는 공개 저장소에 올리지 않는다 (2026-10-15 사용자 지시).** 현재 3개 모두 해당해 `.gitignore` 에 이름으로 올라 있고 노트북 디스크에만 있다 — git 이력·원격 백업이 없으니 고치기 전에 사본을 둔다. 개인 인프라 없이 도는 mod 만 추적한다. 2026-10-07 ~ 10-15 의 공개 이력에는 남아 있다.

`mods/<mod>/` 는 스킬이 아니라 **mod** 다: `.claude-plugin/plugin.json` + `hooks/hooks.json` + `hooks/register.ts(x)` (+ `types/index.d.ts` 상태 계약, `tests/*.test.ts(x)`). 모델이 읽는 절차(스킬)와 달리 하네스가 도구 호출을 **거부·재작성·표시**한다. 현재: `wiki-guard`(위키 편집 규칙 강제), `infra-pane`(`~/infra` 상태 pane·`/infra`), `infra-preflight`(infra 기동 전 Tailscale·BIND_IP 검사). 결정·검증·API 델타는 위키 `wiki/tech/claude-code-mods.md` 에만 기록한다.

- 배포는 스킬과 같다: `ln -s ~/workspace/skills/mods/<mod> ~/.claude/skills/<mod>`. skills 폴더의 플러그인은 매 세션 자동 로드되고 파일 변경 시 리로드된다.
- 켜고 끄기: 각 매니페스트의 `userConfig.enabled`(boolean) 가 `/config` 에 `<mod>.enabled` 행으로 뜬다. 끄면 훅이 통과만 시킨다(mod 마다 꺼진 동작은 `description` 에 적혀 있다).
- 고치는 절차: `claude plugin validate mods/<mod>` → `tsc -p mods/<mod>`(엔진이 로드 때 깔아 둔 `.claude-plugin/types/`·`tsconfig.json` 을 쓴다; 생성물이라 수정·커밋하지 않는다) → `claude plugin test mods/<mod>`(kit 의 모의 바닥 훅 — 실제 git·docker 는 돌지 않으니 실세션에서도 한 번 본다). API 는 early access 라 Claude Code 버전이 오르면 `plugin-authoring` 스킬이 다시 쓰는 타입 파일로 재검사한다.
- 작성 규칙 중 영어 본문·보편 관례 기준은 mod 에도 적용한다. 다만 mod 는 이 노트북의 경로(`~/workspace/llm_wiki`, `~/infra`)를 전제로 하는 개인 도구다 — 경로는 `$HOME` 기준으로만 적는다.
- **mod 를 고친 세션은 끝에 위키 기록까지 한다 (2026-10-13).** 스킬의 8단계와 같다: `wiki/tech/claude-code-mods.md` 에 결정·검증 결과(validate·tsc·test 수, 실물 확인 여부)·API 델타·미확인을 적는다. 먼저 위키의 `git status` 를 보고 `log.md`·`index.md` 가 수정 중이면 그 페이지의 절만 추가하고 log·index·커밋은 건드리지 않은 채 그 세션에 통보한다(SendMessage, 넣을 log 한 줄 포함). "위키에 남길 만하다"로 끝내지 않는다 — 2026-10-08·10-12 두 세션이 그렇게 끝났고 기록은 10-13 에야 트랜스크립트를 다시 읽어 넣었다.
