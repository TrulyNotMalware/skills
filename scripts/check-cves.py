#!/usr/bin/env python3
"""Compare the versions in scripts/cve-targets.toml with published security advisories.

Three sources, because none of them is complete: OSV (what most scanners read), the advisories each
project publishes in its own GitHub repository (they can reach OSV weeks later or never), and
spring.io/security (its page and feed show only the newest entries, so the sitemap is the index).
Needs the `gh` CLI logged in. Another target file can be given as the argument.

Exit code: 0 nothing found, 1 findings or something to read by hand, 2 a source could not be read (the result is then incomplete)."""
import datetime
import html
import json
import re
import subprocess
import sys
import tomllib
import traceback
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

TARGETS = Path(__file__).with_name("cve-targets.toml")
SPRING = "https://spring.io/security"
SPRING_INDEX = "https://spring.io/sitemap-0.xml"
SPRING_YEARS = 2
BOM = "https://repo1.maven.org/maven2/org/springframework/boot/spring-boot-dependencies/{0}/spring-boot-dependencies-{0}.pom"
CONTROL = ("PyPI", "jinja2", "3.1.4")  # known vulnerable: proves that OSV answers

Version = tuple[tuple[int, ...], int, int]


def fetch(url: str, body: dict[str, Any] | None = None) -> str:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data, {"User-Agent": "check-cves", "Content-Type": "application/json"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return str(response.read().decode("utf-8", "replace"))
        except (TimeoutError, urllib.error.URLError):
            if attempt == 2:
                raise
    raise AssertionError("unreachable")


STAGES = {
    "dev": 0, "snapshot": 0, "a": 1, "alpha": 1, "b": 2, "beta": 2, "m": 3, "milestone": 3,
    "c": 4, "rc": 4, "cr": 4, "": 5, "final": 5, "ga": 5, "release": 5, "post": 6, "sp": 6,
}  # fmt: skip


def parse(version: str) -> Version:
    """Release numbers without trailing zeros, the stage and its number. An unknown suffix is an error."""
    match = re.fullmatch(r"v?(\d+(?:\.\d+)*)(?:[.-]?([a-z]+)[.-]?(\d*))?", version.strip().lower())
    if match is None or (match[2] or "") not in STAGES:
        raise ValueError(version)
    numbers = [int(part) for part in match[1].split(".")]
    while len(numbers) > 1 and numbers[-1] == 0:
        numbers.pop()
    return tuple(numbers), STAGES[match[2] or ""], int(match[3] or 0)


def affected(version: str, spec: str) -> bool | None:
    """True or False for ">= 1.2, < 1.5", "1.2 - 1.5" or "1.2"; None when the range cannot be read."""
    if bounds := re.fullmatch(r"\s*(\d\S*)(?:\s+-\s+(\d\S*))?\s*", spec):
        spec = f">= {bounds[1]}, <= {bounds[2] or bounds[1]}"
    spec = spec.replace("==", "=")
    clauses = re.findall(r"(<=|>=|<|>|=)\s*([^\s,<>=]+)", spec)
    if not clauses or re.sub(r"(<=|>=|<|>|=)\s*[^\s,<>=]+|[\s,]", "", spec):
        return None
    mine = parse(version)
    try:
        compare = {"<": mine.__lt__, "<=": mine.__le__, ">": mine.__gt__, ">=": mine.__ge__, "=": mine.__eq__}
        return all(compare[operator](parse(bound)) for operator, bound in clauses)
    except ValueError:
        return None


def normal(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def spellings(name: str, listed: list[str]) -> set[str]:
    """Names an advisory may use for a package: some repositories give only the group or the artifact."""
    return {normal(spelling) for spelling in [name, *listed, *(name.split(":") if ":" in name else [])]}


def osv(packages: list[tuple[str, str, str]]) -> list[list[str]]:
    queries = [{"package": {"ecosystem": e, "name": n}, "version": v} for e, n, v in packages]
    results = json.loads(fetch("https://api.osv.dev/v1/querybatch", {"queries": queries}))["results"]
    return [[vuln["id"] for vuln in result.get("vulns", [])] for result in results]


def repository(repo: str) -> list[dict[str, Any]]:
    command = ["gh", "api", "--paginate", f"repos/{repo}/security-advisories?per_page=100&state=published"]
    done = subprocess.run(command, check=False, capture_output=True, text=True, timeout=60)
    if done.returncode:
        raise OSError(done.stderr.strip()[:200])
    advisories: list[dict[str, Any]] = json.loads(done.stdout)
    return advisories


def spring_page(identifier: str) -> tuple[str, str, dict[str, list[str]]]:
    text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", fetch(f"{SPRING}/{identifier}"), flags=re.DOTALL)
    lines = [line for part in re.sub(r"<[^>]+>", "\n", text).split("\n") if (line := html.unescape(part).strip())]
    start, end = lines.index("Affected Spring Products and Versions"), lines.index("Mitigation")
    products: dict[str, list[str]] = {}
    current: list[str] = []
    for heading, line in re.findall(r"(?m)^(.+?)\s*:$|^(.+)$", "\n".join(lines[start + 1 : end]).replace("\n:", ":")):
        if heading:
            current = products.setdefault(heading, [])
        else:
            current.append(line)
    summary = " ".join(lines[lines.index("Description") + 1 : start])
    return identifier, summary[:150], products


def fixed_versions(entry: dict[str, Any]) -> list[Version]:
    fixes = []
    for text in re.findall(r"\d+(?:\.\d+)+[\w.-]*", entry["patched_versions"] or ""):
        try:
            fixes.append(parse(text))
        except ValueError:
            continue
    return fixes


def verdict(version: str, entries: list[dict[str, Any]]) -> tuple[bool | None, str]:
    """Judge one advisory for one package: True affected, False not, None to be read by hand. Many
    ranges are left open at the top (">= 1.5.0", fixed in 2.4.0); only those are compared with the
    fixed versions, where a fix in the version's own release line settles it."""
    mine = parse(version)
    line_fixed = any(fix[0][:2] == mine[0][:2] and fix <= mine for e in entries for fix in fixed_versions(e))
    results: list[bool | None] = []
    texts = []
    for entry in entries:
        spec = entry["vulnerable_version_range"] or ""
        hit = affected(version, spec)
        fixes = fixed_versions(entry)
        if hit and fixes and re.fullmatch(r"\s*>=?\s*[^\s,]+\s*", spec):
            hit = True if max(fixes) > mine else False if line_fixed else None
        results.append(hit)
        if hit is not False:
            texts.append(f"{spec} -> {entry['patched_versions'] or 'no fix'}")
    return True if True in results else None if None in results else False, "; ".join(texts)


def spring_affected(version: str, spec: str) -> bool | None:
    last = re.fullmatch(r"(\S+) and (?:earlier|older)(?: versions)?", spec)
    return affected(version, f"<= {last[1]}" if last else spec)


def spring(products: dict[str, str]) -> tuple[list[str], list[str]]:
    oldest = datetime.date.today().year - SPRING_YEARS + 1
    index = set(re.findall(r"/security/(cve-(\d+)-\d+)", fetch(SPRING_INDEX)))
    identifiers = sorted(identifier for identifier, year in index if int(year) >= oldest)
    if not identifiers:
        raise OSError("the index lists no advisory")
    with ThreadPoolExecutor(12) as pool:
        pages = list(pool.map(spring_page, identifiers))
    print(f"spring.io: {len(pages)} advisories since {oldest}")
    found, unread = [], []
    for identifier, summary, listed in pages:
        for product in listed.keys() & products.keys():
            verdicts = {spec: spring_affected(products[product], spec) for spec in listed[product]}
            if any(verdicts.values()):
                found.append(f"{product} {products[product]}: {identifier} {summary}")
            unread += [f"{product}: {identifier} range {spec!r}" for spec, hit in verdicts.items() if hit is None]
    return found, unread


def main() -> int:
    targets = tomllib.loads((Path(sys.argv[1]) if len(sys.argv) > 1 else TARGETS).read_text())
    boot, reviewed = targets.pop("spring"), targets.pop("reviewed", {})
    bom = dict(re.findall(r"<([\w.-]+\.version)>([^<]+)<", fetch(BOM.format(boot["boot"]))))
    packages = [
        (ecosystem, name, entry.get("version") or bom[entry["bom"]], entry.get("repo"), entry.get("listed", []))
        for ecosystem, entries in targets.items()
        for name, entry in entries.items()
    ]
    found: list[str] = []
    unread: list[str] = []
    failed: list[str] = []
    accepted: list[str] = []

    try:
        *results, control = osv([(e, n, v) for e, n, v, *_ in packages] + [CONTROL])
        if not control:
            failed.append("OSV: the known vulnerable control package came back clean")
        found += [f"{n} {v}: OSV {', '.join(ids)}" for (_, n, v, *_), ids in zip(packages, results) if ids]
    except (OSError, KeyError, ValueError) as error:
        failed.append(f"OSV: {error!r}")

    repos = sorted({repo for *_, repo, _ in packages if repo})
    with ThreadPoolExecutor(8) as pool:
        pending = {repo: pool.submit(repository, repo) for repo in repos}
    for _, name, version, repo, listed in packages:
        if repo is None:
            continue
        try:
            advisories = pending[repo].result()
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            failed.append(f"{repo}: {error!r}")
            continue
        names = spellings(name, listed)
        named = {normal(e["package"]["name"] or "") for a in advisories for e in a["vulnerabilities"] or []}
        if advisories and not names & named:
            unread.append(f"{name}: none of the {len(advisories)} advisories of {repo} names it, only {sorted(named)[:6]}")
        for advisory in advisories:
            entries = [e for e in advisory["vulnerabilities"] or [] if normal(e["package"]["name"] or "") in names]
            if not entries:
                continue
            hit, text = verdict(version, entries)
            line = f"{name} {version}: {advisory['ghsa_id']} {advisory['severity']} ({text}) {advisory['summary'][:90]}"
            note = reviewed.get(advisory["ghsa_id"], {})
            if hit is not False and note and note.get("version", version) == version:
                accepted.append(f"{name} {version}: {advisory['ghsa_id']} {note['reason']}")
            elif hit is None:
                unread.append(line)
            elif hit:
                found.append(line)

    try:
        spring_found, spring_unread = spring(boot["products"])
        found += spring_found
        unread += spring_unread
    except (OSError, ValueError) as error:
        failed.append(f"spring.io: {error!r}")

    print(f"{len(packages)} packages, {len(repos)} repositories")
    for title, lines in (("AFFECTED", found), ("READ BY HAND", unread), ("ACCEPTED", accepted), ("SOURCE FAILED", failed)):
        for line in lines:
            print(f"{title}  {line}")
    return 2 if failed else 1 if found or unread else 0


if __name__ == "__main__":
    try:
        status = main()
    except Exception:  # noqa: BLE001  an uncaught error would exit with 1, the code for findings
        traceback.print_exc()
        status = 2
    sys.exit(status)
