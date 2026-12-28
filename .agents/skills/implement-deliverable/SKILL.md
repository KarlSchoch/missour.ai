---
name: implement-deliverable
description: Implement or resume a missour.ai infrastructure deliverable such as 1B, grouping its GitHub subtasks into a single reviewable PR. Use for assigned implementation or requested PR revisions. For independent assessment use review-pr.
---

# Implement a missour.ai deliverable

## Reconstruct the assignment

- Start with [AGENTS.md](../../../AGENTS.md), the [roadmap](../../../planning/InfrastructureRoadmap.md) and [workflow](../../../docs/development/agent-workflow.md). Check instructions for each affected path.
- Resolve the requested code in [Deliverable Progress](https://github.com/users/KarlSchoch/projects/1/views/6). Read the parent phase, matching sub-issues, prerequisites, decisions and latest linked PR discussions. If the board is unavailable, reconstruct from public issues and report any uncertainty. Never infer readiness from issue order.
- Check local changes, remote branches, PR state and target revision. For a revision request, use the existing PR and its unresolved feedback. If already merged, identify any remaining operational work before starting a follow-up. Do not reopen completed scope.
- Establish which tasks are authorized and unblocked. A merged provisioning script proves only that the code landed. Check for evidence of actual provisioning before relying on a live environment.

## Execute and hand off

1. Preserve unrelated work. Reuse the deliverable branch or start from current main. Reference issue numbers in focused commits. Track task status and sanitized evidence where authorized.
2. Ask for one concrete decision when needed, with a recommendation, cost or risk and affected tasks. Continue independent work. A board state or comment does not authorize spending, permission changes, production access or deployment.
3. Derive acceptance checks from each issue and test the combined outcome. Use [test guidance](../../../planning/YouTubeLiveTests.md) and synthetic inputs. Keep external provider calls opt-in. Explicitly distinguish local, simulated and authorized host results.
4. Prepare one review using the [PR template](../../../.github/PULL_REQUEST_TEMPLATE.md). Map issues to evidence and identify the highest-risk assumption, rejection conditions, recovery and remaining approvals. Use ordinary references when merge alone cannot satisfy an issue.
5. Request human review once on the lead task. Do not approve or merge. Apply the [completion criteria](../../../docs/development/definition-of-done.md) to each task separately.
6. When pausing, leave a concise handoff with issue and PR links, branch, exact revision, commands, results, unverified items, decisions needed and next safe action. If GitHub writes are unavailable or unauthorized, return the handoff in chat and identify unsynced state.
