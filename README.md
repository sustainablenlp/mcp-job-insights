# mcp-job-insights — company research from an agent harness

[![MCP Job Insights MCP server](https://mcprush.com/badge/mcp-job-insights/card.svg?theme=light)](https://mcprush.com/to/mcp-job-insights?ref=badge)

Research an employer before you apply or accept an offer. **MCP Job Insights**
gives Claude Code, Codex, Cursor, and other MCP clients tools to find visa
sponsorship filings, layoff records, company profiles, and workplace evidence
with links back to the sources, plus curated startup and hiring discovery
references. Add the separate Levels.fyi MCP server for
compensation research.

## Installation

Choose the deployment that matches where your MCP client runs.

| Installation | Transport | Interactive browser handoff |
|---|---|---|
| Native local checkout | stdio via `make run` | Yes, on your graphical desktop; no per-provider environment setup. |
| Published remote package (MCP Registry / GHCR) | stdio via Docker on the agent host | No, headless; use manual source links for sign-in barriers. |

The project provides a published installable package, not a hosted HTTP MCP
endpoint. Both modes enforce provider permission and robots checks.

<details open>
<summary>Local MCP installation — native desktop (recommended for authentication)</summary>

Use this setup on the laptop or desktop where you can personally interact
with Google Chrome. It requires GitHub repository access, Python 3.12, `uv`,
Make, and locally installed Google Chrome (the stable desktop browser). The repository is private, so obtain an authorized checkout first.

```bash
git clone https://github.com/sustainablenlp/mcp-job-insights.git
cd mcp-job-insights
make setup
```

Register the Make-based stdio command in your MCP client instead of starting
the server in a separate terminal. Replace the example path with the actual
absolute path to your checkout. Ensure the client can find `make`, `uv`,
and Python 3.12 on its PATH (or use the full executable path/Make overrides).
Native `make run` enables browser authentication by default and checks installed
Google Chrome headlessly before starting the MCP server. Set
`JOB_INSIGHTS_BROWSER_AUTH=0` explicitly for a headless Make launch.
The Docker image and direct Python/installed executable remain noninteractive
unless explicitly configured. The actual permission/sign-in
windows use installed Chrome, not Playwright's bundled test Chromium.
No browser installer modifies your system Chrome or opens your existing
signed-in profile. If you prefer bundled Chromium, explicitly set
`JOB_INSIGHTS_BROWSER_CHANNEL=chromium`; the Make dependency then installs it.

**No per-provider permission environment variables are needed on a native
desktop.** Blind and TrueUp are selected by default. The first requested use
of each opens an offline prompt to confirm prior written provider permission.
Choose **I have permission** only if authorized, or **Skip source**. The
decision is remembered for the running MCP server process. On each registered
HTML source's evidence-retrieval call (Blind, TrueUp, MyVisaJobs, Indiana WARN),
after permission and robots checks, Chrome offers **Sign in** or
**Use public evidence only** before any evidence fetch or cache read.
Accepting opens the actual source page for human login; declining keeps
that provider public-only for the call. See [human-assisted authentication](#human-assisted-authentication-local-desktop).

### Codex

In `~/.codex/config.toml`, add or replace the server entry. Use the **absolute
path to the native checkout on your Mac**, not a Docker command or cloud browser
tool. The checkout must include these changes (check your branch and pull
the latest commit, or use the merged release).

```toml
[mcp_servers.job-insights]
command = "make"
args = ["--no-print-directory", "-C", "/absolute/path/to/mcp-job-insights", "run"]
env = { JOB_INSIGHTS_BROWSER_AUTH = "1" }
tool_timeout_sec = 420
```

Alternatively register the same launch command from the CLI; set the longer
tool timeout in the resulting configuration if needed. If an entry with the
same name already exists, edit it rather than adding a duplicate:

```bash
codex mcp add job-insights -- make --no-print-directory -C /absolute/path/to/mcp-job-insights JOB_INSIGHTS_BROWSER_AUTH=1 run
codex mcp list
```

**Verify the registration before starting a new Codex session.** Run
`codex mcp get job-insights` or inspect the effective configuration.
The command should be `make`, not `docker`, and the checkout path should be
the one containing the current PR/release. Restart Codex after changes;
`/mcp` in an interactive session can show connected tools.

Use Codex normally: ask for company research, without requesting a browser
or sign-in separately. The MCP server's initialization instructions and tool
descriptions direct the agent to call the evidence tools directly and wait for
the automatic local Chrome prompt. The MCP server cannot show a prompt if
the agent never invokes an evidence tool.

### Claude Code

```bash
claude mcp add --scope user --transport stdio job-insights -- make --no-print-directory -C /absolute/path/to/mcp-job-insights JOB_INSIGHTS_BROWSER_AUTH=1 run
claude mcp list
```

Or merge the JSON entry below into your MCP configuration.

### Cursor, Gemini CLI, and Claude Code (JSON)

Merge the entry into `mcpServers` in `~/.cursor/mcp.json`, Gemini CLI's
`~/.gemini/settings.json`, or Claude Code's user/project MCP configuration.

```json
{
  "mcpServers": {
    "job-insights": {
      "command": "make",
      "args": ["--no-print-directory", "-C", "/absolute/path/to/mcp-job-insights", "run"],
      "env": { "JOB_INSIGHTS_BROWSER_AUTH": "1" }
    }
  }
}
```

### VS Code

Merge the entry into `servers` in `.vscode/mcp.json` or your user MCP
configuration.

```json
{
  "servers": {
    "job-insights": {
      "type": "stdio",
      "command": "make",
      "args": ["--no-print-directory", "-C", "/absolute/path/to/mcp-job-insights", "run"],
      "env": { "JOB_INSIGHTS_BROWSER_AUTH": "1" }
    }
  }
}
```

For another stdio client use the same command, arguments, and environment.
Configure its tool timeout to allow up to 120 seconds each for the first-use
permission prompt, access-choice prompt, and sign-in per provider, plus research
latency (420 seconds is recommended). Restart the MCP client/server after editing
the configuration. If the Docker installation is already configured under
`job-insights`, replace that entry rather than registering a duplicate.

**Optional settings** (set in the MCP server environment, not in chat):

| Setting | Native desktop default / purpose |
|---|---|
| `JOB_INSIGHTS_BROWSER_AUTH` | Native `make run` defaults to `1`; set `0` for noninteractive use. Direct executable/Docker default to noninteractive. |
| `JOB_INSIGHTS_BROWSER_CHANNEL` | Defaults to `chrome` (installed Google Chrome); explicitly choose `chromium` for bundled Playwright Chromium. |
| `JOB_INSIGHTS_BLIND_PERMISSION` | Leave unset for first-use confirmation; `0` disables; explicit `1` attests prior written permission. |
| `JOB_INSIGHTS_TRUEUP_PERMISSION` | Leave unset for first-use confirmation; `0` disables; explicit `1` attests prior written permission. |
| `JOB_INSIGHTS_SEC_CONTACT_EMAIL` | Optional for startup; required for SEC EDGAR evidence. Use your real contact email. |
| `JOB_INSIGHTS_CRUNCHBASE_API_KEY` | Only needed for an authorized Crunchbase API lookup. |
| `JOB_INSIGHTS_REDDIT_PERMISSION` | Set to `1` only with Reddit approval for this API use. |
| `JOB_INSIGHTS_REDDIT_ACCESS_TOKEN` | Approved compatible Reddit OAuth access token with read scope. |
| `JOB_INSIGHTS_REDDIT_USER_AGENT` | Honest Reddit-compliant app identifier. See [Reddit search](#reddit-search). |

**Alternative executable installation:** if you prefer an installed
`job-insights` command rather than Make launching the server, install from
the checkout with `uv tool install --python 3.12 --editable .`. Run
`make install-browser` once from the checkout under the same OS account
to validate the selected browser; register `job-insights` with no arguments and
`JOB_INSIGHTS_BROWSER_AUTH=1` in its environment. The Make launch above
is preferred because its dependencies are automatic.

</details>

<details>
<summary>Remote/package installation — MCP Registry and GHCR (headless)</summary>

Find `io.github.sustainablenlp/mcp-job-insights` in the
[official MCP Registry](https://registry.modelcontextprotocol.io/?q=mcp-job-insights).
The listing provides a versioned GHCR image; no source checkout or Python
installation is needed. Start Docker **on the machine where the MCP client
runs** (your laptop, a remote development machine, or a headless agent host).
The client launches the image over stdio, not through an HTTP endpoint.
This project does not currently publish a remotely hosted MCP URL.
The Registry search/listing URL is for discovery, not an MCP server endpoint.

Pull the published release if you want to install it before registration:

```bash
docker pull ghcr.io/sustainablenlp/mcp-job-insights:0.1.5
```

To pin another release, replace the image tag in the examples with a published
version from the listing. New source-checkout changes become available to
package users after the release workflow publishes them; use a release that
includes the authentication and permission changes described here.

**Headless limitation:** the published image does not include a graphical
browser runtime. Do not enable `JOB_INSIGHTS_BROWSER_AUTH` in Docker or expect
a browser on your laptop to open from a remote/headless MCP host. For interactive
permission confirmation and SSO, use the native desktop installation instead.
Headless Blind and TrueUp lookups require authorized explicit permission
settings (see below), and genuine sign-in barriers return a source error or
manual link rather than opening a browser.

### Codex

Register the image's stdio command with the Codex CLI. Run `codex mcp list`
to verify the configuration, or use `/mcp` in an interactive session to check
that the server loaded. The Registry search URL is a discovery page, so copy
the launch command from the listing instead of passing the page to `--url`.

```bash
codex mcp add job-insights -- docker run --rm -i ghcr.io/sustainablenlp/mcp-job-insights:0.1.5
codex mcp list
```

[Codex MCP documentation](https://developers.openai.com/codex/mcp)

### Claude Code

Add the server at user scope, then verify it with `claude mcp list` or
`/mcp` in a Claude Code session:

```bash
claude mcp add --scope user --transport stdio job-insights -- docker run --rm -i ghcr.io/sustainablenlp/mcp-job-insights:0.1.5
claude mcp list
```

[Claude Code MCP documentation](https://code.claude.com/docs/en/mcp)

### Cursor and Gemini CLI

Merge this entry into `mcpServers` in `~/.cursor/mcp.json` (or
`.cursor/mcp.json` for one Cursor project). For Gemini CLI, use
`~/.gemini/settings.json` (or a project's `.gemini/settings.json`).

```json
{
  "mcpServers": {
    "job-insights": {
      "command": "docker",
      "args": ["run", "--rm", "-i", "ghcr.io/sustainablenlp/mcp-job-insights:0.1.5"]
    }
  }
}
```

Check the server in Cursor's MCP settings or run `gemini mcp list`.
[Cursor MCP guide](https://cursor.com/docs/context/mcp) ·
[Gemini CLI MCP documentation](https://geminicli.com/docs/tools/mcp-server/)

### VS Code

Add this entry under `servers` in `.vscode/mcp.json` or open
**MCP: Open User Configuration** for a user-level setup. Start the server
with **MCP: List Servers**.

```json
{
  "servers": {
    "job-insights": {
      "type": "stdio",
      "command": "docker",
      "args": ["run", "--rm", "-i", "ghcr.io/sustainablenlp/mcp-job-insights:0.1.5"]
    }
  }
}
```

[VS Code MCP configuration reference](https://code.visualstudio.com/docs/agents/reference/mcp-configuration)

### Other stdio clients and optional settings

Use `docker` as the command and `run --rm -i ghcr.io/sustainablenlp/mcp-job-insights:0.1.5`
as its arguments. Keep `-i` so the agent can communicate with the server over stdin.

Blind and TrueUp are selected by default, but the headless image cannot ask
for authorization. Without confirmed permission both remain manual sources.
If you have prior written provider permission, set the corresponding value
to `1` **on the MCP client host**. Explicit `0` disables that source.
Pass values into Docker using `-e NAME` before the image name. SEC EDGAR
also needs `JOB_INSIGHTS_SEC_CONTACT_EMAIL`; Crunchbase needs
`JOB_INSIGHTS_CRUNCHBASE_API_KEY` only for its opt-in API lookup. For approved
Reddit API access, forward `-e JOB_INSIGHTS_REDDIT_PERMISSION`,
`-e JOB_INSIGHTS_REDDIT_ACCESS_TOKEN`, and `-e JOB_INSIGHTS_REDDIT_USER_AGENT`
the same way, using the MCP host environment. See [Reddit search](#reddit-search).

For example, an authorized headless Codex installation can use the following
entry in `~/.codex/config.toml` on the agent host. **Include only the
provider permission values for which you have prior written authorization**;
leave them out if not authorized. Replace the SEC contact email with your
own, or omit it and its corresponding Docker flag if SEC lookup is not needed.

```toml
[mcp_servers.job-insights]
command = "docker"
args = ["run", "--rm", "-i", "-e", "JOB_INSIGHTS_BLIND_PERMISSION", "-e", "JOB_INSIGHTS_TRUEUP_PERMISSION", "-e", "JOB_INSIGHTS_SEC_CONTACT_EMAIL", "ghcr.io/sustainablenlp/mcp-job-insights:0.1.5"]
env = { JOB_INSIGHTS_BLIND_PERMISSION = "1", JOB_INSIGHTS_TRUEUP_PERMISSION = "1", JOB_INSIGHTS_SEC_CONTACT_EMAIL = "your-real-contact@example.com" }
tool_timeout_sec = 420
```

For Claude Code, Cursor, Gemini CLI, VS Code, and other stdio clients, use the
same Docker arguments and corresponding server environment values in their
configuration. Remove both the `-e NAME` argument pair and the environment
value for a setting you do not need. Do not forward credentials in agent chat
or commit API keys to a project configuration file. Restart the MCP server
after changing its environment. If a source requires sign-in, use the native
desktop MCP installation or the returned manual link.

</details>

## Try it in your coding agent

Use job-insights tools to answer questions like:

- What are Microsoft employees’ reactions to the Voluntary Exit Offer?
- Do a full deep dive on Stripe: immigration sponsorship, H-1B, layoffs,
  culture, comp, benefits, remote policy, WLB, and any red flags.
- Does Databricks sponsor H-1B? How much?
- What does a senior engineer make at Google, base vs stock vs bonus?
- Any layoffs at Meta in the last year? Rumors for next quarter?
- Find startup and AI/ML hiring leads using `job_discovery_sources`; verify open roles on employer career pages and research the companies with the other tools.
- Search Reddit for recent employee experiences at a company, using `search_reddit` alongside Blind and other sources.

## Server details

**Title:** MCP Job Insights

**Registry name:** `io.github.sustainablenlp/mcp-job-insights`

**Short description:** Research companies using Blind discussions, visa filing evidence, and public layoff records.

**Detailed description:** MCP Job Insights gives an agent a focused set of
tools for researching companies across ten workplace areas: immigration
sponsorship, work authorization, layoffs, culture, company type, compensation,
benefits, location and remote work, work-life balance, and red flags. Ask a
natural-language question with `research_company`, explore selected or all
areas with `deep_dive_company`, search one topic with `search_blind`, and open
a public thread with `read_blind_post`. Results include source URLs and
evidence for the agent to synthesize.

The implemented sources are Blind's public company topic and post pages and
MyVisaJobs public employer filing search, Indiana WARN notices, and recent SEC
EDGAR restructuring filings, and opt-in TrueUp latest layoff reports. The server never enters credentials or uses Blind's
`/search/` endpoint. Fetching Blind evidence requires operator permission
from Teamblind. The native Google Chrome handoff offers sign-in first for
all registered, permitted HTML research sources (Blind, MyVisaJobs, Indiana WARN
and TrueUp). `search_reddit` adds an approved compatible Reddit API search,
while `culture_reviews` provides manual review sources by default.
`job_discovery_sources` lists curated hiring and startup discovery references
for manual review in both local and Registry installations.
Levels.fyi is a separate MCP server that can be registered alongside this one.

**Install metadata:** The release uses the GHCR image
`ghcr.io/sustainablenlp/mcp-job-insights:0.1.5` and stdio transport. The
image includes Python 3.12 and runs on Linux amd64 or arm64. No API key is
needed for local startup.

| Tool | Source | What it does |
|---|---|---|
| `authenticate_source(provider=None, company=None)` | Registered HTML providers | List registered sources or prepare a human sign-in/public-only session for one subsequent research tool. |
| `release_auth_session(auth_session_id)` | Local MCP runtime | Revoke an unused authentication session. |
| `check_browser_handoff(interactive=False)` | Local MCP runtime | Diagnose whether local browser handoff is configured; optional offline headed prompt test. |
| `search_blind(company, topic, limit)` | Blind (public pages) | **M0 implemented.** One topic for one company. Topics cover all 10 areas below. |
| `job_discovery_sources()` | Curated LinkedIn references | List user-selected startup and hiring leads with exact links and access limitations; no automated retrieval. |
| `search_reddit(query, limit=10, subreddit=None, sort="relevance")` | Approved Reddit API or manual link | Search public posts by keyword, optionally within a subreddit. Returns source links and bounded excerpts, or explicit access status. |
| `get_company_topics(company)` | Blind | **M0 implemented.** Builds candidate topic URLs offline, without verifying that the pages exist. |
| `read_blind_post(url)` | Blind | **M0 implemented.** Full text (capped ~6,000 chars) of one public Blind post, comments included. |
| `research_company(company, question, max_posts)` | Blind | **M0 implemented.** Expands a question into the right Blind topics, fetches those topic pages, ranks threads against the question, returns the top threads with sources. The *agent* synthesizes the answer — the tool returns evidence, not a verdict. |
| `company_profile(company, include_crunchbase=False)` | SEC EDGAR, optional Crunchbase API | Returns company type evidence with source links. |
| `deep_dive_company(company, areas, max_posts_per_area)` | Blind | **M0 implemented.** The full 10-area checklist in one call. Pass `areas` to run a subset. |
| `visa_sponsorship(company)` | MyVisaJobs public employer search | **M2 implemented.** H-1B LCA and green-card LC filing counts with source links, limitations, and a browser fallback. |
| `green_card_sponsorship(company)` | MyVisaJobs public employer search | **M2 implemented.** Employer labor certification filing evidence, with source links and a browser fallback. |
| `layoff_history(company)` | Indiana WARN / SEC EDGAR / optional TrueUp, with tracker links | **M3 implemented with limited coverage.** Dated notice records, restructuring filing leads and recent tracker reports, with headcounts where reported. |
| `culture_reviews(company, max_posts_per_area)` | Blind with permission, plus browser links | **M4 implemented.** Culture, work-life balance, benefits, and red flags with per-source access status. |

Compensation also comes from a **separate, first-party MCP server**:
**Levels.fyi** (`https://mcp.levels.fyi/`). Its free individual server provides
pay and job tools and can be registered alongside this server; it is not part
of `job-insights`. Levels.fyi also offers a separate employer compensation
benchmark MCP at `https://mcp.levels.fyi/comp-benchmark`, with additional
benchmarking tools and paid-plan access. See Milestone M1 below.

## Design principle: two interfaces, one implementation

The project exposes the same research behavior through two separate
interfaces: public MCP tools for agents and an internal, importable Python
library API for downstream code. The library owns source clients and research
orchestration; source clients live in `client/`, while `server/server.py` is
the thin FastMCP adapter and `server/server.json` is the Registry manifest.
This keeps business logic independent of the transport and avoids maintaining
separate agent and library implementations. See [DESIGN.md](DESIGN.md) for the
boundary and current API.

Downstream Python callers use the same API without starting an MCP session:

```python
from job_insights import JobInsightsAPI

insights = JobInsightsAPI()
evidence = insights.research_company("Tekion Corp", "culture and WLB")
```

## The 10 research areas (deep dive checklist)

1. **Immigration sponsorship** — EB-1 / EB-2 / EB-3, PERM, I-140, I-485
2. **Work-authorization sponsorship** — H-1B, L-1, O-1
3. **Layoffs** — history (recent years/months) + rumors for upcoming months
4. **Working culture**
5. **Company type** — public / FAANG / private / early-stage / growth-stage startup
6. **Compensation** — sign-on, base, bonus, RSU/equity, refreshers, other incentives
7. **Insurance & benefits** — health insurance (copay, coinsurance, premium per paycheck, max out-of-pocket), HSA/FSA, dental, vision, life, disability, pet, voluntary benefits, commuter, ergonomic reimbursement, wellness
8. **Location / hybrid / fully remote**
9. **Work-life balance**
10. **Red flags** — management style, PIP, gaslighting, micromanagement, etc.

## Which source answers which area

| Area | Best source | Why |
|---|---|---|
| 1. Immigration sponsorship | `green_card_sponsorship` (MyVisaJobs) | Employer labor certification filing counts. Blind threads can add anecdotes about timelines. |
| 2. Work authorization | `visa_sponsorship` for H-1B; Blind `work-authorization` topic for L-1/O-1 | No public database exists for L-1/O-1 — anecdotes are the only source, and the tool says so. |
| 3. Layoffs | `layoff_history` (M3) | Dated, sourced events beat rumors. Rumors stay on Blind, labelled as rumors. |
| 4. Culture | `culture_reviews` (M4) | Public Blind discussions with permission and links to rated reviews for manual lookup. |
| 5. Company type | `company_profile` | SEC EDGAR provides listing evidence. The optional Crunchbase API provides company records. |
| 6. Compensation | **Levels.fyi MCP** (M1) | Verified offer data, base/stock/bonus split by level. Blind offer threads are the backup. Published pay bands: payband-mcp. |
| 7. Benefits | Thin everywhere | No aggregator exists for premium/copay/OOP-max detail — it lives in offer letters and HR docs. Glassdoor benefits text is the best available; expect little and say so. |
| 8. Location / remote | Blind `location-remote` + careers pages | RTO/hybrid threads are frequent and dated on Blind. |
| 9. Work-life balance | Blind `work-life-balance` + `culture_reviews` (M4) | Team-specific — say which team, when the thread says so. |
| 10. Red flags | Blind `red-flags` + `culture_reviews` (M4) | Most biased area: angry ex-employees post most. Present both sides when a thread is contested. |

## Milestones (ranked, in order)

### M0 — Blind core ✅ IMPLEMENTED
The original build: five Blind tools, a 10-area taxonomy, and
`deep_dive_company`. The client reads public company topic pages only and
filters posts locally. It honors `robots.txt`, uses an identified User-Agent,
spaces uncached requests by 1.5 seconds, caches pages for six hours, and
fails clearly on access blocks. It only parses `<article>` posts, excluding
the global trending sidebar; topic pages that return unrelated content are
filtered by topic keywords. The stdio smoke client exercises all five tools.

### M1 — Compensation via Levels.fyi MCP ✅ DONE (2026-11-26)
No code — Levels.fyi ships a first-party MCP server. The free individual
server provides compensation and job tools; a free sign-in adds more company
data and a higher rate limit. The separate employer Compensation Data MCP
provides advanced benchmarking tools, including percentiles, company
comparisons and pay ladders, and requires employer access. Register the
individual server alongside this one using the Claude Code command below.
Check that your agent harness lists the Levels.fyi server and try a
compensation lookup after setup. For a company-specific estimate, confirm the
role, level, and location. Explain when a benchmark covers a broader group
and show base pay, bonus, and equity separately when the source provides them.
If Levels.fyi is unavailable, say so and treat any Blind offers as anecdotes.

### M2 — Sponsorship via MyVisaJobs ✅ IMPLEMENTED
`visa_sponsorship(company)` returns MyVisaJobs public employer search evidence
for H-1B Labor Condition Applications (LCAs) and green-card Labor
Certifications (LCs), with employer profile and search source URLs. Counts are
filing history, not headcounts, approvals, or a promise that a specific role
will be sponsored; LCA totals may include transfers, renewals, amendments, and
worksite changes. L-1/O-1 have no comparable public employer filing database in
this tool. If MyVisaJobs blocks access, its robots policy cannot be verified,
or its page layout is unrecognized, the result reports that clearly and
includes a browser-search fallback. No access-control workaround is attempted.

`green_card_sponsorship(company)` uses the same lookup and returns only
green-card labor certification evidence. Those filings do not establish
preference category, I-140 petitions, I-485 adjustments, or approvals.

Use the exact legal employer name for either tool. When the search returns
candidates but cannot identify one exact match, it lists their names and
profile links. Call the same tool again with the original `company` and the
chosen candidate's `source_url` as `employer_profile_url`. Counts stay with the matched
entity and the filing period is unknown when the result does not identify
one. The status distinguishes a recognized no-match response, a block
(including a sign-in page), and an unavailable result (including an
unrecognized page). Each includes the manual search link.

### M3 — Layoff evidence from WARN and EDGAR ✅ IMPLEMENTED
`layoff_history(company)` returns dated records, their source URLs, and the
coverage and access status of each source.

- [Indiana WARN notices](https://www.in.gov/dwd/warn-notices/current-warn-notices/)
  provide affected worker counts where reported. Search with the full legal
  employer name used on the notice, including its suffix. When a shorter name
  matches multiple legal entities, retry with the employer name as published
  and `warn_exact_employer=true`. This also selects names without a legal suffix.
  Automated WARN coverage is limited to Indiana.
- [SEC EDGAR](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)
  provides recent 8-K and 8-K/A Item 2.05 filing leads for an exact issuer name,
  ticker, or explicit identifier such as `CIK: 0000320193`. Set
  `JOB_INSIGHTS_SEC_CONTACT_EMAIL` in the server environment to identify requests
  under the [SEC fair access policy](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data).
  The returned date is the filing date. Review the filing to confirm whether
  it concerns layoffs and whether it discloses a headcount.
- [TrueUp](https://www.trueup.io/layoffs) supplies supplementary recent tech
  layoff reports from its visible Latest layoffs section. The source is selected
  by default, but [TrueUp's terms](https://trueup.io/terms) restrict automated
  access and collection. Confirm prior written authorization at first use in
  the local offline permission prompt (or explicitly set
  `JOB_INSIGHTS_TRUEUP_PERMISSION=1` only if authorized). Without confirmed
  permission TrueUp remains a manual link. Robots policy must also allow the request. With browser authentication enabled,
  sign-in or public-only access is offered before reading the tracker, even if it is public.
  Matching is by published company name (case/whitespace normalized);
  dates are reported dates, not confirmed effective dates, and counts may be
  undisclosed. Employee-reported entries are identified. Only recognized
  visible dated entries are parsed; no full-history export, private/profile
  access, pagination, or tracker HTML caching is performed. Unrecognized
  layouts return unavailable; validate the parser on an authorized local session.
- [Layoffs.fyi](https://layoffs.fyi/) is a manual browser link for supplementary
  context. Its embedded tracker and [press page](https://layoffs.fyi/press/)
  describe access to full exports.

Use WARN and SEC filings as primary evidence where available. Avoid summing
records across sources because a notice and a filing can describe the same action.
For broader U.S. coverage use the [state WARN contacts](https://www.dol.gov/agencies/eta/layoffs/warn).
Blind rumors remain separate from this tool.

### M4 — Culture, work-life balance, red flags, and benefits ✅ IMPLEMENTED

`culture_reviews(company, max_posts_per_area=5)` is available through MCP
and `JobInsightsAPI`. It returns the four areas with evidence links and access
status. The post limit applies per area and accepts values from 1 to 20.

- Glassdoor, Fishbowl, Comparably, Indeed, and Reddit are available as manual
  browser sources in this tool. Call `search_reddit` separately for approved
  compatible Reddit API access. Check the employer, team, location, and review date before
  quoting ratings or pros and cons. These sources require permission or
  restrict automated collection. [Glassdoor and Fishbowl terms](https://www.glassdoor.com/about/terms) · [Comparably terms](https://www.comparably.com/info/terms-of-service) · [Indeed terms](https://www.indeed.com/legal?hl=en_US) · [Reddit API access](https://support.reddithelp.com/hc/en-us/articles/14945211791892-Developer-Platform-Accessing-Reddit-Data)
- Blind is selected by default. Before the first provider request, the operator
  must confirm Teamblind permission using the local prompt or an explicit
  permission setting. Without confirmation the lookup returns manual links.

Interpret the access status before drawing conclusions:

| Status | Meaning |
|---|---|
| `browser_only` | The server did not fetch this source or topic. Use the supplied link for manual review. |
| `searched` | The topic lookup completed. An empty posts list means the search returned no matching posts. |
| `blocked` | The source denied access, required sign-in, or disallowed the request. |
| `unavailable` | The source could not be reached, its access policy could not be verified, or its response did not contain a recognizable topic page or empty state. |
| `partial` | The overall Blind lookup completed for some topics and could not search others. Inspect each topic's status. |

Call `culture_reviews` separately alongside `deep_dive_company` when you
want review-site links or culture-specific access statuses. `deep_dive_company`
returns Blind evidence in its existing checklist format. Anonymous reviews
are self-selected. Confirm current benefit plan terms with the employer.

### M5 — Published to the official MCP Registry ✅ DONE

The [official MCP Registry](https://registry.modelcontextprotocol.io/) lists
`io.github.sustainablenlp/mcp-job-insights`. Its install metadata points to a
versioned OCI image in GitHub Container Registry (GHCR). The server runs locally
over stdio using the client's container runtime.
The first public release was `0.1.0`. [Initial Registry entry](https://registry.modelcontextprotocol.io/v0.1/servers/io.github.sustainablenlp%2Fmcp-job-insights/versions/0.1.0)

1. The release workflow checks the tag and manifest, runs the offline suites,
   and smoke-tests MCP stdio in the built image on Linux amd64 and arm64.
2. A separate job publishes the built image to GHCR using the repository's
   GitHub Actions credentials. The image includes the ownership label
   `io.modelcontextprotocol.server.name=io.github.sustainablenlp/mcp-job-insights`.
   The job reuses an existing version tag only when its digest matches the
   tested image. A version tag that points to different content stops the release.
3. Once the image is publicly accessible, the release workflow publishes
   `server/server.json` to the MCP Registry using GitHub OIDC. It checks the
   public image digest before publishing, then verifies the listing.

## How it works (the honest version)

There is **no public Blind API**. Automated access to Blind's public company
and post pages requires permission from Teamblind. Blind is selected by
default; confirm prior written permission in the first-use offline browser
prompt, or explicitly set `JOB_INSIGHTS_BLIND_PERMISSION=1` if authorized.
This applies to `search_blind`, `read_blind_post`, `research_company`,
`deep_dive_company`, and the Blind component of `culture_reviews`. The old
`JOB_INSIGHTS_CULTURE_BLIND_PERMISSION` setting does not enable access.
`get_company_topics` always generates candidate URLs offline.
[Teamblind terms](https://us.teamblind.com/setting/term_and_privacy)

- **robots.txt before fetching pages, fail closed.** Blind's robots.txt disallows `/search/`
  for every user-agent, so this server **never fetches `/search/`**. "Search"
  means: fetch the company's public topic page
  (`/company/<Slug>/posts/<slug>-culture`) and filter/rank by keyword
  locally, in our code. `/company/` pages are not disallowed.
- **Honest User-Agent** (`job-insights-mcp/0.1`), **1.5s between requests**,
  **6h disk cache** (`.cache/`, repeat questions cost zero requests).
- **Human-assisted sign-in only.** With explicit operator opt-in and source permission,
  a temporary local Chrome/Chromium context can be used for a sign-in-required public
  research page; no credential entry by the server, cookie export, persistent
  browser profile, or authenticated page cache. Private feeds/channels remain out of scope.
- **Fails loudly.** Blind began returning 403 to automated requests around
  September 2026 (reported by payband-mcp, formerly blind-mcp). If that
  happens, the tools return a `BlindBlocked` error explaining it — never an
  empty result that would read as "no discussion found", and never a spoofed
  browser User-Agent to get around it.
- **No dataset building.** Personal research at human pace only. Blind's
  Terms of Use prohibit crawling / scraping / data mining without explicit
  permission from Teamblind. If Blind asks us to stop, we stop.

The same rules apply to every source added in M2–M4: permitted research pages or
official APIs only, honest identification, public cache + spacing, fail closed when
robots permission cannot be verified, report blocks clearly, and do not evade
access controls. payband-mcp's stance is the model here — it refused to spoof a
browser UA to beat Blind's WAF and pivoted to job-board APIs instead.

Prior art worth reading before you extend this:
- **payband-mcp** (`dheerajjha/payband-mcp`, ex `blind-mcp`) — had Blind
  tools, disabled them by default after the Sep 2026 403s, and documents the
  good-citizen rules (robots.txt, cache, spacing) this server copies.
- **teamblind-mcp** (`usrivastava92/teamblind-mcp`) — the other honest route:
  a Playwright browser where *you* log in yourself, and the server reuses
  your session to read your feed and private channels. It warns that
  TeamBlind's ToS may prohibit browser automation. Our handoff is limited to
  permitted research pages; personal feeds and private channels remain manual.

## Curated startup and job discovery sources

Call `job_discovery_sources()` from MCP (or
`JobInsightsAPI().job_discovery_sources()` from Python) at the start of job
and startup discovery. The same offline catalog is available in native
desktop and Docker/Registry installations; no environment variables are
required.

| Source | Focus |
|---|---|
| [Venture With Grace](https://www.linkedin.com/company/venturewithgrace/posts/) | Startup ecosystem and hiring announcements |
| [Harmonic](https://www.linkedin.com/company/harmonicai/home/) | Startup discovery, funding and growth leads |
| [Grace Gong](https://www.linkedin.com/in/gracegong/) | Founder and investor network updates |

These are curated starting points, not verified current job listings.
All three return `browser_only`: review manually, or use an independently
authorized search provider. LinkedIn restricts automated collection; the MCP
does not scrape posts, automate its sign-in or register it with
`authenticate_source`. A human login does not grant automated access.
Do not count overlapping Venture With Grace and Grace Gong announcements as
independent confirmation.

For each promising lead, verify the active role, location and compensation
against the employer's official careers page. Then use `company_profile`,
`visa_sponsorship`, `green_card_sponsorship`, `culture_reviews`,
`layoff_history`, and other evidence tools as relevant. Confirm current H-1B
transfer and I-485 Supplement J willingness directly with the employer;
historical filings are not a guarantee. Cite the original dated posting
when one is actually available, and distinguish unreviewed links from evidence.

## Reddit search

Call `search_reddit(query="Acme work life balance", limit=10, subreddit="cscareerquestions", sort="relevance")`
from MCP or `JobInsightsAPI().search_reddit(...)` in Python. Omit `subreddit`
for a site-wide post search. `limit` is 1–25; `sort` supports
`relevance`, `new`, `top`, `hot` and `comments` (sort by comment count,
not comment search). Use this separately from `culture_reviews` and Blind
tools to compare employee accounts, interview experiences or layoff rumors.

Automated Reddit access needs explicit provider approval for the intended
collection and use, not merely a Reddit account or browser login.
For an already-approved, compatible external Data API integration, set these
in the MCP server environment (native desktop or forwarded to Docker):

- `JOB_INSIGHTS_REDDIT_PERMISSION=1` — attests approved access for this use.
- `JOB_INSIGHTS_REDDIT_ACCESS_TOKEN` — valid OAuth bearer token for read access.
  Obtain and rotate it using the authentication flow in your approved integration.
- `JOB_INSIGHTS_REDDIT_USER_AGENT` — your registered app's truthful identifier
  (format `platform:app-id:version (by /u/username)`).

Do not put tokens in agent messages or commit them. The tool uses the documented
`oauth.reddit.com` search endpoint, checks robots first, limits response size and
request frequency, and never caches Reddit posts, follows redirects or attempts
browser sign-in. Results contain source URLs, subreddit, title and a bounded
excerpt from public posts; private/adult/quarantined posts are excluded.
`searched` indicates a recognized result listing (possibly empty after filtering),
`unavailable` indicates an access or response failure, and `browser_only`
returns a manual search link without a provider request when credentials or
approval are missing. No authentication errors silently become empty results.

Compatibility is limited to approved access to the documented external API.
Reddit stopped accepting new requests for the legacy public API on October 31,
2026, and announced staged removal beginning January 12, 2027, with remaining
legacy public API access ending in March 2027. Devvit is hosted on Reddit and
is not a drop-in credential for this local Python MCP server. If your access
does not support the endpoint, use the manual search link. See Reddit's
[Responsible Builder Policy](https://support.reddithelp.com/hc/en-us/articles/42728983564564-Responsible-Builder-Policy),
[API docs](https://www.reddit.com/dev/api/#GET_search),
[developer FAQ](https://developers.reddit.com/docs/guides/faq), and
[migration timeline](https://support.reddithelp.com/hc/en-us/articles/54353370049684-Changelog-October-8-2026).

## Human-assisted authentication (local desktop)

### Troubleshoot the local browser

`make run` is the MCP stdio launch command, **not a terminal REPL**.
It reads newline-delimited JSON-RPC from its MCP client. Typing an empty line
produces a JSON-RPC parsing error in older versions; the current server rejects
interactive terminal launch with a clearer message. Stop any manually launched
server with Ctrl-C and let the coding agent start its own process.

From the native checkout, run a standalone offline diagnostic instead:

```bash
make check-browser-handoff
```

A local Chrome window displays **Local browser handoff test**. Click Continue.
The command reports `status: ready` if the headed window worked; it neither
contacts Blind/TrueUp nor grants permission. If the test fails, its message
describes the local browser error. The same diagnostic is available inside
the coding agent as `check_browser_handoff(interactive=True)` on the
`job-insights` MCP server. Call it with no arguments for noninteractive
configuration status (`configured` is not proof of a functioning desktop;
`disabled` indicates a noninteractive MCP process). This tests the actual MCP
process, not an unrelated coding-agent browser host. If the MCP tool is missing,
check the registered executable, checkout version and whether Codex was restarted.

If an agent reports a browser-host error but no `job-insights` tool was invoked,
ask it to use the MCP tool, not its standalone browser tool. The server
publishes instructions directing the agent to call the evidence tools directly;
it cannot control the agent's choice of tools. Verify the raw MCP response
and its provider-specific note when diagnosing a failed login. A first-use
authorization failure (e.g. Chrome unavailable, closed window, timeout) is
reported as an error and is not saved as an explicit permission denial.
Only an actual Skip decision is remembered. Retry in a new MCP call after fixing
the local issue; never use browser automation to bypass provider restrictions.

### Standalone, site-agnostic authentication tool

Normal research still triggers authentication automatically; the agent does not
need to call anything else. For workflows that want to separate authentication
from evidence retrieval, the same MCP server also exposes:

- `authenticate_source()`: list registered providers, whether each needs a
  company argument, and its compatible research tools. No provider traffic.
- `authenticate_source(provider="blind", company="Tekion")`: check source
  permission and robots for a registered research page, open the local
  sign-in/public-only choice, and wait for the human. An access choice creates
  an opaque one-use `auth_session_id` valid for five minutes. For example,
  `search_blind(company="Tekion", topic="culture", auth_session_id=<returned ID>)`
  consumes that ID and reuses the live in-memory browser context or the
  explicit public-only decision. Page confirmation and fresh access checks
  still apply. The status `browser_ready` means the human confirmed the page,
  not that the server independently verified an account login.
- `release_auth_session(auth_session_id)`: immediately close an unused session.

| Provider ID | Company argument | Compatible research tools |
|---|---|---|
| `blind` | Required | `search_blind`, `read_blind_post`, `research_company`, `deep_dive_company`, `culture_reviews` |
| `trueup` | Optional | `layoff_history` |
| `myvisajobs` | Required | `visa_sponsorship`, `green_card_sponsorship` |
| `indiana_warn` | Optional | `layoff_history` |

Each session is restricted to its registered provider, one matching tool call
and the current local MCP process. There is at most one pending session per
provider and four pending sessions overall. A single browser worker owns
Playwright contexts, keeps them offline between calls, and closes them after
consumption, expiry, release, or server shutdown. Opening another session for
the same provider revokes the previous one. Expired or wrong-provider IDs
fail explicitly; cancellation or login failure returns no usable ID, and an
explicit public-only decision never leads to a sign-in retry in that call.
No cookies, credentials, authenticated HTML, or persistent browser profiles
are exported. Do not pass arbitrary website URLs or secrets to this tool.

The authentication engine does not contain site-specific branching. To add
another eligible HTML source, register its trusted policy, permission/robots
preflight, allowed research URL builder, and matching research tool names in
`client/auth_registry.py`; see [DESIGN.md](DESIGN.md#standalone-authentication-tool).
API-only/manual-only providers (such as Reddit) are not registered. Browser
handoff requires native local execution; Docker/headless installations list
providers but return `unavailable` for interactive authentication.

### Authentication flow

Every evidence-retrieval tool call for a registered, permitted HTML source
(Blind, TrueUp, MyVisaJobs and Indiana WARN) offers sign-in before retrieving
evidence (including cached public results), once per provider per call.
The server pauses and asks the operator to authenticate in headed Google Chrome (or explicitly selected bundled Chromium).
Browser authentication is enabled by default for native `make run`, while direct
executable/Docker use requires explicit opt-in on a graphical desktop.
Sign-in alone does not grant permission for automated collection.
Set source permission attestations only when authorized:

- `JOB_INSIGHTS_BROWSER_AUTH=1` enables the provider-neutral human handoff for all
  registered sources (currently Blind, MyVisaJobs, Indiana WARN and TrueUp).
  Native `make run` defaults to this setting; `0` disables prompts.
- Blind and TrueUp are **selected by default**; leave the two permission
  environment variables unset on a native desktop. The first use of each
  source opens a local, offline authorization prompt **before** accessing the
  provider or reading cached evidence. Confirm only if you have prior written
  permission covering automated collection and use. The decision is remembered
  separately for each source for the MCP server process.
- Set `JOB_INSIGHTS_BLIND_PERMISSION=0` or `JOB_INSIGHTS_TRUEUP_PERMISSION=0`
  to explicitly disable that source. An explicit `1` is a permission
  attestation, not just a feature toggle; use it only if authorized, including
  on headless deployments. No prompt available, cancellation, or declining
  results in no requests to that provider.

Use a native local checkout on the machine where you can see a graphical
browser (not the default headless Docker image or a remote MCP host). For
Codex, for example:

```toml
[mcp_servers.job-insights]
command = "make"
args = ["--no-print-directory", "-C", "/absolute/path/to/mcp-job-insights", "run"]
env = { JOB_INSIGHTS_BROWSER_AUTH = "1" }
tool_timeout_sec = 420
```

No per-provider permission environment variables are necessary in this local
configuration. The first Blind lookup or `layoff_history(company)` involving
TrueUp will ask you to confirm provider permission. Restart the MCP server to
reset the remembered decisions or after changing its environment. With this
Make launch, `install-browser` is a prerequisite of `run`: it checks the
installed Google Chrome browser headlessly, or installs bundled Chromium
when `JOB_INSIGHTS_BROWSER_CHANNEL=chromium` is explicitly selected.
Preflight output goes to stderr, leaving stdio for MCP. Chrome must already
be installed by the operator; the server does not install or modify it.
If using an installed `job-insights` command instead, run
`make install-browser` from the checkout once with the same OS account.

1. Ask the agent to run an evidence-retrieval tool such as
   `search_blind`, `read_blind_post`, `research_company`,
   `deep_dive_company`, `culture_reviews`, `layoff_history` (WARN and TrueUp),
   `visa_sponsorship`, or `green_card_sponsorship`. After provider permission
   and robots checks, an offline **Sign in to [provider]?** control window opens
   before any evidence HTTP request or cached evidence read. This occurs even
   when public evidence is already available. `get_company_topics` only lists
   candidate URLs offline and does not prompt.
2. Choose **Sign in** or **Use public evidence only**. The latter uses ordinary
   public HTTP/cache for the rest of that tool call and never re-prompts for
   authentication, even if a public page then requires login. Closing the
   choice window, cancelling, or timing out stops that provider's access; it is not
   treated as a public-only choice. Headless/browser-disabled use remains
   public-only with explicit authorized provider permission.
3. If you choose sign-in, a Google Chrome
   research window and a separate **Job Insights — human sign-in** control
   window open. Sign in yourself, even if the target page is public, including
   any SSO/MFA. Return to the exact requested research page shown in the control
   window. Select **Continue** only after completing sign-in. The server takes
   the context offline and parses the already-rendered, permitted page without
   a reload. Private feeds and channels remain out of scope.
4. For ordinary research, the access choice is remembered only for the current tool call. If sign-in was
   chosen, later topics reuse the same temporary provider context; each page
   still needs confirmation. Cancel, timeout, a wrong destination or a
   generic access denial stops browser access with no anonymous fallback or
   automated retry. The first-use permission prompt and each provider's access-choice
   prompt each have a 120-second deadline; the browser handoff has a separate
   120-second total deadline per call. All ordinary-call browser contexts close
   when the call completes or fails; the next evidence tool call offers sign-in
   again, unless it consumes an explicit standalone authentication session.
   A multi-provider call can prompt separately for each provider; increase your
   MCP client tool timeout if necessary.

A fresh isolated context is used even with installed Google Chrome; the
server never connects to your existing signed-in Chrome profile. The
standalone tool can transfer an isolated context in memory to one matching
research call; other sessions remain separate. No password,
MFA code, cookie, storage export, browser profile or authenticated
HTML is saved or returned to the MCP client. Parsed source evidence is returned
to your agent, so only proceed if you are authorized to share it with that
agent. Offline handoff is a browser-level restriction, not an OS network sandbox.
The feature does **not** retry generic HTTP 403/429 or access challenges, and
never opens a provider browser after robots denials/unavailable policy. No private
Blind feed, `/search/`, or browser-only culture-source scraping is enabled.
Glassdoor, Fishbowl, Comparably and Indeed remain manual links under their
existing access policies. SEC EDGAR, Crunchbase and Reddit retain separate
official API access mechanisms; website sign-in does not authorize API access. New eligible HTML source adapters can register a
`BrowserAuthPolicy` without modifying the browser engine; see [DESIGN.md](DESIGN.md#human-authentication-handoff).

## Development setup

```bash
cd ~/workspace/mcp-job-insights
python3.12 -m pip install uv
make setup
```

Python 3.12 is the supported environment for this project. Dependency
constraints live in `pyproject.toml`; `uv.lock` records the resolved versions,
and `requirements.txt` is an exported compatibility file. The server keeps
its six-hour response cache under `~/.cache/job-insights` by default. Set
`JOB_INSIGHTS_CACHE_DIR` to use another writable location.

| Command | Purpose |
|---|---|
| `make venv` | Create or validate the Python 3.12 virtual environment. |
| `make resolve-requirements` | Sync the committed `requirements.txt` into the environment with uv. `make setup`, `make install`, and `make update-requirements` also sync it. |
| `make` or `make tests` | Sync dependencies and run the offline unit and MCP stdio integration suites. `make test` is an alias. |
| `make run` | MCP client launch command: sync dependencies, prepare the selected browser (enabled by default), start stdio. Explicit `JOB_INSIGHTS_BROWSER_AUTH=0` skips browser preparation. |
| `make check-browser-handoff` | Manually test the headed local browser with an offline Continue prompt. No provider requests or credentials. |
| `make install-browser` | Check installed Google Chrome headlessly (default), or install bundled Chromium when `JOB_INSIGHTS_BROWSER_CHANNEL=chromium`. |
| `make unit` / `make integration` | Run `tests/unit/` or `tests/integration/` separately. |
| `make e2e` | Run the smoke test against public Blind pages with Teamblind permission and `JOB_INSIGHTS_BLIND_PERMISSION=1`. |
| `make resolve` / `make update` | Resolve from `pyproject.toml` and refresh the lock and export. `update` upgrades within the declared constraints and syncs the environment. |
| `make release` | Choose a patch, minor, or major bump, then enter a commit message for the local release commit. |
| `make help` / `make instructions` | List commands or print the README without installing dependencies. |

Override `PYTHON`, `VENV`, or `VENV_PYTHON` if your Python 3.12 setup is in a
different location. The generated `.venv/` stays out of Git.

## CI and releases

GitHub Actions runs `make tests` and validates `server/server.json` on pushes and
pull requests. After successful push CI on the current `main` commit, the
release bot prepares a patch bump if the current version already has a tag.
It commits the version files to `main`, pushes the matching tag, and calls
the workflow that publishes to GHCR and the MCP Registry. If a newer commit
has reached `main`, the bot skips the stale CI result and waits for that
commit's CI. The repository must allow the workflow to push to `main` and
create release tags.

To choose a version explicitly:

1. Run `make release` on your branch and enter `patch`, `minor`, or `major`.
   The command updates `pyproject.toml` and the version and GHCR image tag
   in `server/server.json`, synchronizes the README install examples, then runs
   `make resolve` to refresh `uv.lock` and
   `requirements.txt`. At the commit message prompt, enter your own message or
   press Enter to accept the suggested Conventional Commit message. The command
   commits only those release files and stops if any already have uncommitted edits.
   Unrelated staged and unstaged changes stay as they are.
   If Git rejects the commit, fix the reported issue and commit the prepared
   release files directly.
2. Review and merge the generated release commit.
3. After CI passes on `main`, the bot tags and publishes the prepared version.
   It does not apply another bump. A manually pushed matching tag also
   triggers the publishing workflow directly.

GHCR packages default to private on first publication. After the first image
push, [make the GHCR package public](https://docs.github.com/en/packages/learn-github-packages/configuring-a-packages-access-control-and-visibility)
if needed, then rerun the failed **Publish MCP Registry listing** job. The
Registry job can be retried on its own after an image push. It verifies the
public tag against the digest of the tested image before submitting the listing.
If a version already points to different image content, use a new version.
The workflow uses
`packages: write` for the GHCR job and `id-token: write` for the MCP Registry job.

The source repository is private. The public image contains the Python
application files, which anyone who pulls the image can inspect. Before
tagging a release, review the files included by the Dockerfile and
`.dockerignore` for public distribution.

`pyproject.toml` constrains `mcp[cli]` to version 1 because this server uses
the v1 FastMCP API. Resolve and install dependencies through `uv`; use
`requirements.txt` only when a pip-compatible export is needed.

## Use in Claude Code (local checkout)

Register this server:

```bash
claude mcp add --scope user --transport stdio job-insights -- make --no-print-directory -C /absolute/path/to/mcp-job-insights JOB_INSIGHTS_BROWSER_AUTH=1 run
```

Register the free Levels.fyi server separately:

```bash
claude mcp add --scope user --transport http levels-fyi https://mcp.levels.fyi/
```

This connects the individual compensation and jobs server. The employer
benchmark server is a separate product and uses
`https://mcp.levels.fyi/comp-benchmark` with Levels.fyi employer access.

Or in `~/.claude.json` / `.mcp.json`, together with Levels.fyi (M1):

```json
{
  "mcpServers": {
    "job-insights": {
      "command": "make",
      "args": ["--no-print-directory", "-C", "/absolute/path/to/mcp-job-insights", "run"],
      "env": { "JOB_INSIGHTS_BROWSER_AUTH": "1" }
    },
    "levels-fyi": {
      "type": "http",
      "url": "https://mcp.levels.fyi/"
    }
  }
}
```

For native local first-use permission confirmation and sign-in, launch with
the [browser authentication configuration](#human-assisted-authentication-local-desktop).
Headless operators may use an explicit provider permission setting only if authorized.
You can ask, in plain language:

> "Use job-insights to find review sites for Tekion. Cite any culture and work-life balance threads you were able to retrieve."
> "Does Google sponsor H-1B? Use job-insights."
> "What does a senior engineer make at Databricks? Use levels-fyi."

## Use in Codex

In `~/.codex/config.toml`:

```toml
[mcp_servers.job-insights]
command = "make"
args = ["--no-print-directory", "-C", "/absolute/path/to/mcp-job-insights", "run"]
env = { JOB_INSIGHTS_BROWSER_AUTH = "1" }
tool_timeout_sec = 420

[mcp_servers.levels-fyi]
url = "https://mcp.levels.fyi/"
```

For native first-use permission confirmation, use the
[browser authentication configuration](#human-assisted-authentication-local-desktop).
For a browser-based lookup, ask Codex to use
`culture_reviews` for Tekion's review-site links.

## Verify the MCP server

```bash
# Run only if Teamblind has granted permission for automated access.
export JOB_INSIGHTS_BLIND_PERMISSION=1
make e2e
```

Spawns the real server over stdio (the way Claude Code / Codex will),
lists the five M0 tools, calls `get_company_topics`, runs a live
`research_company("Tekion Corp", "culture and work-life balance")`, reads a
matching post if one is available, and runs a three-area `deep_dive_company`.

**Verified 2026-11-26:** all five M0 tools were listed over stdio; Blind
robots.txt and company topic pages returned HTTP 200; research returned
Tekion culture and WLB threads; `read_blind_post` returned post text and
comments; and a three-area `deep_dive_company` returned 0 matching
immigration-sponsorship posts rather than unrelated posts. During this
run, a parser mismatch with Blind's current markup was fixed: topic cards
link through article cards, while comments live in a separate section.
Two environment quirks were also addressed:
1. This VM's `NO_PROXY` contains bracketed IPv6 entries that make httpx
   fail every proxied request (`Invalid port: ':1]'`). The clients
   override `NO_PROXY` in-process to `localhost,127.0.0.1`. Harmless on a
   normal machine.
2. The MCP stdio test harness must pass `env=os.environ` explicitly, or
   the server subprocess loses the egress-proxy variables and its TLS
   handshake fails. Same — harmless on a normal machine.

## Evidence quality — read this before trusting an answer

Blind posts are **anonymous and self-selected**. Loud complaints are
over-represented; happy employees rarely post. A few threads are leads,
not a survey. The server's `research_company` says this in every result,
and the agent should: cite thread URLs, say when only 1–2 threads support
a claim, and present both sides when a thread is contested (e.g. a
short-seller allegation denied by the company). Salary figures on Blind
are self-reported and often in local currency — check the thread, don't
quote a number from a title. For facts (sponsorship counts, layoff dates,
pay bands), prefer the official sources (MyVisaJobs, WARN/EDGAR,
Levels.fyi) over Blind; use Blind for what it's actually for — what it
feels like inside, and rumors labelled as rumors.

## After M3–M5: Company profiles and authenticated sources

Call `company_profile(company)` to look up SEC EDGAR listing evidence. Set
`JOB_INSIGHTS_SEC_CONTACT_EMAIL` in the server environment before using EDGAR.
Pass an exact issuer name, ticker, or explicit CIK. The tool uses ticker and
exchange evidence to identify a public company. An issuer without listing
evidence, or a company with no resolved profile, may return `unknown`.

For Crunchbase, set `JOB_INSIGHTS_CRUNCHBASE_API_KEY` in the server environment
and call `company_profile(company, include_crunchbase=True)`. This opts in to the
official authenticated API and requires an API plan with access to the lookup.
The client checks robots.txt before sending the key to an API endpoint.
Crunchbase currently returns HTTP 401 for an unauthenticated robots request,
so the lookup reports unavailable when it cannot verify that policy.
Use the source links to verify the returned company and evidence before drawing
conclusions about ownership or funding stage.
When providers resolve different names, the tool keeps each profile and sets
`identity_conflict` to true. The overall company type remains `unknown`.

See [human-assisted authentication](#human-assisted-authentication-local-desktop)
for permitted public research pages. To read a private channel or a personal feed,
sign in and browse directly through Blind in your browser.

## What to build next

1. **A second company, live.** Run `deep_dive_company` and
   `research_company` on a company you know well (e.g. your current / past
   employer) and judge the threads yourself — is the ranking picking the
   right threads? These are both available in M0.
