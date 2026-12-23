# ADR 003 · Run one episode per private job

Use a manual Azure Container Apps Job for the pilot. Each invocation gets a bounded input
object ID, reads one authenticated lab episode and writes a canonical JSON report. Production
webhook routing is intentionally outside this change. A job is not an HTTP listener.

| Runtime | Private access | Authentication | Operational trade-off |
| --- | --- | --- | --- |
| Job | VNet-integrated environment, private endpoint DNS and restricted egress | Dedicated system-assigned identity | Cold start but no always-on listener. Chosen for sparse investigations. |
| Warm worker | Same network requirements plus a reachable ingress or private broker | Own managed identity | Measure if wake-up time becomes a material portion of p95. Requires health checks and shutdown handling. |
| CI | A standard hosted runner has no native route to the private VNet | Separate OIDC federation only if a trusted deployment workflow is added | Retain synthetic testing only. Never expose a private runner or job-start privilege to public PR code. |

An existing private queue could later trigger executions. A receiver must authenticate Grafana,
split batches and durably enqueue before acknowledging. The consumer must acknowledge only after
a verified write or reuse. A Grafana private endpoint does not establish an outbound route.
Check the actual sender, DNS, authentication and service tier before choosing a broker.

[Jobs](https://learn.microsoft.com/en-us/azure/container-apps/jobs) ·
[VNet](https://learn.microsoft.com/en-us/azure/container-apps/custom-virtual-networks) ·
[GitHub hosted runners](https://docs.github.com/en/organizations/managing-organization-settings/about-azure-private-networking-for-github-hosted-runners-in-your-organization) ·
[OIDC](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-azure)
