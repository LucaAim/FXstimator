# 0006: Ship a compact rate snapshot with the deployed app

**Context.** `data/` is git-ignored and Streamlit Community Cloud runs from the repository, so the deployed app would only see the 2019-2020 test fixtures.

**Decision.** `make snapshot` writes the validated Banca d'Italia series (~28k rows, a few hundred KB of Parquet) to `app/data/fx_rates_snapshot.parquet`, which is committed. The app reads `data/processed` if present, else the snapshot, else the fixtures, and says which one in the footer.

**Consequences.** The public app shows the full history without network calls at start-up. The snapshot is refreshed by re-running `make all snapshot` and committing.
