# Project status

## Current state

- Added a separate site-agnostic `authenticate_source` MCP tool, registered provider policies, and one-use in-memory authentication sessions on a dedicated browser worker. Existing research still automatically prompts by default; optional auth_session_id transfers the human's explicit sign-in/public-only choice to one matching call within five minutes. Added release, expiry, cancellation and provider routing tests. Offline verification: 205 unit tests and one MCP stdio integration test passed; live native validation is pending.

- Native `make run` now defaults to browser handoff, with explicit headless opt-out. MCP initialization instructions direct clients to call the source tools directly; a new offline browser diagnostic verifies the actual MCP host, and terminal stdin is rejected clearly instead of parsing blank lines. Failed first-use permission prompts are surfaced and not persisted as denials. Offline verification: 193 unit tests and 1 stdio integration test passed. Live Mac/Codex verification remains pending.

- All registered HTML evidence sources (Blind, TrueUp, MyVisaJobs, Indiana WARN) now offer sign-in before retrieval or public cache access after permission/robots checks. Choices are per provider per call; decline stays public-only and cancel/failure stops that provider without fallback. Offline topic listing never prompts.

- Added `search_reddit` via approved, compatible OAuth API access with a manual link when unconfigured, no browser scraping or post cache. Documented native and headless settings and legacy API migration. Offline verification: 183 unit tests and 1 MCP integration test passed; live authenticated provider and API access remains unverified.

- Native handoff now uses installed Google Chrome by default in fresh isolated contexts; bundled Chromium requires explicit browser-channel selection. The Make dependency validates Chrome headlessly or provisions Chromium. Live desktop sign-in is pending verification.

- Blind and TrueUp are selected by default without per-source environment setup. On a native desktop the first-use offline prompt confirms prior written permission, remembering the decision per provider for the running MCP process; explicit 0 disables access. Headless use still requires an authorized explicit setting.

- Added opt-in, local Chromium human-authentication handoff for permission-checked HTML sources registered with a provider-neutral policy (Blind, MyVisaJobs, Indiana WARN and opt-in TrueUp). All MCP tools share the browser lifecycle; official APIs and manual-only links keep their existing access rules. Browser control prompts keep MCP stdio intact; no credential handling, persistent login or authenticated caching. Provider access blocks remain fail-closed. Real sign-in needs operator validation on a local graphical desktop.

- Fixed the company profile and MyVisaJobs review findings. Cross-provider name conflicts suppress the overall type, and sign-in pages report blocked rather than unavailable.

- Added `company_profile` with SEC listing evidence and explicitly opted-in Crunchbase API access. Private Blind browsing remains manual under the repository's access rules.

- Added patch release automation after successful CI on the current `main` tip. Manually prepared versions publish as selected. The bot pushes a commit and tag together and calls the shared publisher.

- Added interactive `make release` for local version bumps and dependency lock and export updates. It prompts for a commit message and commits only the release files. Publishing starts with a matching tag on the merged commit.

- Addressed the M5 review findings. Blind recognizes the actual rendered empty topic layout. The WARN lookup supports exact published-name selection via `warn_exact_employer`.

- Completed M5. Tag `v0.1.0` points to `1454806`. GitHub Actions built both image architectures, passed the amd64 MCP stdio smoke test, and published the image to GHCR. The package is public and the official Registry entry was verified independently.
- Hardened future releases on `m5`. Both image architectures now have a stdio gate, release tags are checked against the tested digest, and Registry-only retries verify the existing public image. The checklist explains which files are public through the image.

- Addressed the M4 review findings. Blind distinguishes sign-in and unknown pages from recognized empty topics. Layoff requests honor equivalent robots rules when unreserved characters are percent-encoded.

- Implemented M4 `culture_reviews` in the library and MCP adapter on `m4`. It provides manual review sources by default and public Blind evidence only when the operator confirms permission. Each area reports access separately.
- Applied the Teamblind permission setting `JOB_INSIGHTS_BLIND_PERMISSION=1` to the shared Blind client. `get_company_topics` still builds URLs offline. The README explains status distinctions and when to call `culture_reviews` separately.
- M4 verification passed with 31 unit tests and the MCP stdio test. Live provider requests require permission and were not part of this verification.

- Adopted the cookiecutter Make interface with separate environment creation, dependency sync, offline tests, and stdio launch. CI and release share `make tests`. Tagged releases build a multi-platform OCI image, publish it to GHCR, and publish its install listing to the official MCP Registry.

- Addressed the `m3` review findings: WARN preserves legal suffixes, robots groups match the exact product token, and both sponsorship tools accept a profile selector from the current candidates.

- Added `green_card_sponsorship` alongside `visa_sponsorship` on `m3`. Both share conservative legal employer matching and explicit source statuses. Updated M1 guidance for verifying the separately configured Levels.fyi tools and interpreting compensation data.

- Implemented M3 on `m3` from merged `origin/main`. The library and MCP tool return Indiana WARN notices and recent SEC EDGAR restructuring filing leads, with manual links for Layoffs.fyi and TrueUp.
- Live Indiana verification returned two American Woodmark notices. SEC is covered by offline fixtures and requires an operator contact email for a live check.

- Implemented M2 `visa_sponsorship(company)` with a MyVisaJobs source client, filing-count parser, explicit L-1/O-1 limitation, source links, and browser fallback when automated access is disallowed or cannot be verified. PR #2 is open.
- PR #2 check failure isolated to Registry manifest description exceeding the 100-character limit; shortened the description to satisfy the validator.
- Split automated tests into `tests/unit/` and `tests/integration/`; updated make targets and README to select/document directories directly. Unit passed (13 tests) and integration passed (1 test) after adjusting the integration harness root path.
- Reorganized source clients under `client/` and the MCP adapter/manifest under `server/`. Updated package configuration, downstream paths, repository URLs, and Registry identity for `sustainablenlp`; 13 unit tests, 1 MCP integration test, and `uv build` pass.
- Final workflow review found the tagged-release Python heredoc extended into the next YAML step. Reproduced with a terminator-order check, moved `PY` before Registry validation, and verified its syntax. Fresh `make test` passed (13 unit tests, 1 integration test); Registry metadata checks passed.
- Fixed PR #1 CI setup failure: `astral-sh/setup-uv@v10` is not a resolvable Git tag; CI and release workflows now pin the published `v10.4.0` tag.

- The user confirms an M0 PR already exists; implementation and build changes are pushed to its `init` head branch.
- Added `JobInsightsAPI` as an importable library façade and reduced the MCP server entry point to a thin transport adapter.
- Added `pyproject.toml`, Python 3.12 pin, `uv.lock`, generated requirements export, Makefile/targets.mk, and unit/integration/e2e workflows.
- Verification passed: 5 offline unit tests, 1 MCP stdio integration test, and live e2e smoke against public Blind pages.
- Self-review fixes are implemented: the roadmap exercise uses only M0 tools, and topic-card company matching is a contiguous normalized token sequence that supports acronyms and fails closed if no usable token exists.
- Added regression coverage for HP, 3M, AT&T, and an unmatchable one-character company name.
- Verification passed: 9 offline unit tests, 1 MCP stdio integration test, and fresh-cache live e2e smoke against public Blind pages.
- Self-review finding addressed: the live e2e smoke check now requires non-empty post text and respects the 6,000-character cap without assuming every chosen public post has comments.
- README now documents the free Levels.fyi individual MCP setup for Claude Code, and distinguishes it from the separate employer benchmark MCP endpoint.
- Added planned M5 for packaging and publishing `mcp-job-insights` to the official MCP Registry, and documented registry-based installation as the planned end-user path while retaining local setup instructions for contributors.
- Added `update-requirements` as the shared prerequisite for documented make commands. It creates or validates the Python 3.12 venv, then synchronizes `requirements.txt` into it before running the requested task.

## Active work

- The first GHCR image and official MCP Registry listing are live.

## Next steps

1. For the next release, run `make release`, review and merge the generated commit, then push a matching `vX.Y.Z` tag after CI passes.
2. Confirm the resulting listing points to the new image tag.

## Key decisions

- Blind access is limited to public topic and post pages; `/search/`, authentication, and access-control workarounds are excluded.
- Empty search results are reported as lack of matching public evidence, never as proof that a policy does not exist.
- Automated WARN coverage covers Indiana. SEC requests require an operator contact email and a verifiable robots policy. TrueUp is an optional latest-report source with written permission and a verifiable robots policy; otherwise it and Layoffs.fyi are supplementary browser links. Live TrueUp layout/sign-in validation is pending.
- The current library API is `job_insights.JobInsightsAPI`; the MCP transport delegates to it. Source clients are in `client/`; adapter and Registry manifest are in `server/`.
- The canonical repository and MCP Registry namespace use the `sustainablenlp` organization.
