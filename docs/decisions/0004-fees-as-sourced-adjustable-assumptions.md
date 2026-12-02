# 0004: Fees are sourced, adjustable assumptions

**Context.** Reference-rate data says nothing about what providers charge. Remembered numbers go stale and can't be checked; a tool that hides its fee assumptions isn't credible.

**Decision.** Every default lives in `config/providers.yaml` with `source_url`, `accessed_on` and a `source_note` quoting the fee page. Defaults that could not be read from an official page are kept as `verified: false` placeholders, labelled "Unverified" everywhere. Users can change any fee (app sidebar, `--fees`, `--set`); results built on changed fees are labelled "Adjusted" and show the sourced default next to the new value.

**Consequences.** A sourced default, a placeholder and a user's guess never look the same. Fees must be re-checked periodically; the access date is shown next to every default.
