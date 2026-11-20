# ortask Roadmap

**Recommendation (Codex).** Deliver these outcomes in order. See
[tasks.org](../tasks.org) for task status and acceptance criteria.

## 1. Finish the everyday terminal workflow

Make `orti` and `ptui` restore the terminal after failures and keep task
editing predictable through save, cancellation, and recovery. Finish direct
state and priority actions, including for subtasks, and add tag editing.
Measure responsiveness on large task files.
(`t0009.6.2`, `t0013`, `t0015`, `t0016`; [interactive workflow](interactive.md))

## 2. Make busy lists easier to work through

Fit short views to their contents, offer fixed-height and full-screen modes,
and finish shared sorting and filtering so users can triage tasks and
projects without losing their place.
(`t0018`, `t0039`; [interactive workflow](interactive.md), [project navigator](ptui.md))

## 3. Show and manage what blocks a task

Build on read-only dependency inspection in `ort show`. First make
prerequisites visible and navigable in `orti`, then support editing them, then
enforce completion rules.
(`t0056.2`–`t0056.4`; [dependency design](dependencies.md))

## Other tracked work

Registry repair, Org parsing, archive policy, and consolidated reporting each
have their own work in [tasks.org](../tasks.org)
(`t0052`, `t0020`, `t0057`, `t0058`).
