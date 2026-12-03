# Repository Guidelines

## Project Structure

- `packages/*/src/` contains the TypeScript workspace packages. `action-space` validates and enumerates configurations, `runner` executes evaluation episodes, `search` ranks configurations and writes artifacts, `policy-store` manages policies, and `plugin-meta-controller` integrates with DeepSeek Harness (DSH).
- `tasks/{g0,dev,test}/` holds benchmark manifests, fixtures, and checkers. `configs/` holds model and availability settings. `scripts/` contains experiment and verification CLIs, `analysis/` contains reporting and audit tools, and `docs/` records protocols and decisions.

## Build, Test, and Development

Use Node.js 24 and pnpm 12.18.0 to match CI. Run these commands from the repository root in order.

- `pnpm install --frozen-lockfile` installs workspace dependencies.
- `pnpm build` compiles packages in dependency order. Workspace imports resolve through `dist/`, so build before type checking or testing.
- `pnpm typecheck` checks package types without emitting files.
- `pnpm test` runs Vitest once across packages and task checkers.
- `node --import tsx/esm scripts/run-search.ts --dry-run` previews configurations, rounds, and budget without API calls. Use `--self-test` to exercise experiment artifact generation locally.

## Coding Style and Naming

Use strict TypeScript and NodeNext ESM. Match nearby code with two-space indentation, single quotes, and omitted semicolons. Follow the package convention for `.js` extensions in relative imports. Use camelCase for functions and variables, PascalCase for types, and kebab-case for new multiword source filenames. Preserve existing snake_case fields in experiment records. The repository has no configured linter or formatter.

## Testing

Colocate `*.test.ts` files under package `src/` directories. Keep benchmark checker tests in `tasks/<set>/checks/selftest.test.ts` and cover accepted and rejected outputs with fixtures. Run a focused suite with `pnpm exec vitest run packages/search/src/search.test.ts`. CI requires the full suite to pass and sets no numeric coverage threshold.

## Commits and Pull Requests

Use a descriptive commit subject, with a milestone or area prefix when useful, such as `M3: validate search artifacts`. In PRs, describe the change, link relevant issues or protocol sections, and report build, typecheck, and test results.

## Experiment Protocol

Keep credentials in the ignored `.env` using `.env.example` as a template. Follow `docs/g0-protocol.md` for changes to frozen experiments. Use the held-out set once after M3 hyperparameters are frozen. Live search requires recorded lead approval. Save each run’s snapshot, episode log, and report as specified in `experiments/README.md`.
