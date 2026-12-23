# ADR 004 · Isolate the investigation principal

Choose a system-assigned managed identity dedicated to one Job and environment. Its executions
reuse the same principal. Replacing the resource requires reviewing role assignments and
removing stale references. Avoid coupling the investigator to Grafana, AKS, the monitored
application, CI or a future writer.

A user-assigned managed identity can outlive a resource and can be shared. Consider a separate
one per environment if the principal must be provisioned first or the Job is frequently replaced.
Share only across interchangeable workloads with the same owner, scope, data, risk and auditing
requirements. Each attached workload can exercise the shared permissions. Selecting a different
client ID inside the same process does not enforce isolation. Split workloads if inference
and raw telemetry require separate trust boundaries. This pilot supports the system identity only.

Restrict who can attach identities, change images or override job execution templates. Review
inherited permissions and group membership. Propagation and token caching may delay revocation.
Use workload shutdown and egress controls for containment. A later work-item writer must have
its own identity, approval policy and audit record.

[Microsoft guidance on reuse, lifecycle, audit and permissions](https://learn.microsoft.com/en-us/entra/identity/managed-identities-azure-resources/managed-identity-best-practice-recommendations) ·
[Job identity options](https://learn.microsoft.com/en-us/cli/azure/containerapp/job/identity?view=azure-cli-latest)
