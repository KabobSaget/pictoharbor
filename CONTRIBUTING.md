# Contributing to PictoHarbor

Thanks for helping. By taking part in this project you agree to follow the
[Code of Conduct](CODE_OF_CONDUCT.md).

## Reporting bugs and ideas

Use the issue forms on GitHub (**Issues → New issue**): *Bug report* or *Feature request*.
Never include private photos, passwords or personal details; issues are public.

## Branches and pull requests

- `main` holds released code. Active work for the production upgrade goes into
  `feature/production-foundation`.
- Make a branch per change (for example `phase-3/storage` or `fix/upload-message`) and open a
  pull request into `feature/production-foundation`.
- Every pull request must pass CI (formatting, lint, type checks, tests and dependency scans).
- Add a line to [CHANGELOG.md](CHANGELOG.md) describing what changed.

## Local setup

See the README for running the app. Before you open a pull request, run:

```bash
ruff format . && ruff check . && mypy app tests && pytest -q
cd frontend && npm run lint && npm run typecheck && npm test && npm run build
```

## Database changes

Every schema change needs an Alembic migration. Follow the rules in [DATABASE.md](DATABASE.md).

## Security

- Never commit secrets, tokens, `.env` files, private keys or real user photos.
- Report security problems privately to **security@pixelpeaktools.com**, not in a public issue.
- Don't weaken authorization checks in `app/services/access.py` without tests that prove
  people still can't reach each other's photos.

## Dependencies

Dependabot opens weekly update pull requests (`.github/dependabot.yml`). Review the release
notes, let CI run, and merge when it passes.
