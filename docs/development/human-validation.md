# Human validation

Start with the highest-risk assumption. Say where to test, what fixture to use and how long it should take. Give a visible expected result and an explicit rejection condition for every check. Avoid repeating routine automated coverage.

| Risk | Suggested review |
| --- | --- |
| Low | Read the changed guidance and follow a link or sample invocation. |
| Medium | Try the affected workflow, an edge case and one neighboring behavior. |
| High | Exercise failure and recovery with synthetic fixtures. Check permissions and data exposure. |
| Critical | Review the change plan and recovery evidence independently. Obtain separate authorization for live execution. |

For a role change, try an allowed diagnostic and a denied command against a disposable target. Reject if a prohibited action succeeds or raw customer data appears. Verify rotation rejects the old key and preserves administrator recovery.

For billing, test a successful delivery, duplicate submission and failed save with simulated providers. Compare expected credit totals and evidence of reconciliation. Stop if a duplicate charge or unauthorized provider call occurs.
