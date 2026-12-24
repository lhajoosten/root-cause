# root-cause

Investigate an authenticated Grafana alert from a file and produce a preview with
source references. The example uses synthetic observations and a recorded assessment.
It requires no credentials or network after dependency installation.

```sh
uv sync --locked --all-groups
uv run --frozen root-cause replay --case tests/fixtures/high-5xx --out .local/reports
uv run --frozen root-cause replay --case tests/fixtures/missing-429 --out .local/reports
uv run --frozen task check
```

Open the JSON path printed on stdout or its Markdown sibling. The first example shows
two simultaneous spikes and suggests comparing traces. The second keeps the observed
5xx counts and skips the model because the 429 series is unavailable. Reusing the same
episode and revision returns the first result. Use a fresh output directory when experimenting
with changed fixtures. All firing alerts in a replay case use its one recorded window.

The five buckets are consecutive UTC minutes ending at the alert's rounded-down minute.
Each series must have at most one error in each of the first three buckets and at least
five in each of the last two. These demonstration thresholds are not production defaults.
See [ADR 001](docs/adr/001-investigation.md). Regenerate contracts with
`uv run python -m root_cause.bootstrap.schemas` after intentional schema changes.


## Repository checks

- **Upkeep inventory** runs every Monday and on manual dispatch. Download the `upkeep-inventory` artifact for declarations, supported lockfiles and reusable workflow pins. A partial report needs review. No dependency PRs are created.
- **Source complexity** runs Lint Gate on PRs and main. Strict mode blocks errors in Rust, TypeScript, TSX and Python. Nesting deeper than three levels and more than five parameters block the change.
- **Rolling Release preview** runs manually from main. It reads merged PRs since the initial commit or most recent stable tag. It has no publishing credentials. Before enabling publication, protect main and the proposal branch and follow the [provider setup](https://github.com/lhajoosten/rolling-release/blob/98d74f7baf4977d3275f63a4dea05804e6fe2d80/docs/consumer-setup.md).

Use `chore(ci)` for maintenance of these tools. Batch routine pin updates in a single PR. They wait for the next releasable change. Classify user-facing fixes and breaking changes by their actual impact.

## Pull request titles

Use `type(scope): subject` with a lowercase component. For example, `fix(parser): handle empty input` signals a patch and `feat(api)!: remove legacy routes` signals a breaking change. Rolling Release checks the live title on each edit.

## Private lab investigation

The separate `investigate-once` command consumes one trusted Blob object, checks two Managed
Prometheus metrics and optionally asks a Foundry deployment to assess their co-occurrence.
It uses a dedicated managed identity and private IPv4 endpoints. See the [pilot checklist](docs/private-pilot.md),
[metric definitions](docs/telemetry.md), [assessment policy](docs/adr/002-assessment.md),
[runtime choice](docs/adr/003-runtime.md) and [identity decision](docs/adr/004-identity.md).
The offline examples above remain the default exercise.
