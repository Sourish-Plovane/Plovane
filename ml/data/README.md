# seed

The inputs the library and training are built from.

| File | In git? | What it is |
|---|---|---|
| `sources.json` | yes | The repositories and pinned commits the library is harvested from (GitHub, GitLab, Hugging Face; PyPI and npm packages are recorded with `via`). Change it with `python -m ml.ingest.library add/remove` |
| `queries.jsonl` | yes | Hand-written training queries, each naming its correct entry |
| `entries.jsonl` | no (generated) | The library itself; rebuild with `python -m ml.serving.setup` |
