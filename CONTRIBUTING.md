# Contributing

Issues and pull requests are welcome. Explain the workload, expected behavior and how you measured it. Keep customer data and secrets out of issues. Prefer small changes with tests.

```bash
python -m pip install '.[production,documents,dev]'
python -m unittest discover -s tests -v
python scripts/validate_repo.py
```

External-model or live-cluster claims need reproducible configuration and measurements. Test ACL/filter/cache boundaries and failure modes when changing retrieval. Keep demo, simulated tests and live results distinct. For security issues follow SECURITY.md rather than publishing sensitive details.

Use original code and preserve third-party license/credit. By contributing, you agree your contribution is distributed under the repository license.
