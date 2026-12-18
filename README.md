# root-cause

## Repository checks

- **Upkeep inventory** runs every Monday and on manual dispatch. Download the `upkeep-inventory` artifact for declarations, supported lockfiles and reusable workflow pins. A partial report needs review. No dependency PRs are created.
- **Source complexity** runs Lint Gate on PRs and main. Strict mode blocks errors in Rust, TypeScript, TSX and Python. Nesting deeper than three levels and more than five parameters produce warnings. The empty repository is allowed during bootstrap. Remove `allow_empty` when the first supported source lands.
- **Rolling Release preview** runs manually from main. It reads merged PRs since the initial commit or most recent stable tag. It has no publishing credentials. Before enabling publication, protect main and the proposal branch and follow the [provider setup](https://github.com/lhajoosten/rolling-release/blob/3424699763853243c2f6ebed667087692a603629/docs/consumer-setup.md).

Use `chore(ci)` for maintenance of these tools. Batch routine pin updates in a single PR. They wait for the next releasable change. Classify user-facing fixes and breaking changes by their actual impact.

## Pull request titles

Use `type(scope): subject` with a lowercase component. For example, `fix(parser): handle empty input` signals a patch and `feat(api)!: remove legacy routes` signals a breaking change. Rolling Release checks the live title on each edit.
