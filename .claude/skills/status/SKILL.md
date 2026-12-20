---
name: status
description: Where the wedding app build stands and what to do next. Use when the builder asks for the status, progress, "where are we", what's running, blocked or ready, or what's next, and at the start of a session that continues the build. Can also start build sessions for ready specs when asked.
---

# Build status

The truth lives in GitHub: epics → specs → tickets as sub-issues with blocked-by links, labels, open PRs and `claude/spec-*` branches. Read it live; never answer from memory or an old handoff.

## 1. Gather

1. Run `scripts/dev/status.sh` (add `--all` only if asked about finished work). It prints, per epic and spec: tickets done, building, in a PR, ready, blocked (and by what), human work, open PRs with their checks, and computed next steps. It needs only `gh` and `git`.
2. If you have the `list_sessions` tool, list the account's sessions (`mine: true`) and keep those titled `Build: …`: which are working, blocked on the builder, done or failed. A spec shows **building** in the script only once its session has labelled it `in-progress`, pushed its branch or opened a PR, so sessions fill that gap.
3. Read the newest **Handoff** comment on any spec marked building or with an open PR, only if the builder asks for detail.

## 2. Report (short, phone-sized)

- **Progress:** one line per epic that has work started (`Epic 2: 0/4 specs; 2.1 building`), and a count of specs not yet written.
- **Running now:** each build session or open PR, with its spec and state (checks green, failing, still building).
- **Waiting on the builder:** BLOCKING questions on #120 first, then human tickets that are ready now (not those still waiting on others).
- **Next step:** one, the most useful (merge a green PR > start a ready spec > write the next specs), with a ready-to-paste prompt in a code block. Offer one, not a menu, unless there's a real choice.

Use the glossary's terms. Don't paste the whole script output unless asked.

## 3. Act, only when the builder asks

**Start build sessions** for specs with ready tickets, one cloud session each (`create_session`, `source_url` the repo, `outcome_branch` `claude/spec-<x>-<y>`, title `Build: Spec X.Y <name> (#N)`), with this prompt, filled in:

```
Read AGENTS.md. Add the `in-progress` label to Spec X.Y (#N) now; remove it when you finish or hand off.
Run the implement-spec skill on Spec X.Y (#N) with integration branch claude/spec-x-y. Every ticket test-first with tdd; follow the Docs rule; 390 px screenshots of changed screens. Any subagent you launch uses model "sonnet", never Opus.
Build only tickets whose blockers are closed; if the rest wait on another spec, stop after the unblocked ones with a Handoff.
Run scripts/dev/test-all.sh, push, and open one PR to main that closes the finished tickets (do not merge it).
The builder accepts your defaults: never stop to ask him; only decisions that need him (hard to reverse, costly, legal/privacy, family choices, or a new ADR) go as a comment on #120.
Other sessions build in parallel: before your final push, merge origin/main and re-parent any Alembic migration onto main's head.
When done, post a Handoff comment on #N and end with a short summary.
```

**Write the next specs:** one writer per placeholder spec of the next epic(s), running `/to-spec` then `/to-tickets` without interviewing the builder; defaults go under **Assumed**, only #120-worthy questions are posted, and each epic gets a Handoff comment.

**Merge a PR** only when the builder says so in chat, and only with green checks.

Never start a production deploy from this skill: that needs the builder's own command naming production (AGENTS.md).
