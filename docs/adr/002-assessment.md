# ADR 002 · Bound the model's authority

Use a single Azure OpenAI Responses call on a deployment that supports Structured Outputs.
The model sees only the closed correlation object. It cannot change the queries, evidence,
certainty or action policy. No tools or external user content are provided. The schema limits
the syntax. Application code then validates the exact support set and permitted next check.

Only complete, coincident series trigger inference. A refusal, timeout, invalid response or
throttling during inference preserves the observations and yields a partial finding. Never retry
a model request automatically. Record token counts only when returned. Request storage is
disabled, which does not establish a general log retention guarantee.

Use the Azure OpenAI resource endpoint with the Responses audience and an approved model
deployment. Validate access using a dedicated inference principal in the private pilot.
Compare against the rule alone on labeled replays before enabling routine inference.
Measure unsupported suggestions, useful abstentions, latency and cost.

[Responses](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/responses)
and [Structured Outputs](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/structured-outputs).
