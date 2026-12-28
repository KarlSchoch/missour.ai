# Deliverable workflow

Use the [board](https://github.com/users/KarlSchoch/projects/1) for assignments and status. Use issues for evidence and Git for durable instructions. A strategic milestone spans two phases. A deliverable groups tasks into a single review.

1. Check Agent Ready and the phase's native sub-issues. Review dependencies and prior decisions. Use the existing deliverable branch if available, otherwise use `infra/<deliverable>-<summary>` from main.
2. Move active work to In Progress. Commit coherent checkpoints with issue references. Preserve unrelated changes. Record relevant evidence on each issue.
3. Move to Automated Validation. Run targeted tests, integrated tests and negative cases. Document failed attempts and residual gaps. Return failures to In Progress.
4. For missing dependencies use Blocked. For human decisions use Awaiting Decision and set Human Action, Review Effort and the recommended choice. Continue safe independent work.
5. Request review once per deliverable. Set Ready for Human Review and Human Action on the lead task, link siblings and include [human checks](human-validation.md). For requested revisions use Changes Requested and update the same PR.
6. Clear Human Action once resolved. Apply the [completion checklist](definition-of-done.md). Keep release approval separate from merge.

Split a review when the changes require different authorization, create independent rollback risks or cannot be tested coherently together. When a later phase has no deliverable yet, agree on the review boundary before implementation.
