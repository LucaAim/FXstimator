# 0008: Publish the app as one HTML file that runs in the browser

**Context.** A Streamlit app needs a Python server, so trying it meant either installing the project or deploying it to a hosting service. The goal was a link anyone can open, and a file anyone can double-click, with no server to maintain.

**Decision.** `make web` (`fxcost web`) writes `index.html`: a page that loads [stlite](https://github.com/whitphx/stlite) 1.13.0 (Streamlit on Pyodide) from a CDN and mounts the app's own files, embedded in the page as JSON: `app/`, `src/fxcost/`, `config/`, the theme and the rate snapshot from ADR 0006. GitHub Pages serves it from the root of `main`, like any static page. The app code is not forked: where DuckDB isn't available (Pyodide has no DuckDB), `read_panel` reads the Parquet file with pandas instead, and a test checks both paths return the same table. A second test fails whenever the committed `index.html` differs from a fresh build.

**Consequences.** The live app is a static file: no server, no cold starts, and the rates never leave the visitor's device. The first visit downloads Python and the libraries (10 to 30 seconds); later visits use the browser cache. stlite bundles its own Streamlit (1.65 today, against 1.68 locally), so new Streamlit features must be checked in both. Every change to the app needs `make web` before committing, which CI enforces.
