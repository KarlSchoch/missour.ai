# Separate development compute

Agreed direction for planning. Implementation status lives in the [project](https://github.com/users/KarlSchoch/projects/1).

## Context

Tests on the live host compete with production for compute, storage and the host kernel. Local provider results can differ from hosted results.

## Decision

Use a dedicated development Droplet with a representative Compose stack and synthetic data. Reserve production for bounded read-only diagnostics and explicit connectivity probes. Reject shared production test execution.

## Consequences

Budget for separate capacity and accept that provider behavior may vary by IP. Report environment differences with each live check.

Revisit disposable VMs or orchestration when idle cost or parallel work justifies it.
