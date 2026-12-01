---
description: Run the whole project end to end — preflight, backend, frontend, CI/CD, verify
---

Build the office attendance app described in CLAUDE.md from scratch, end to end.

Run these phases in order, using the instructions in each command file as your spec:
1. `.claude/commands/00-preflight.md`
2. `.claude/commands/01-backend.md`
3. `.claude/commands/02-frontend.md`
4. `.claude/commands/03-cicd.md`
5. `.claude/commands/04-verify.md`

Rules:
- Create a task list with one item per phase (and sub-items for big steps); keep it updated.
- Only stop to ask the user for the things listed in CLAUDE.md §7, for confirmations required by
  CLAUDE.md §6.6, and for deploy/push approvals. Batch questions so the user isn't pinged repeatedly.
- After each phase: gates green, PR merged, PROGRESS.md updated, a 2–4 line status message.
- If resuming, read docs/PROGRESS.md and `git log` first and continue from the first incomplete phase.

$ARGUMENTS
