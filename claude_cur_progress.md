# Current progress

## Progress

- Added a site-agnostic authentication broker with trusted source registrations, short-lived one-use session handles, an explicit closure tool, and one thread-affine Playwright worker. Native research still auto-prompts without an explicit session ID. Offline/offsite access restrictions remain unchanged.

- Clarified native MCP launch vs manual terminal usage; native Make launches default to browser handoff and the headless image remains noninteractive. Added MCP initialization instructions, offline local browser diagnostics, and explicit source errors for failed permission prompts. Updated tests and README; actual local graphical desktop verification remains pending.

- Extended sign-in-first to all registered HTML adapters, including TrueUp and MyVisaJobs, before public evidence/cache and after permission/robots. Per-provider decisions are scoped to each tool invocation. Added the approved-API `search_reddit` tool with manual fallback, tests and README guidance. Live authentication/API verification remains pending.

- Addressed review findings for company identity collisions and MyVisaJobs sign-in interstitials.

- Added company profiles to the library and MCP, with source coverage and optional Crunchbase credentials. Updated the README's post-M5 section.

- Added releases after successful `main` CI. The bot selects a patch only when the version is already released and reuses the tag-based publisher.

- Added local release preparation through `make release`. It prompts for a patch, minor, or major bump, updates the matching versions, refreshes resolved requirements, and asks for a message before committing only the release files. Publication remains a separate tag push after CI passes.

- Fixed genuine empty Blind topics and added exact published-name WARN selection, including suffixless employers.

- Completed M5 on `m5`. Tagged `v0.1.0`, made the GHCR package public after the tested image was pushed, and verified the official MCP Registry entry resolves to the expected stdio image.
- Added release digest checks for existing GHCR tags and Registry-only retries, plus a stdio smoke test for each published architecture.

- Reproduced and fixed the M4 review findings with offline fixtures for Blind interstitials and robots percent-escape matching.

- Implemented M4 culture, work-life balance, benefits, and red-flag evidence. Glassdoor, Fishbowl, Comparably, Indeed, and Reddit are browser sources. All Blind fetches use the shared `JOB_INSIGHTS_BLIND_PERMISSION=1` gate, and topic links can be built offline without permission.
- Verified M4 default browser results over stdio and tested successful, empty, and blocked Blind topics with offline fixtures.

- Aligned Python setup and CI with the cookiecutter skill. Kept uv, switched release artifacts to OCI images on GHCR, added `make run` and `make tests`, and retained the earlier command aliases.

- Fixed the three `m3` review findings with regressions for WARN legal entity collisions, robots wildcard precedence, and duplicate sponsorship employer names.

- Confirmed the M1 and M2 design. M1 uses a separately configured Levels.fyi server. The shared Sponsorship module exposes both MCP tools, preserves the combined filing fields for visa callers, and reports ambiguous employer candidates and source access status.

- Implemented M3 layoff history in `job_insights` and the MCP adapter on `m3`, with public Indiana WARN notices, recent SEC Item 2.05 filing leads, and browser links for Layoffs.fyi and TrueUp.

- On branch `m2`, implemented M2 MyVisaJobs employer filing evidence through `visa_sponsorship(company)`, including robots fail-closed handling, caching/spacing, provenance, browser fallback, and offline test coverage. PR #2 is open; 13 unit tests and 1 MCP stdio integration test pass.
- Diagnosed PR #2 CI failure: MCP Registry validation enforces a 100-character manifest description limit. Shortened it and pushed the fix.
- Separated test files into `tests/unit/` and `tests/integration/`; changed the corresponding make targets to run those paths directly and documented the layout. Unit passed (13 tests) and integration passed (1 test); adjusted the integration harness repository-root path to match the new nesting.
- Moved source clients into `client/`, the MCP adapter and Registry manifest into `server/`, and updated repository links and Registry identity to `sustainablenlp`. Verification passed: unit, integration, and `uv build`.
- Fixed the release workflow's misplaced Python heredoc terminator; a diagnostic check failed before the fix and passed after it. Fresh `make test` passed (13 unit tests, 1 integration test); embedded Python and Registry metadata checks passed.
- Diagnosed PR #1 CI setup failure as invalid `astral-sh/setup-uv@v10` ref; updated CI and release workflows to published `v10.4.0`.

- Onboarded to the README roadmap and confirmed the `init` branch is at the same initial commit as `main`.
- Implemented M0: public Blind topic-page client, robots.txt checks, honest User-Agent, 1.5-second spacing, six-hour disk cache, and five MCP tools.
- Live-verified the five tools over stdio, including source post comments and a three-area deep dive.
- Updated roadmap status to avoid presenting M2–M4 as implemented in this checkout; independent review found and fixed redirect-policy and documentation issues.
- Committed M0 as `e7927a9` and pushed `init`; corrected the final roadmap sequence after review.
- Added final status commit `67e7e40` and pushed while the repository was under its former owner; the repository has since transferred to `sustainablenlp`.
- User clarified that a PR already exists. This turn adds the library/MCP boundary and Make/uv workflow to the existing branch; no new PR is needed.
- Implemented `JobInsightsAPI` in `job_insights/`, kept the MCP server entry point as a thin adapter, and added `DESIGN.md`.
- Added Python 3.12 uv project metadata and lock, exported requirements, Make targets, and offline unit/integration tests.
- Verification: 5 unit tests and 1 MCP stdio integration test pass; fresh-cache live e2e passes against Blind.
- Added GitHub Actions CI for unit and integration checks plus tagged GHCR image and MCP Registry publication.
- Addressed the self-review finding in `test_client.py`: e2e now requires non-empty post text and applies the size cap without requiring a comment label on the selected post.
- Commit `9ce9559` pushed to `origin/init`; it updates the existing PR head. Working tree is clean.

## Design decisions

- Follow the README's public-only, no-login, no-evasion access policy.
- Keep the agent responsible for synthesizing evidence; tools return source-linked posts and limitations.
- Use TrueUp and Layoffs.fyi as supplementary browser sources. Keep filing dates distinct from scheduled effective dates and leave undisclosed headcounts empty.

## TODOs

- Commit and push the self-review fixes to `init` so they appear in the existing PR.

## Thoughts and insights

- `README.md` is currently modified before implementation; preserve its roadmap content when updating it.

- Added a shared, opt-in Playwright authentication handoff for registered HTML sources (Blind, MyVisaJobs and Indiana WARN) with reusable provider policies and shared HTTP transport integration, preserving source permission and robots checks, prompt in an isolated browser window, offline same-page snapshot and normal source parsing. Each MCP research call owns its temporary browser; other access failures remain blocked. Updated Make launch prerequisites, lock/export and docs. Live desktop sign-in is pending operator validation.

- Added a permission-gated TrueUp latest layoff tracker adapter to the existing shared browser handoff and `layoff_history`. Without written provider authorization and operator opt-in it remains a manual link. Synthetic tests cover report parsing, SSO/401/login barriers, access denials, and cancellation. Live page-layout/sign-in verification remains pending.

- Removed per-provider environment setup for native desktop operators: Blind and TrueUp default to selected, with an offline per-provider first-use authorization prompt and process-local decisions. Explicit 0 disables and explicit 1 remains an authorization attestation.

- Changed the native handoff to installed Google Chrome by default and kept bundled Chromium as an explicit channel. No existing Chrome profile is attached; generic error and successful public-page behavior are unchanged.

- Blind research now prefers authenticated browser access. Each tool-call scope asks for sign-in vs public-only after permission and robots checks, before evidence retrieval/cache reads. Decline suppresses later sign-in prompts; cancel or failure does not fall back. Other sources retain sign-in-on-demand.
