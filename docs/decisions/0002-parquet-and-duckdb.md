# 0002: Parquet for storage, DuckDB for queries

**Context.** The full panel is ~60k rows (4 currencies x ~7,000 fixings x 2 sources). CSV would lose types (dates, timezone-aware timestamps) and be slower to read; a database server would be overkill.

**Decision.** `raw/` keeps exactly what the APIs returned (JSON/CSV). Everything after that is Parquet written with `pyarrow` (zstd), read with DuckDB (`read_parquet`) so filters run in SQL without loading what isn't needed.

**Consequences.** Typed, compact files with deterministic bytes for the same input, which makes the idempotency test (build twice, same SHA-256) possible. No CSV past `raw/`.
