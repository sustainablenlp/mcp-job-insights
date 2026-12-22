# Repository guidance

- Keep the MCP server focused on public, permitted company pages and official APIs.
- Do not fetch Blind `/search/` routes, private feeds/channels, export login cookies or impersonate a browser in HTTP requests, or bypass access controls. Opt-in human-assisted sign-in in a temporary isolated Google Chrome or explicitly selected Chromium context is allowed only for permitted research pages: registered HTML sources offer sign-in before evidence retrieval; no automated credential handling, persistent profile, or authenticated HTML caching.
- Keep browser authentication provider-neutral: register a trusted source-specific `BrowserAuthPolicy` in each eligible HTML adapter, use the shared detector and handoff, and preserve source permission/robots checks. Never accept arbitrary browser destinations or policies from tool arguments; API and manual-only sources retain their access mechanisms.
- Select Blind and TrueUp by default, but require prior written provider permission confirmed in the first-use offline prompt or by explicit authorized permission environment settings before any provider request or cached evidence. Explicit `0` disables a source. Without confirmation return manual links or permission errors. Limit the adapter to the visible latest layoffs tracker, without tracker HTML caching, private endpoints, or claim of full history.
- In native browser-enabled research, ask the operator once per registered provider per tool call to sign in or explicitly choose public evidence only, after provider permission and robots checks but before evidence retrieval. Decline stays public-only; cancellation, timeout and failed sign-in must not silently fall back. Offline topic URL listing never prompts.
- Search Reddit only through approved, compatible official API access (explicit permission, OAuth token and honest User-Agent); otherwise return a manual search URL. Do not scrape Reddit website pages, cache Reddit post content or use browser login as API authorization.
- Fetch and honor `robots.txt`; fail closed if permission cannot be determined.
- When matching robots rules, normalize percent escapes for unreserved characters on both sides. Keep reserved escapes encoded so they cannot become path separators or rule syntax.
- Identify requests honestly, space uncached requests, cache responses for six hours, and report access blocks clearly.
- Report a successful empty search only when the response contains a recognized results layout or empty state. Classify sign-in interstitials as authentication-required (blocked if the human handoff does not complete) and unrecognized layouts as unavailable.
- Keep evidence and source URLs in results. Anonymous posts are self-selected and should not be presented as representative facts.
- Keep company classifications tied to the resolved legal entity. A ticker and a company name can share the same text, so do not summarize classifications across providers when the resolved identities differ.
- When a lookup returns ambiguous matches, provide a selector that can resolve every listed candidate, including published employer names without a legal suffix.
- Keep research logic in the importable `job_insights` library, source clients under `client/`, and the thin MCP adapter and Registry manifest under `server/`.
- The repository is owned by the `sustainablenlp` GitHub organization. Keep the MCP Registry name and OCI ownership label aligned with `io.github.sustainablenlp/mcp-job-insights`. Publish the versioned image to GHCR and its install metadata to the official MCP Registry.
- Use Python 3.12 for the virtual environment; define dependencies in `pyproject.toml` and resolve them with `uv`.
- Use four-space Python indentation and keep documentation synchronized with tool behavior.
- Run `make unit`, `make integration`, and `make e2e` for their corresponding verification scopes. `make e2e` makes live Blind requests.
