# Project status

## Current state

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
- Expanded M5 in README with Registry identity and PyPI ownership marker, versioned PyPI release, `server/server.json` packaging/validation, `mcp-publisher` publishing, and Registry verification/install-guide updates.
- Added GitHub Actions CI for unit/integration checks on pushes and pull requests, plus a version-checked tagged release pipeline for PyPI Trusted Publishing and MCP Registry OIDC publication. Added the registry listing draft at `server/server.json`. External setup remains: configure PyPI Trusted Publishing and confirm the package name is available.
- Release preparation checks now also ensure `server/server.json` references the pyproject PyPI name and that the README's `mcp-name` marker matches the Registry identity.

## Active work

- CI workflows and the Registry manifest draft are implemented; first package/Registry publication is still pending external account configuration.

## Next steps

1. Configure PyPI Trusted Publishing for `sustainablenlp/mcp-job-insights` with workflow `.github/workflows/release.yml` and environment `pypi`.
2. Confirm the PyPI distribution name `job-insights` is available/owned, then publish a version-matched `vX.Y.Z` tag after CI is green.

## Key decisions

- Blind access is limited to public topic and post pages; `/search/`, authentication, and access-control workarounds are excluded.
- Empty search results are reported as lack of matching public evidence, never as proof that a policy does not exist.
- Automated WARN coverage covers Indiana. SEC requests require an operator contact email and a verifiable robots policy. TrueUp and Layoffs.fyi are supplementary browser sources. M4 remains planned.
- The current library API is `job_insights.JobInsightsAPI`; the MCP transport delegates to it. Source clients are in `client/`; adapter and Registry manifest are in `server/`.
- The canonical repository and MCP Registry namespace use the `sustainablenlp` organization.
