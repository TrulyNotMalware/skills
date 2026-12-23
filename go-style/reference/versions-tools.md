# Versions, gates and tools

Applies to the Go 1.27.5 toolchain with go.mod `go` lines from 1.21 to 1.27, staticcheck 2026.2.2,
golangci-lint v2.16.0 and gopls v0.25.0. Every matrix below was run with those versions unless a
row says "(docs)" or names others. Read this before trusting a "since Go 1.x" rule, a tool's silence, or a
`go fix` rewrite.

Contents: [The three gates](#the-three-gates) · [Matrices](#matrices) ·
[Version boundaries](#version-boundaries) · [Patch releases](#patch-releases) · [stdversion](#stdversion) · [go fix](#go-fix) ·
[What each tool runs](#what-each-tool-runs) · [golangci-lint baseline](#golangci-lint-baseline) ·
[Reported-by vocabulary](#reported-by-vocabulary) · [Gotchas](#gotchas)

## The three gates

A Go change reaches a program by one of three routes, and the go.mod `go` line plays a different
part in each:

| Tag | Gate | Who decides |
|---|---|---|
| `(go ≥1.22)` | Language semantics (loop variables, generic methods, vet checks keyed to the file version) | The `go` line of the module that contains the code. A `//go:build go1.21` line lowers it for one file |
| `(main go ≥1.24)` | GODEBUG-controlled library and runtime behaviour | Only the main module's `go` line (or `go.work`). Dependencies' `go` lines are ignored. A `godebug` block in go.mod, `//go:debug` lines in package main, or the `GODEBUG` environment variable override it |
| `(toolchain ≥1.25)` | Everything else | The toolchain that builds the binary, whatever the `go` line says |

Read go.mod before applying any version rule: `go` (minimum version and language version),
`toolchain` (the toolchain `go` switches to when `GOTOOLCHAIN` allows it), and `godebug`.
`go mod init` writes the running toolchain's full version (`go 1.27.5` on 1.27.5, `go 1.26.12` on
1.26.12), so a new module gets the newest semantics and checks; lower the line on purpose if the
code must build with an older toolchain. A library cannot rely on a `(main go ≥…)` behaviour: the
binary that imports it decides.

## Matrices

**Loop variables `(go ≥1.22)`.** Same source, toolchains 1.27.5 and 1.26.12:

```go
func counters() []func() int {
	var fs []func() int
	for i := 0; i < 3; i++ {
		fs = append(fs, func() int { return i })
	}
	return fs // calling each: 0 1 2 when this module says go >= 1.22; 3 3 3 below
}
```

go 1.21: `3 3 3`, goroutines and `&i` likewise, and a `t.Parallel()` subtest table tests only the
last case and passes. go 1.22 and 1.27: `0 1 2`. vet `loopclosure` reports only a `go` or `defer`
func literal (or errgroup `g.Go`) that is the last statement of the loop body, and the `t.Run` +
`t.Parallel` shape, not this closure; it is silent in go ≥1.22 files; golangci's govet disables it for a go ≥1.22
module even when one file lowers itself with `//go:build go1.21` (that file still runs the old
semantics; `go vet` and gopls still report it). In go ≥1.22 modules `x := x` copies are dead code:
`go fix:forvar` removes them, `golangci:copyloopvar (opt-in)` reports them.

**ServeMux patterns `(main go ≥1.22)`.** `mux.HandleFunc("GET /items/{id}", h)` with a request for
`/items/7`: main module at go 1.21 → 404 (the pattern is not parsed as method + wildcard); go 1.22
→ 200. A library at go 1.21 that registers the pattern still gets 200 in a go 1.22 main module.
`GODEBUG=httpmuxgo121=0` at run time gives 200 in the go 1.21 module, `=1` gives 404 in the go
1.22 one. Reported by: `golangci:govet httpmux (opt-in)` ("possible enhanced ServeMux pattern used
with Go version before 1.22"); `vet+test stdversion` when the handler calls `r.PathValue`; vet,
staticcheck, golangci standard and gopls were silent on the pattern alone.

**`panic(nil)` `(main go ≥1.21)`.** go 1.20 line: `recover()` returns nil, so a deferred
`if r := recover(); r != nil` treats the panic as "no panic". go ≥1.21: `recover()` returns a
`*runtime.PanicNilError`. Reported by: `gopls:nilness` "panic with nil value",
`golangci:govet nilness (opt-in)`.

**`math/rand.Seed` `(main go ≥1.24)`.** Program `rand.Seed(1)` + three `rand.Intn(1000)`:

| main go line | toolchain | output deterministic |
|---|---|---|
| 1.23 | go1.23.12, go1.24.13, go1.26.12, go1.27.5 | yes |
| 1.24 | go1.24.13, go1.26.12, go1.27.5 | **no** (`Seed` is a no-op) |
| 1.24 + `GODEBUG=randseednop=0` | go1.26.11, go1.27.5 | yes |

Reported by: `staticcheck SA1019` (deprecated) only; nothing says the call does nothing. For a
reproducible sequence use a local generator:

```go
func shuffled(items []string, seed uint64) []string {
	r := rand.New(rand.NewPCG(seed, 0)) // math/rand/v2: same seed, same order
	out := slices.Clone(items)
	r.Shuffle(len(out), func(i, j int) { out[i], out[j] = out[j], out[i] })
	return out
}
```

gosec G404 reports every `math/rand` generator; that is expected outside security code.

**Timer channels.** 200 000 `time.After(time.Hour)` in a loop, and `Timer.Stop` on a timer that
fired but was not received:

| toolchain | main go line | `cap(t.C)` | stale value after `Reset`/`Stop` | `Stop()` result | heap growth |
|---|---|---|---|---|---|
| 1.22.12 | 1.22 | 1 | yes | false | +42 MB |
| 1.23.12, 1.26.8, 1.26.12 | 1.22 | 1 | yes | false | +50–53 MB |
| 1.23.12, 1.26.8, 1.26.12 | 1.23 | 0 | no | **true** | 0 |
| 1.27.1, 1.27.5 | any | 0 | no | true | 0 |

On 1.23–1.26 a go.mod `godebug asynctimerchan=1` brings the old semantics back (run on 1.26.8 and
1.26.11). Go 1.27 removed the setting, with six others (next paragraph). Code that branches on
`Stop()`'s result changes path, not only the drain. `staticcheck SA1015` (`time.Tick` leak) fires only for go
lines 1.21 and 1.22 and never in package main; nothing reports `time.After` in a loop.

**GODEBUG settings removed in Go 1.27 `(toolchain ≥1.27)`**: `asynctimerchan`, `gotypesalias`,
`tls10server`, `tls3des`, `tlsrsakex`, `tlsunsafeekm`, `x509keypairleaf`. Each one at its old
value (`asynctimerchan=1` or `2`, `gotypesalias=0`, `tls10server=1`, `tls3des=1`, `tlsrsakex=1`,
`tlsunsafeekm=1`, `x509keypairleaf=0`), on go1.27.5 (`//go:debug` and `go` command rows: go1.27.4):

| Where the old value is set | Result |
|---|---|
| go.mod `godebug` line | `go: error loading go.mod: go.mod:5: removed GODEBUG "tlsrsakex" set to old value "1"`: nothing builds |
| `//go:debug` line in package main (run with `tlsrsakex=1`) | `invalid //go:debug: removed GODEBUG ...`: that package does not build |
| `GODEBUG` in the environment of the binary | `fatal error: removed GODEBUG "tlsrsakex" set to old value "1" in environment`, exit 2, before `main` |
| `GODEBUG` in the environment of an installed 1.27 `go` command | the same fatal error, even with `GOTOOLCHAIN=go1.26.11`: the command dies before switching |

The new value (`tlsrsakex=0`, `asynctimerchan=0`) is accepted everywhere. A binary built by go1.26.11
ran with `GODEBUG=tlsrsakex=1`, so a deployment that sets one of these for an old client exits at
start-up once the image is rebuilt with 1.27, while CI, which never sets it, stays green. Search
go.mod, `//go:debug` lines and the deployment's environment for the seven names before moving to 1.27.
Reported by: `compiler` for go.mod and `//go:debug`; none for the environment.

**`slices.Delete`, `Compact`, `Replace` `(toolchain ≥1.22)`.** They now zero the tail between the
new and the old length. A go 1.21 module built with go1.22.12, 1.26.12 or 1.27.5: the old header
after `Delete([1 2 3 4 5], 1, 3)` reads `[1 4 5 0 0]` (go1.21.13: `[1 4 5 4 5]`). The returned
slices are identical; only code that keeps using the old header changes. Discarding the result as a bare
statement is reported by `vet` unusedresult; `_ =` and reading the old header: none — test or review.

**Use before the error check `(toolchain ≥1.25)`.**

```go
f, err := os.Open(path)
name := f.Name() // f is nil when Open failed
if err != nil {
	return "", err
}
```

Toolchains 1.21–1.24 returned the error without a panic (the compiler moved the nil check);
1.25 and later panic, whatever the `go` line. Other shapes (`fi.Size()` on a nil `FileInfo`, a field
read through a nil pointer) panic on every toolchain. Reported by: none — test or review
(staticcheck SA5011 no longer exists; govet nilness was on).

## Version boundaries

| Version | Change | Gate | Evidence |
|---|---|---|---|
| 1.21 | `panic(nil)` becomes `*runtime.PanicNilError` | main | run |
| 1.21 | `min`, `max`, `clear` builtins | go line | docs |
| 1.21 | `slices`, `maps`, `cmp`, `log/slog`; `context.WithoutCancel`, `AfterFunc`; `sync.OnceFunc`/`OnceValue(s)` | toolchain | run for the context and sync APIs |
| 1.22 | Per-iteration loop variables; `range` over an int | go line | run / docs |
| 1.22 | ServeMux method and wildcard patterns | main (`httpmuxgo121`) | run |
| 1.22 | `slices.Delete`/`Compact`/`Replace` zero the tail; `math/rand/v2` | toolchain | run / docs |
| 1.23 | Timer channels unbuffered, unstopped timers collectable | main (`asynctimerchan`) until 1.26 | run |
| 1.23 | `range` over functions (`iter.Seq`) | go line | docs |
| 1.23 | `maps.Keys`/`Values` added, returning `iter.Seq` (`x/exp/maps` returned a slice) | toolchain (+ stdversion) | run |
| 1.24 | `math/rand.Seed` is a no-op | main (`randseednop`) | run |
| 1.24 | `omitzero`; `t.Context`, `b.Loop`, `strings.Lines` | toolchain | run on 1.27.4 |
| 1.24 | vet printf reports a non-constant format string with no arguments | go line | run (go 1.21: silent; go 1.26: `vet+test`) |
| 1.25 | Delayed nil checks fixed (use-before-check panics) | toolchain | run |
| 1.25 | `sync.WaitGroup.Go`; `testing/synctest`; vet `waitgroup` | toolchain | run |
| 1.25 | Container-aware `GOMAXPROCS` | main | docs |
| 1.26 | `new(expr)` | go line | run |
| 1.26 | `errors.AsType`; `go fix` rebuilt on modernizers | toolchain (+ stdversion) | run |
| 1.27 | `asynctimerchan` and six other GODEBUG settings removed; timers always use the 1.23 semantics; an old value in go.mod fails the build, in the environment kills the binary | toolchain | run (all seven) |
| 1.27 | `encoding/json` runs on the v2 implementation (opt out: `GOEXPERIMENT=nojsonv2`) | toolchain | run: v1 behaviour kept from 1.27.2, only the U+FFFD escape form differs; 1.27.0–1.27.1 call `MarshalText` on string-kind map keys ([patch releases](#patch-releases)) |
| 1.27 | `go test` runs `stdversion` | toolchain | run |
| 1.27 | vet printf: `%w` given a `*E` where `E` implements `error` ("defeats errors.Is") | go line | run (go 1.26: silent; go 1.27: `vet+test`) |
| 1.27 | `goroutineleak` pprof profile (1.26: `GOEXPERIMENT=goroutineleakprofile`) | toolchain | run |
| 1.27 | Generic methods (cannot implement interface methods); struct literal keys through embedded fields | go line | run |
| 1.27 | HTTP/1 `Response.Body.Close` drains the unread part in the background when the body's `Content-Length` is at most 256 KiB (an unknown length is tried up to that size) and draining ends within 50 ms (source); `Close` returns before the drain ends, so the connection becomes reusable only afterwards and a request sent at once may still dial a new one. `Close` is still required, and a larger or slower body must be read to EOF for reuse | toolchain | run: 200 KiB, next request at once: `GotConnInfo.Reused` true in 29 of 30 runs on 1.27.4, while the Transport still dialed a spare connection in most runs (counted at the server); 300 KiB (even with only 50 KiB unread) and a stalled body not reused; 1.26.8 and 1.26.11 only after reading to EOF |

Two consequences of the "go line" rows: raising the `go` line can make `go test` fail on code that
passed (printf), and lowering it silently changes behaviour (loops, routing).

## Patch releases

Patch releases fix bugs that build, vet and test cleanly. Require at least go1.27.5 on the 1.27 line
and go1.26.12 on the 1.26 line (the CI image, or a go.mod `toolchain go1.27.5` line where
`GOTOOLCHAIN` allows switching): the first four rows are in every earlier release run here, 1.25.14
included. Every row was run on both sides of the fix, if there is one; the gate is the toolchain,
whatever the `go` line, except in the `go fix` row: errorsastype rewrites only modules at `go 1.26`
or later:

| Bug (issue) | Silent on (run) | Fixed on (run) |
|---|---|---|
| HTTP client behind an `https://` proxy that negotiates HTTP/2: after a `GET http://H/`, a `GET https://H/` to the same `host:port` went to the proxy itself, without `CONNECT` or TLS to the origin; the proxy could read it, `Authorization` included, and its answer came back as a 200 (golang/go#83384) | go1.24.13, go1.25.14, go1.26.0, go1.26.11, go1.27.0, go1.27.4 | go1.26.12, go1.27.5: HTTP/1.1 to the proxy, `CONNECT` for https |
| Compiler, a flag set inside a loop reads as false for ever: `retried := false; for wait := !immediate; ; wait = true { if wait { backoff(retried) }; if try() { return }; retried = true }` passed `false` every time; the same loop with `if !immediate \|\| retried` was right (golang/go#83423) | go1.23.12, go1.24.13, go1.25.14, go1.26.0, go1.26.11, go1.27.0, go1.27.4 | go1.26.12, go1.27.5 |
| `Time.ZoneBounds` on the last day of a leap year returns an `end` before the instant, so a loop stepping from one zone change to the next never advances: 2024-12-31 12:00 in New York or Berlin with Go's own tzdata (`time/tzdata`, `lib/time/zoneinfo.zip`); macOS zone files hid it until 2040 (golang/go#83118) | go1.26.11, go1.27.4 (2040: from go1.23.12) | go1.26.12, go1.27.5 (`end` is then the end of the year, not a zone change) |
| `Resolver.LookupNetIP` drops the IPv6 zone: `fe80::1%lo0` gave `fe80::1`; `LookupIPAddr` kept it (golang/go#82552) | go1.23.12, go1.24.13, go1.25.14, go1.26.0, go1.26.11, go1.27.0, go1.27.4 | go1.26.12, go1.27.5 |
| Compiler, `append(x, make([]T, f())...)` drops `f`'s side effects when `f` is inlined and returns a constant: with `func (e *enc) size() int { e.next++; return 4 }`, `append(b, make([]byte, e.size())...)` grew `b` by 4 and left `next` at 0. Right with `n := e.size()` first, a computed result, or `-gcflags=-l` (golang/go#83425) | go1.25.5, go1.25.14, go1.26.0, go1.26.12, go1.27.0, go1.27.5; go1.24.13 not affected | **not fixed in go1.26.12 or go1.27.5** |
| `go vet ./...` reports nothing, exit 0, for a package an earlier `go vet` analysed only as a dependency: `go vet ./b` (b imports a), then `go vet ./...` missed a's self-assignment, and kept missing it until `go clean -cache` (an edit to a reported it; reverting the edit was silent again). An earlier `go test` or `go build` did not cause it, and a fresh cache reported it (golang/go#81861) | go1.26.0, go1.26.8, go1.27.0, go1.27.1 | go1.26.9, go1.27.2; go1.25.14 not affected |
| `json.Marshal` calls `MarshalText` on map keys of a string kind: `map[Key]int{"a": 1}`, `Key.MarshalText` returning `"T:A"`, gave `{"T:A":1}` instead of `{"a":1}`; `GOEXPERIMENT=nojsonv2` gave `{"a":1}` (golang/go#81362) | go1.27.0, go1.27.1 | go1.27.2; 1.26.8 and 1.26.11 never |
| `go fix` (errorsastype) rewrites `errors.As(err, &target)` whose target interface does not embed `error` into `errors.AsType[I]`, which fails to compile: `I does not satisfy error (missing method Error)` (golang/go#81389) | go1.27.0, go1.27.1 | go1.27.2 (that call is left alone; a `*fs.PathError` target is still rewritten). 1.26 toolchains have no errorsastype fixer |
| HTTP/2 over TLS: a request sent with `:scheme http` reached the handler with `r.TLS == nil`, so code that asks "was this HTTPS?" through `r.TLS` gets no; a request with `:scheme https` kept `r.TLS` (golang/go#81816) | go1.27.0, go1.27.1 | go1.27.2; go1.26.8 and 1.26.11 set `r.TLS` |
| HTTP/1 client: a `resp.Body.Read` running while another goroutine calls `Close` can block until the idle connection is closed (the 1.27 background drain): 5 s with `IdleConnTimeout: 5s`, 90 s with `http.DefaultTransport`; with `IdleConnTimeout` 0, until the server closes it or `CloseIdleConnections` is called (source). One flushed byte, read to EOF during `Close`: hung after 20–565 requests in 11 of 12 runs on one machine and after 456–2903 in 7 of 45 on another, up to 3000 requests a run (golang/go#81411) | go1.27.0, go1.27.1 | go1.27.2, go1.27.4, go1.26.11: no hang in 3000 requests |

Reported by: the compiler for code that `go fix` already rewrote; none for the others — test or
review. The `go vet` row is a reporting failure itself, so a clean `go vet` on an affected toolchain
proves nothing. Narrower ones, same fix releases: on amd64 `x << y` (or `>>`) and `y == 64` in one
function gave a wrong comparison (golang/go#82838; go1.25.14, 1.26.11 and 1.27.4 under Rosetta);
`json.Indent` with a non-blank prefix, an empty indent and input ending in a newline plus spaces
never returned (golang/go#82107; go1.27.4, not 1.26).

Two behaviours changed in go1.26.12 and go1.27.5 themselves (run against 1.26.11 and 1.27.4):

- **`multipart` ignores continued file names** (`filename*0="a"; filename*1="b.txt"`, also
  `filename*0*=`, which mail clients write for long names): when the name comes only that way,
  `Part.FileName()` is `""`, `r.FormFile` returns `http.ErrMissingFile` and the content lands in
  `PostFormValue`. Plain `filename=` (also next to the pieces) and `filename*=UTF-8''…` still work;
  `mime.ParseMediaType` on the part's `Content-Disposition` joins the pieces and keeps directories.
  Reported by: none — test or review.
- **After the ML-KEM hybrids TLS now prefers P-384 to X25519 and P-256**: a client with the default
  `CurvePreferences` needs a `HelloRetryRequest`, one more round trip, for every TLS 1.3 handshake
  with a server that has only X25519, resumed ones included (none before; none with TLS 1.2 or with
  `CurvePreferences: []tls.CurveID{tls.X25519}`). `GODEBUG=tlsdemote256ecc=0` restores the old order.

## stdversion

A module whose `go` line is older than an API it calls still compiles with a newer toolchain. A
`go 1.24` module using `errors.AsType` (1.26) and `WaitGroup.Go` (1.25), toolchain 1.27.5: builds
and runs; `vet+test stdversion` reports "errors.AsType requires go1.26 or later (module is go1.24)"
(with go1.26.8 and go1.26.11 `go test` passed, because stdversion joined the `go test` subset in
1.27); golangci govet and gopls report it; staticcheck does not; `go test -vet=off` passes; building with
`GOTOOLCHAIN=go1.24.13` fails with `undefined: errors.AsType`. Raise the `go` line or use the older
API. stdversion is silent in modules below go 1.21 (source), so it never reports a 1.21 API.

## go fix

`go fix -diff ./...` prints the rewrites and exits 1 when there are any; `go fix ./...` applies
them. The analyzer list changes with the toolchain: check `go tool fix help` instead of trusting
a count. Each analyzer has its own minimum `go` line, which can be later than the API it uses
(`maps.Copy` exists since 1.21 but is rewritten to from go 1.23 on). One corpus, go
lines 1.21 to 1.27, first line at which each rewrite appeared:

| go line | Rewritten from this line on |
|---|---|
| 1.21 | `interface{}` → `any`; atomic-only `int64` field → `atomic.Int64`; `sort.Slice` on strings → `slices.Sort`; `min`/`max`; `strings.Cut`, `CutPrefix`; `slices.Contains`; `strings.Builder` |
| 1.22 | removal of `x := x`; `for i := range n`; `reflect.TypeFor` |
| 1.23 | `maps.Copy`; `slices.Backward` |
| 1.24 | `strings.SplitSeq`; `t.Context()`; the omitzero fix below |
| 1.25 | `wg.Go(...)` |
| 1.26 | `errors.AsType` |
| 1.27 | struct literal keys through embedded fields |

- **The omitzero fix deletes `omitempty` from `time.Time` and struct fields** (`json:"at,omitempty"`
  becomes `json:"at"`) and prints `ignoring alternative fix "Replace omitempty with omitzero
  (behavior change)"`. Output stays identical, because `omitempty` never omitted those fields; if
  the intent was to omit zero values, write `omitzero` by hand.
- Not in `go fix`: `b.Loop` (gopls suggests it: a hint from v0.25, a warning in v0.24), `slices.Delete`,
  `append` clipping, `fmt.Appendf`. `atomictypes` leaves a field that is also read or written
  without `sync/atomic`.
- The rewritten corpus still built, vetted and passed its tests at go 1.21, 1.24 and 1.27. Run it
  on a clean working tree and review the diff like any other change.

## What each tool runs

| Tool | Default behaviour (run) | Blind spots that matter |
|---|---|---|
| `go vet ./...` | 35 analyzers (`go tool vet help`) | No `shadow`, `nilness`, `unusedwrite`, `scannererr`. On go1.27.0–1.27.1 and 1.26 before 1.26.9 it can report nothing from the cache ([patch releases](#patch-releases)) |
| `go test` | Only 12 vet analyzers on toolchain 1.27 (11 before, without stdversion): atomic, bools, buildtag, directive, errorsas, ifaceassert, nilfunc, printf, slog, stdversion, stringintconv, tests. Runs them on packages without test files too; `-vet=off` skips them, `-vet=all` runs all 35 | copylocks, lostcancel, loopclosure, waitgroup, testinggoroutine, unusedresult, structtag, unmarshal, timeformat, defers, composites pass `go test`. `go help test` lists 11 (no `slog`) |
| `staticcheck ./...` | SA, S, ST, U checks except the non-default SA9003, ST1000, ST1003, ST1016, ST1020–ST1023 | Never runs QF checks, not even with `-checks all`. SA5011 is gone. SA4023 was silent in `_test.go` files |
| golangci-lint `default: standard` | errcheck, govet, ineffassign, staticcheck, unused. Its staticcheck adds QF checks, SA9003 and ST1023 | Output is filtered silently: `uniq-by-line: true` keeps one issue per line across linters; 50 issues per linter, 3 identical ones (a notice only with `-v`). A second run that cannot take the lock within 5 s exits with "parallel golangci-lint is running" and no findings unless `--allow-parallel-runners` |
| `gopls check` | Default severity is warning | Modernizers (bloop too from v0.25), unusedwrite, deprecated, QF1009 and omitzero are hints: add `-severity=hint`. `shadow` is off. Does not show SA4023, SA5000, SA1015, SA9001 |
| `govulncheck ./...` | Entries of the Go vulnerability database whose symbol the code reaches: exit 3 | A vulnerable package imported without that call, or another package of its module: "No vulnerabilities found.", a count, exit 0; ids only with `-show verbose`. A required module that nothing imports: not scanned. `-format json` always exits 0. Tests only with `-test`, and then not in-package ones (golang/go#80601). No network: exit 1. The standard library is the running toolchain's, not the `go` line's ([choosing a version](../SKILL.md#choosing-a-version)) |

When a tool's silence matters, re-run golangci-lint with `--uniq-by-line=false
--max-issues-per-linter=0 --max-same-issues=0`: in the probes the default output hid SA1014 behind
govet unmarshal, SA5008 behind structtag, ST1012 behind ST1005, and SA9001/SA5003 behind errcheck
on the same `defer f.Close()` line. The `std-error-handling` exclusion preset hides errcheck's
reports on `Close`, `Flush`, `os.Remove`, `os.Setenv` and `fmt.Fprintln`, including `defer f.Close()`
on a written file.

## golangci-lint baseline

For a project with no lint config. Verified with `golangci-lint config verify` and run on seeded
code: errcheck, noctx, nilerr, errorlint, gosec, goimports, nilness and unusedwrite all fired;
`httpmux` fired only in a go 1.21 module and was silent at go 1.22 and in the go 1.26 snippets.

```yaml
version: "2"
linters:
  default: standard
  enable: [bodyclose, errorlint, exhaustive, gosec, nilerr, noctx, rowserrcheck, sqlclosecheck]
  settings:
    govet:
      enable: [httpmux, nilness, unusedwrite]
    errcheck:
      check-type-assertions: true
    gosec:
      excludes: [G104] # errcheck already reports unchecked errors
  exclusions:
    presets: [common-false-positives]
formatters:
  enable: [goimports]
issues:
  max-issues-per-linter: 0
  max-same-issues: 0
  uniq-by-line: false
```

- `std-error-handling` is left out on purpose (see above). If a team keeps it, review `Close` and
  `Flush` on written files by hand.
- errorlint reports every non-wrapping `%v` of an error in `fmt.Errorf`; mark a deliberate one at
  an API boundary with `//nolint:errorlint // <why>`, as errcheck's read-only `Close` is marked.
- `goimports` alone: it includes gofmt, and enabling both reports every unformatted file twice.
  `copyloopvar` is left out: it only finds dead `x := x` copies, which `go fix` removes.
- Not in the baseline but useful in review: govet `shadow` (noisy), gocritic (its default set
  includes `exitAfterDefer`; `deferInLoop` and `exposedSyncMutex` need `enabled-checks`),
  `nilnesserr`, `containedctx`, `contextcheck`, `musttag`.

## Reported-by vocabulary

The references end each pitfall with **Reported by:**, using only these labels:

| Label | Meaning |
|---|---|
| `compiler` | The build fails |
| `gofmt` | `gofmt -l` lists the file; golangci-lint's gofmt/goimports formatters report it |
| `vet` | `go vet ./...` reports it (on toolchains from 1.26.9 and 1.27.2, or with a fresh `GOCACHE`); `go test` does not |
| `vet+test` | In the 12-analyzer subset: `go test` fails with `[build failed]` |
| `staticcheck <check>` | staticcheck CLI default (SA, S, ST); `(non-default)` needs `-checks` |
| `golangci:<linter> (standard)` / `(opt-in)` | In `default: standard`, or must be enabled (for govet analyzers: `settings.govet.enable`) |
| `gopls:<analyzer>` | Shown by `gopls check` at default severity; `(hint)` only with `-severity=hint` or in the editor |
| `go fix:<name>` | Rewritten by `go fix` |
| `-race` | The race detector at run time |
| `none — test or review` | Nothing reported it: vet, `go test`, staticcheck (default and `-checks all`), golangci-lint standard and a wide opt-in set (gocritic all checks, revive, gosec, errorlint, nilerr, govet enable-all, …) with `--uniq-by-line=false`, and `gopls check -severity=hint` |
| `(docs)` | Taken from documentation or source; not run |

## Gotchas

- Agent writes "since Go 1.22" for loop or routing behaviour - the `go` line decides (the containing module's for loops, the main module's for routes), not the toolchain.
- Agent registers `"GET /items/{id}"` in a binary whose main module's `go` line is below 1.22 - every request gets 404; only the opt-in govet `httpmux` reports it.
- Agent seeds `math/rand` for a reproducible test - with a main `go` line ≥1.24 the seed is ignored.
- Agent drains a timer with `if !t.Stop() { <-t.C }` on Go ≥1.23 semantics - `Stop` returns true after the timer fired, so the branch changes; the drain is unnecessary.
- Agent keeps a removed GODEBUG setting at its old value (`asynctimerchan=1`, `tlsrsakex=1`, `x509keypairleaf=0`, …) when moving to Go 1.27 - in go.mod nothing builds; in the deployment's environment the binary (and the `go` command) exit at start-up while CI stays green.
- Agent runs go1.27.0–1.27.1 - `go vet` can stay silent from the cache, string-kind JSON map keys go through `MarshalText`, `go fix` writes code that does not compile, and HTTP bodies can hang; a 1.26 toolchain before 1.26.9 has the vet bug.
- Agent treats any recent patch release as good enough - before go1.27.5 and go1.26.12 the compiler freezes some loop flags at false, and an `https://` proxy that speaks HTTP/2 can read https requests.
- Agent calls a method with side effects inside `append(b, make([]byte, e.size())...)` - from Go 1.25 to 1.27.5 the side effect is dropped when the method is inlined and returns a constant; assign the size first.
- Agent uses an API newer than the `go` line - it builds; `go test` fails on 1.27 (stdversion) and an older toolchain cannot build it.
- Agent runs `go test` and calls the code vet-clean - copylocks, lostcancel and loopclosure are not in its subset (unless `-vet=all`).
- Agent reads golangci-lint's default output as complete - one issue per line, 50 per linter, 3 identical.
- Agent runs `go fix` to "add omitzero" - it removes `omitempty` instead.
- Agent trusts `gopls check` without `-severity=hint` - modernizer and unusedwrite findings are hidden.

## Official sources

- [Go, backwards compatibility, and GODEBUG](https://go.dev/doc/godebug) and [Go toolchains](https://go.dev/doc/toolchain)
- Release notes: [1.21](https://go.dev/doc/go1.21), [1.22](https://go.dev/doc/go1.22), [1.23](https://go.dev/doc/go1.23), [1.24](https://go.dev/doc/go1.24), [1.25](https://go.dev/doc/go1.25), [1.26](https://go.dev/doc/go1.26), [1.27](https://go.dev/doc/go1.27)
- [cmd/vet](https://pkg.go.dev/cmd/vet), [Using go fix to modernize Go code](https://go.dev/blog/gofix)
- [staticcheck checks](https://staticcheck.dev/docs/checks/), [golangci-lint configuration](https://golangci-lint.run/docs/configuration/), [gopls analyzers](https://go.dev/gopls/analyzers)
