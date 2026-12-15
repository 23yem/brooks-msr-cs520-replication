# data/ (gitignored except this file)

| Path | Made by | Size | Rebuild |
|---|---|---|---|
| `raw/*.parquet` | `make download` | ~1.6 GB | from Hugging Face |
| `rq3.duckdb` | every stage | grows | `make clean-db` then rerun stages |
| `cache/github/` | S3 | ~100 MB | refetch (costs API quota) |
| `cache/llm/` | S5 | small | **costs money**; back it up, don't delete it |
| `clones/` | S3 follow-ups, S6 SZZ | several GB | `git clone --filter=blob:none` |
| `frame.parquet` | `make frame` | small | rerun S7a |
