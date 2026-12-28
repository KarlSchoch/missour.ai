# Separate identities by responsibility

Agreed direction for planning. Implementation status lives in the [project](https://github.com/users/KarlSchoch/projects/1).

## Context

An agent using a personal administrative identity can inherit excessive authority. A separate key alone cannot protect other credentials available to the same process.

## Decision

Isolate the local agent session, development identity and restricted production diagnostic identity. Preserve human recovery access. Add a separate deployment principal before automated release. Reject shared administrative keys.

## Consequences

Verify each grant and denial, audit access and document key rotation. Review GitHub CLI and app permissions independently. Workflow edits must not defeat human release approval.

Revisit short-lived credentials and workload identities as the deployment platform evolves.
