# Private pilot handover

This is an operator checklist for an authorized lab only. No infrastructure is provisioned
by this repository. Do not run live investigations on a public CI runner.

## Local verification

Run `uv run --locked task check` and the two examples in the README. The loopback test in
`tests/test_end_to_end.py` exercises the real HTTP adapters with a fake token provider and
verifies reuse after replay. The Docker workflow targets Linux amd64, runs as UID 10001,
disables networking, mounts only synthetic fixtures and checks complete and partial outcomes.
There is no image publication. Keep the four PRs in order. With squash-only merges, restack
each child onto main before deleting its parent branch.

## Preflight for a separate approved test

Use an isolated test resource for each destination. Confirm the [metric contract](telemetry.md)
with the source owner. Prepare one immutable object under `incident-input/<id>.json` from an
authenticated source. IDs contain 1–63 lowercase letters, digits or hyphens, beginning with
a letter or digit. Only the single lab profile in the synthetic fixtures is accepted.
Update the input timestamp to correspond to actual test samples. The historical fixture alone
will not recreate samples in Azure. The private command accepts at most one distinct firing
episode. Split larger groups upstream. Resolved-only envelopes exit successfully.

Configure the following environment values in the trusted fixed job template. No credentials
belong in these variables. Unexpected RC_ settings, IP literals in host labels, non-RFC1918
destinations, mismatched DNS answers and redirects cannot supply a new target.

| Setting | Meaning |
| --- | --- |
| RC_WORKSPACE, RC_REGION | First two labels of the managed Prometheus query endpoint |
| RC_OPENAI, RC_DEPLOYMENT | Azure OpenAI resource label and approved model deployment |
| RC_STORAGE | Storage account name for both private containers |
| RC_PROMETHEUS_IP, RC_OPENAI_IP, RC_STORAGE_IP | Independently verified private IPv4 address per destination |

The runtime expects a single approved IPv4 address per service. Check DNS from the same
subnet, certificates for the ordinary service names, TLS 443 and egress policy. Do not disable
certificate checks. Ensure the private DNS zones for each service are linked or forwarded
correctly. Network access to the platform managed identity endpoint must also be available.
Do not attach a second workload identity. Review actual data actions and inherited grants.

| Resource | Required pilot access | Private DNS zone |
| --- | --- | --- |
| Dedicated Azure Monitor workspace | Monitoring Data Reader | privatelink.&lt;region&gt;.prometheus.monitor.azure.com |
| Azure OpenAI resource | Cognitive Services OpenAI User for the selected OpenAI deployment, verify endpoint compatibility | privatelink.openai.azure.com |
| incident-input | Storage Blob Data Reader on the container | privatelink.blob.core.windows.net |
| incident-reports | Container-scoped custom data actions for blobs/read and blobs/add/action only | privatelink.blob.core.windows.net |

The input file already contains the Grafana alert. No Grafana role or token is needed.
Set the Job timeout to 90 seconds, parallelism to one and automatic replica retries to zero.
Use the reviewed image digest with arguments `investigate-once --object <id>`. Restrict
template overrides to trusted operators. The process deadline is 60 seconds. Never pass an
arbitrary endpoint, query, secret or full payload as an argument.

## Acceptance and recovery

1. Inspect effective permission boundaries. Verify approved resource access, blocked access
   to other test resources, absence of delete/overwrite privileges and zero management grants.
   Validate the chosen Responses deployment and model data-handling requirements.
2. Run one synthetic episode and check the report against the five known buckets. The canonical
   object lives at `incident-reports/<scope>/<episode>/<revision>.json`. A partial report is a
   durable result. stdout returns the status and path. stderr emits a structured run event
   with timing, diagnostics and token counts when present. Cost stays null without verified pricing.
3. Repeat with the same ID. Check that the run reuses the saved report with no new inference.
   The revision incorporates a profile digest. Bump the lab policy revision for changes in
   model version, query semantics or prompts. Retain reports for the agreed deduplication
   period through platform lifecycle policy. Do not grant the Job delete access.
4. Exit 2 means invalid input, 3 a profile or policy block, and 4 uncertain or failed persistence.
   Inspect sanitized diagnostics. Retry the same object only after resolving the underlying
   condition. Never treat a generic 403 or missing container as a cache miss. An uncertain
   PUT is reconciled with a validated GET. Do not blindly replay with a new revision.
5. Record the date, principal, private destination checks, model compatibility, costs and
   remaining data gaps. If any boundary fails, stop new starts, preserve reports and use
   offline replay. Review the evidence before enabling any ongoing delivery.

[Blob permissions](https://learn.microsoft.com/en-us/rest/api/storageservices/put-blob) ·
[Private DNS](https://learn.microsoft.com/en-us/azure/private-link/private-endpoint-dns) ·
[Managed Prometheus](https://learn.microsoft.com/en-us/azure/azure-monitor/fundamentals/private-link-azure-monitor-workspace) ·
[Responses](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/responses)
