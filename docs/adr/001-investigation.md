# ADR 001 · Separate evidence from interpretation

Accepted for the first preview. An engineer needs a reproducible explanation of a grouped
Grafana alert, including the cases where data is missing or downstream inference fails.

Run one bounded use case with replaceable telemetry, assessment and report ports. The domain
owns eligibility, evidence IDs, reference validation, certainty and the next check. A provider
can choose between a supported hypothesis and abstention. It cannot issue commands. A measured
zero differs from missing data. Correlation never establishes causation.

Use the trusted workspace, organization, scope, fingerprint and UTC start to identify an
episode. Cache one immutable report per episode and policy revision. Check the stored episode,
digest and cross-field invariants before reuse. Atomic create-only publication prevents competing
writers from replacing a report, although simultaneous evaluations may duplicate inference.
A retry after publication can regenerate the local Markdown view from the canonical JSON.

The initial source profile only supports the synthetic lab service. Reject the entire envelope
on a malformed member or incomplete batch. Only individual firing alerts create investigations.
A new start for the same fingerprint opens a new episode. Revisions must change when selector,
prompt, model or policy semantics change. This preview has no listener or remediation credentials.
