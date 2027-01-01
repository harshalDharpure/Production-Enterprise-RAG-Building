# Contributing

Open an issue for a reproducible bug or use [GitHub Discussions](https://github.com/harshalDharpure/Production-Enterprise-RAG-Building/discussions) to compare benchmark results and discuss design questions. In a pull request, explain the workload, expected behavior, and how you measured it. Use fictional data in reproductions.

```bash
python -m pip install '.[production,documents,dev]'
python -m unittest discover -s tests -v
python scripts/validate_repo.py
```

For external-model or live-cluster results, include the commit, corpus size, model and dependency versions, hardware, workload, and measured outputs. Test ACL filters, cache boundaries, and failure modes when changing retrieval. Report suspected vulnerabilities via the [security policy](SECURITY.md).

Use original code and preserve third-party license/credit. By contributing, you agree your contribution is distributed under the repository license.
