# Lab telemetry contract

The adapter accepts episodes from the authenticated file boundary. Grafana URLs, annotations
and free-form queries are never used. The managed Prometheus query origin comes from trusted
configuration. Grant Monitoring Data Reader on a dedicated test workspace. A label selector
is not an authorization boundary.

The lab must export exactly one pre-aggregated sample per completed UTC minute per selector.
The timestamp must identify the bucket end. Scrape-time gauges without that guarantee are
incompatible. Replace the example metrics only with a reviewed selector and revision change.

- E1 uses `rc_api_5xx_1m` for lab / ai / inference-api / test.
- E2 uses `rc_upstream_429_1m` for the same scope and deployment model-test, including retries.

The adapter queries both counts and original sample timestamps over five evaluations.
Instant-vector lookback can repeat older values. The timestamp query prevents those values
from counting as fresh. Multiple series, malformed numbers and misaligned evaluations are
invalid. A different scope terminates the investigation. Empty, partial, stale and inaccessible
results never become zeros. Two concurrent signals each have a five-second attempt budget
and one bounded retry per transient read. Access denials never retry.

See [Azure Managed Prometheus](https://learn.microsoft.com/en-us/azure/azure-monitor/metrics/prometheus-api-promql).
Run `uv run pytest tests/test_prometheus.py` for the loopback HTTP contract. No Azure resource
is needed. The private network and token provider are wired by the runtime change.
