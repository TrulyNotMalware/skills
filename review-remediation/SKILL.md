---
name: review-remediation
description: >
  How to apply review findings without breaking things: triage each finding against the source,
  treat every fix snippet (the reviewer's and your own) as a hypothesis, prove that tests pin the
  fix, re-check each batch of fixes, and report what is verified versus inferred. Use when the
  task is to act on a review that already exists: a review document (review.md, audit or
  security report), PR review comments, Codex or other agent findings, re-checking fixes that
  were already applied, or splitting the fixes across parallel worker agents. Triggers include
  "apply the review", "fix the review findings", "address the PR comments", "리뷰 반영해줘",
  "review.md 반영", "Codex 리뷰 결과 반영", "지적사항 수정", "반영한 수정 재검수". Also use it for
  documentation corrections driven by a review. Not for writing a new review from scratch or
  for rewriting the review's findings; recording remediation status in the review is in scope.
  Stack-specific pitfalls live in the stack skills (for example kotlin-spring-boot); load them
  alongside this one.
---

# Review remediation

A review is a list of hypotheses. Some were reproduced by the reviewer, under the reviewer's
configuration, which may not match your current commit. Applying them is new work with its
own defects: fix snippets that break when pasted, quotes from another commit, replacement code
written in a hurry, tests that pass because they cannot see the bug, and fixes that are each
right but wrong together. This skill is the order of work that catches those before commit.

## Workflow

1. **Pin the baseline.** Record your current commit (`git rev-parse HEAD`) and find the commit
   the review was written against (the review's header, or the PR head at review time). If
   they differ, or the review's commit is unknown, say so and re-locate every cited `file:line`
   before judging it. Quoted code can come from an older commit or from another
   machine's configuration.
2. **Triage each finding from the source.** Open the cited file, its callers and the documented
   intent next to it (comments, migrations, `AGENTS.md`/`CLAUDE.md`, ADRs). Record a verdict with
   one line of evidence: *confirmed*, *confirmed with a narrower condition*, *conclusion right but
   mechanism wrong*, *false positive*, *stale*, *needs a run*, or *unverified*. Run a
   needs-a-run finding now, or report it as open under step 8. A finding nobody can run stays
   *unverified*: do not act on it as fact and do not write it into documentation as fact.
3. **Judge the fix separately from the finding.** A correct finding often comes with a fix that
   breaks something the reviewer did not see. Before applying a suggested change, check:
   - Does removing this leave zero implementations in some profile or mode? (Two mutually
     exclusive configuration classes can mean that none loads in production.)
   - Does a new constraint contradict a documented intent, such as a one-to-many design?
   - Does narrowing a dependency or a visibility break a caller that compiles today?
   - Does the fix cover the whole failure path? (A timeout on the request may not bound reading
     the response body.)
   - Does it change delivery, retry or transaction semantics? Read
     [interactions](reference/interactions.md).
   - Does it delete or rename a field? "Nothing reads it" is not enough: search for the places that
     serialize the type (a stored payload, a message, a hash or idempotency key). If the field is
     part of that output, the stored format changes: before the edit, check how the format is
     versioned and what an older binary does with the new payload.
   - Does it bind the right parties? For an identity or account-linking flaw, list who controls each
     party (the requester, the browser that completes the flow, the account that consents) before
     accepting any binding, the reviewer's or your own. A binding between two parties the attacker
     controls closes nothing: against a forwarded OAuth consent link, a browser cookie/PKCE binding
     and a "confirm in chat" step for the requester both failed, because the attacker was the
     requester and could forward the start link as easily as the consent link.
4. **Treat your own replacement code as a hypothesis too.** Every snippet you write while
   remediating (a different fix, an alternative suggested in passing, an example in a document)
   is compiled or run once before it is committed, even a one-liner.
5. **Decide disagreements by source or execution.** When reviewers conflict, or a finding rests
   on memory ("the SDK already retries 429"), read the library source or run it; a reviewer's
   self-reported confidence is not evidence. A reviewer that could not reach the real database or
   broker (and fell back to SQLite or to reading code) needs its finding re-run on the real one.
   The same goes for a vendor API behind an existing client call: before a fix reuses that call for
   a security decision, read the vendor's documentation for the method *and the token type* in use
   (a profile endpoint that returns an e-mail for user tokens promised nothing for bot tokens, and
   the scope it needed had to be requested together with another one).
   A finding "version X has CVE Y" is decided the same way: by the version that is *resolved* (lock
   file, dependency tree), by the condition in the advisory's text, and by its list of fixed versions.
   A scanner that reports nothing refutes nothing, and it does not prove the fix either: advisories
   published only by the vendor or in the project's repository were missing from OSV and the GitHub
   advisory database for weeks. After the bump, print the resolved version again; a platform or BOM
   can hold the old one.
6. **Apply in small batches and re-check each batch.** Run an independent review lane and the
   execution checks on each batch's diff. Without a second lane, re-read the diff against each
   finding after a break from it, and run the execution checks. Where a stack skill exists, load
   it for the independent review or for the re-read: comparing from memory is not enough (two such
   lanes, run after the ordinary review, found 14 more items). If you are about to open a pull
   request, do this first. Fixes interact with each other and
   with existing code, and a defect created by the remediation cannot be in the original review.
7. **Prove the tests pin the fix.** Revert the fix (or restore the old condition) and watch the new
   test fail; a test that passes either way pins nothing. For a fix that narrows an
   exception type or a range, or that chooses between two parties, also try the [wider or swapped
   version](reference/evidence.md#pins-that-a-wrong-fix-survives). Ask whether the test environment can see
   the defect at all ([evidence](reference/evidence.md)). Besides fakes, add one run of the real
   component against a fake upstream (for example the real CLI against a fake model API). Run the
   revert loop in a copy of the tree, never in place, even when you work alone: a background build
   or test run is a concurrent reader too. See [parallel-workers](reference/parallel-workers.md).
8. **Report honestly.** "Done (unverified)" is *not done*: list it as open with what is needed
   to verify it. Keep measured facts and inferences in separate sections, especially in text
   that another agent or worker will act on; it treats everything in a "facts" list as measured.
9. **Propagate corrections.** When a finding changes a claim in documentation, fix every place
   the claim appears (summary, headings, tables, checklists, Gotchas, index pages), not only the
   paragraph the reviewer cited. Hold the correction to the same evidence standard as the
   original claim: state the condition you verified, not its opposite generalization. When the
   claim is a criterion that sorts items into two treatments ("jobs that do X are split", "calls
   that do Y are retried"), look for a counterexample on each side before writing it (check every
   item when they can be listed): an item that meets the criterion but is treated the other way,
   and one treated this way without meeting it.

## References

| Read | When |
|---|---|
| [interactions](reference/interactions.md) | A fix changes acknowledgement, retries, attempt refunds or requeues, deduplication, transactions, persistence-context clearing, counters, or behavior in only some modes or profiles |
| [parallel-workers](reference/parallel-workers.md) | Remediation or verification is split across subagents, worktrees or concurrent scripts, or you are about to run revert checks while anything else (a background build, a test run, a review lane) reads the tree |
| [evidence](reference/evidence.md) | You are about to rely on a probe, a negative result, a test environment, a measurement or a default, to write a finding into documentation, or to edit many files by script |

## Evidence

Open every cited file, trace the mechanism before documenting it, and check what the test
environment can see before trusting a green run. Negative results and single observations hold
for one configuration only. Scripted bulk edits need an anchor assertion per replacement. Read
[evidence](reference/evidence.md) before you accept a negative result or edit by script.

## Gotchas

- Agent pastes the review's fix snippet as written - the finding was right, the fix removes the
  only implementation or breaks a caller.
- Agent judges a finding from the review's quoted code - the quote is from another commit.
- Agent writes a replacement snippet while fixing a finding and commits it unrun - it does not
  compile.
- Agent closes a vulnerable-dependency finding because the scanner is silent, or because the declared
  version went up - the advisory is not in the scanner's database, or a BOM still resolves the old
  version.
- Agent marks an item done because the suite is green - the test environment could not see the
  defect, or the new test passes with the fix reverted.
- Agent hands a worker an inference listed as a measured fact - the worker copies it into code
  comments and documents as truth.
- Agent fixes the sentence the reviewer quoted - the same claim survives in the summary, a table
  and a Gotcha.
- Agent corrects an overstatement with the opposite overstatement - the correction is not held to
  the evidence standard of the original claim.
- Agent writes a sorting criterion into a rule from the examples that suggested it ("jobs that do X
  are split") - the criterion can fail on both sides (an item that meets it is not split, a split
  item does not meet it); look for a counterexample on each side first.
- Agent deletes an unused field that the previous version requires when it decodes stored rows - rows
  written after the change fail to decode after a rollback.
- Agent reviews each fix alone - a fix meets an existing branch or another fix and produces a
  duplicate send or a lost event. See [interactions](reference/interactions.md).
- Agent's new test sets up the mechanism it is meant to check (a deferral scope, a transaction, a
  wrapper) and then calls the component - the test still passes when a production call site drops
  that mechanism. Drive the test through the real caller, and check that it fails with the mechanism
  removed from that call site.
- Agent wraps a whole method in a new catch for a broad type (`RuntimeException`, NPE) to classify
  one library failure - the catch also reclassifies the agent's own exceptions of that type. Wrap only
  the library call, and only in the state where that failure can happen.
- Agent sums a budget (shutdown time, pool size) from the settings it knows - a stage or code path it
  did not know about waits too. Find the stages in the framework source (lifecycle phases, blocking
  `stop()`/`destroy()`, nested transactions), measure with every one held busy and small timeouts, and
  pin the sum in a test.
- Agent adds a transaction guard to a repository method and re-runs the callers' mocked-manager specs
  (Spring) - they stay green while the production caller throws from inside its own
  `TransactionTemplate`; one spec must go through the real caller with a real manager.
- Agent reverts a fix in place because it works alone - a background build or test run reads the
  reverted file and reports the revert as a failure (or builds an image from it), and a restore of
  the same size within the same second leaves the reverted bytecode in the cache.
- Agent rejects the reviewer's fix and proposes its own in the same breath - the alternative shares
  the blind spot (both bind parties the attacker controls). Enumerate the parties first.
- Agent reuses an existing client call for a new security check - the vendor documents the field
  only for another method or token type, and the check fails closed for every user.
- Agent's test fixture for a secret (a 32-character minimum, a key) trips the repository's secret
  scanner on the pull request - its entropy rule reads the fixture as a credential. Use a
  repetitive, obviously fake value and run the scanner on the diff before pushing.
- Agent follows this file but does not open the reference the table routes to - it rebuilds a
  defect that interactions already lists (in one run, one counter used as both ownership token
  and give-up budget).

## Maintaining this skill

Every rule here came from an observed incident. Add a rule only with the incident it prevents, and
state the condition under which it applies.
