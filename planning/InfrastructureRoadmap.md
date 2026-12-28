# Infrastructure roadmap

[Project and live progress](https://github.com/users/KarlSchoch/projects/1) · [First discovery task](https://github.com/KarlSchoch/missour.ai/issues/56)

Each phase owns a demonstrable outcome. Refine later work when the previous milestone supplies evidence. The board owns status and priorities.

## M1 — Autonomous development

[Phase 1 · Development environment](https://github.com/KarlSchoch/missour.ai/issues/50) separates test execution from production. Mirror the Compose services, use synthetic data and verify development access independently from production diagnostics. Review the earlier diagnostics branch before adapting it.

[Phase 2 · Observability](https://github.com/KarlSchoch/missour.ai/issues/51) connects request, background job and release references. Reproduce a reported failure without exposing customer content.

## M2 — Reliable delivery

[Phase 3 · CI/CD](https://github.com/KarlSchoch/missour.ai/issues/52) binds independent human approval to a tested image digest. Rehearse denial and rollback before production activation.

### GitHub review before enabling deployment

- [Repository controls](https://github.com/KarlSchoch/missour.ai/issues/83) — Check connector installation scope, Actions and workflow write access, CLI grants, actual PR authors, administrator bypasses and recovery. A personal CLI login can cover more repositories than the connector. Inspect secret locations without reading values.
- Require independent review of workflow files, ownership rules and deployment scripts. Check plan and repository visibility before relying on branch rules or environment reviewers. Avoid locking out the sole owner if automation shares the owner's identity.
- [CI](https://github.com/KarlSchoch/missour.ai/issues/82) — Run untrusted changes without secrets or deployment credentials. Minimize GITHUB_TOKEN per job. Do not execute untrusted checkout code in privileged workflows. Review third-party actions and isolate deployment runners.
- [Deployment identity](https://github.com/KarlSchoch/missour.ai/issues/85) — Keep production credentials out of general repository secrets. Prefer short-lived credentials, protected environments and restricted refs. Test whether workflow edits allow bypass.
- [Release authorization](https://github.com/KarlSchoch/missour.ai/issues/86) — Prevent self-approval. If independent review cannot be enforced, keep release authority outside the pipeline. Record approval for a specific digest and migration plan. Verify health and rollback in a rehearsal.

[Phase 4 · Portability](https://github.com/KarlSchoch/missour.ai/issues/53) includes [PostgreSQL migration](https://github.com/KarlSchoch/missour.ai/issues/46), media storage, queue isolation, provisioning and restore exercises.

## M3 — Scalable development

[Phase 5 · Staging](https://github.com/KarlSchoch/missour.ai/issues/54) evaluates contention, release risk and cost. [Phase 6 · Preview environments](https://github.com/KarlSchoch/missour.ai/issues/55) compares temporary VMs, Compose and Kubernetes. A documented decision to defer is valid.

## Deliverable map

- **1A** — Agent identities and security boundaries
- **1B** — Development infrastructure provisioning
- **1C** — Autonomous development and testing
- **1D** — Operational readiness and acceptance
- **2A** — Structured application logging
- **2B** — Centralized observability
- **2C** — Restricted production troubleshooting
- **3A** — Continuous integration and repository controls
- **3B** — Artifact management and development promotion
- **3C** — Controlled production deployment

## Decisions

- [Separate compute](../docs/architecture/decisions/001-environment-isolation.md)
- [Independent identities](../docs/architecture/decisions/002-agent-identity-strategy.md)
- [Deliverable reviews](../docs/architecture/decisions/003-deliverable-based-development.md)
