# Design principles

## Two interfaces, one implementation

The project keeps the public MCP interface separate from the internal Python
library API. The library owns the actual company research behavior; the MCP
server is a transport adapter that validates tool inputs, calls the library,
and returns results to an agent. This lets the same functionality serve both
agents through MCP tools and downstream Python code through importable library
APIs, without duplicating behavior or making library callers depend on MCP.

`job_insights.JobInsightsAPI` is the reusable orchestration API,
`client.blind_client.BlindClient` and `client.myvisajobs_client.MyVisaJobsClient`
handle public source access and parsing, and `server/server.py` exposes those
operations as FastMCP tools. Injecting source clients into `JobInsightsAPI`
keeps source boundaries replaceable and makes the library straightforward to
test without network access.

The Registry manifest is `server/server.json`. Its `io.github.sustainablenlp/`
namespace matches the current GitHub organization; the release workflow uses
GitHub Actions OIDC from the organization's repository to publish it.

```python
from job_insights import JobInsightsAPI

insights = JobInsightsAPI()
evidence = insights.research_company(
    "Tekion Corp", "culture and work-life balance", max_posts=5
)
```

M2 adds ``MyVisaJobsClient`` for public H-1B LCA and green-card LC employer
filing evidence. ``JobInsightsAPI.visa_sponsorship`` shapes the reusable
result and ``server/server.py`` exposes it as one MCP tool. As with Blind, the
source client owns HTTP policy, caching, request spacing, and HTML parsing. It checks
robots.txt before searching and returns a browser fallback when access is
blocked, permission cannot be verified, or the page layout is unknown. Counts
are historical filing records, not hires or a guarantee for a role; L-1/O-1
are explicitly outside the public filing data returned here.

`job_insights.sponsorship.SponsorshipResearch` applies the same legal employer
matching and manual fallback for `visa_sponsorship` and
`green_card_sponsorship`. The first retains the combined filing fields, and
the second exposes the labor certification evidence.
Both accept an optional `employer_profile_url` from the current search
candidates to resolve duplicate employer names. The URL is used to select a
result row and is never fetched by the tool.

M3 adds `JobInsightsAPI.layoff_history`. `LayoffResearch` combines independent
source results and reports coverage and access for each provider. Clients
under `client/` read Indiana WARN and SEC EDGAR through a shared robots-aware
HTTP client with a six-hour cache. The TrueUp adapter is a supplementary
source for latest visible dated tracker entries only, gated by prior written
permission confirmed in the offline first-use prompt or via explicit
`JOB_INSIGHTS_TRUEUP_PERMISSION=1`. It uses the same transport
and registered browser policy, but disables tracker response caching even
for public HTML. Its parser uses the published update date to resolve
weekday/month/day headings, matches the published company name, and reports
counts only where present. Unknown layouts are unavailable. Without permission
TrueUp is a browser reference; Layoffs.fyi remains a browser reference. The MCP tool delegates to the same library API.
The HTTP client matches robots groups against its exact product token before
using the wildcard group. WARN matching keeps different legal suffixes distinct.

M4 adds `JobInsightsAPI.culture_reviews`. `CultureResearch` groups evidence
by area, keeps topic errors separate, and reuses the injected Blind client.
The shared Blind client guards all fetches with operator permission. Topic
URL generation stays offline and is available without permission. The browser sources live in `client/culture_sources.py`
and require no network access. Call `culture_reviews` separately when a
`deep_dive_company` caller needs review-site links or topic access statuses.
The MCP adapter delegates to the same library method.

The `company_profile` tool delegates company type research to the library.
The EDGAR client resolves an issuer and interprets its ticker and exchange
metadata. The SEC contact email identifies automated requests. Crunchbase
requests require an API key and explicit per-call opt-in through
`include_crunchbase=True`. Provider clients own request and parsing details.
Private Blind feed and channel access remains a manual browser operation.

Add future sources as separate clients and library services. Keep source
selection and research orchestration in the library layer; MCP wrappers
should stay thin and should not contain source-specific business logic.


## Human authentication handoff

`client/browser_auth.py` is the shared, provider-neutral browser boundary for eligible HTML
research sources. A source adapter registers a trusted `BrowserAuthPolicy`
with its display name, exact HTTPS host, allowed path pattern, and optional
login-heading aliases. Current adapters are Blind, MyVisaJobs, Indiana WARN and opt-in TrueUp.
`client/source_permissions.py` selects Blind and TrueUp by default (unset
settings), but does not infer authorization. An offline local browser control
window asks the operator to confirm prior written provider permission on first
use, before requests or cached evidence. Decisions are process-local and
independent by provider. Explicit `0` disables a provider; explicit `1` is an
operator attestation for authorized headless/noninteractive use. Missing scope,
decline or timeout fails closed. A first-use Chrome error, closed prompt or
timeout is an explicit source error, not a remembered denial; failure is
memoized only for the current tool call. No consent is persisted to disk.
The source client first verifies its normal permission and robots policy.
All registered HTML adapters call `read_preferred_authenticated` before reading
public evidence or its cache (TrueUp and Indiana WARN through the shared
transport; Blind and MyVisaJobs via their specialized clients). A local offline sign-in choice is recorded per provider and
tool-call scope: accept first invokes the existing browser handoff; decline
uses public HTTP/cache and suppresses later sign-in prompts. Cancellation or
failure reports a blocker and never silently switches to public evidence.
The offline URL-listing tool is not affected. Generic denials, rate limits
and access challenges never trigger a retry; API and manual-only sources do
not participate in interactive browser authentication. The MCP adapter invokes the same library
operation in a serialized worker thread under `browser_auth_scope()`, keeping
the synchronous Playwright lifecycle off the MCP event loop and preserving
stdio for protocol messages. Python callers may explicitly use that same scope.

Each ordinary tool-call scope owns a temporary headed Google Chrome instance by default
(Playwright launches the installed stable Chrome channel). `JOB_INSIGHTS_BROWSER_CHANNEL=chromium`
explicitly selects the bundled browser instead. No default user profile is
attached and a failed Chrome launch does not silently switch channels.
Native `make run` enables browser auth by default; explicit `0` opts out.
Direct Python and Docker remain noninteractive by default.
The Make dependency checks installed Chrome headlessly or provisions bundled
Chromium, without visiting any website. The separate
`make check-browser-handoff` and MCP `check_browser_handoff(interactive=True)`
diagnostics test the headed offline local prompt without touching a provider
or confirming permission. The MCP server rejects interactive terminal stdin;
its initialize instructions guide agents to use evidence tools directly rather
than their own browser host, which is a separate capability. The scope owns isolated
provider contexts. A separate control window prompts the operator to sign in
in the research window and confirm Continue or Cancel, with a bounded deadline.
After Continue the provider context goes offline, other pages close, and the
requested HTTPS destination must match. Only then is bounded markup supplied
to the established source parser, without caching authenticated HTML. Further
eligible pages within that scope can reuse the in-memory login but require
their own confirmation. The scope closes the browser on exit (except when the explicit authentication
tool transfers its caller-owned context to a one-use session). There is no
credential collection, cookie export, private-feed access, automatic challenge
handling, or use of browser fallback to override robots/permission checks.
Headless Docker and unsupported sources retain manual fallback links.

### Register another HTML source

Add a policy in the source adapter (never accept the policy from a tool argument
or model response). For sources using the shared bounded HTTP transport:

```python
from client.browser_auth import BrowserAuthPolicy
from client.layoff_http import LayoffHTTP

REPORT_POLICY = BrowserAuthPolicy(
    "Example Research", "research.example.test", r"/reports/[a-z-]+",
)
http = LayoffHTTP()
html = http.fetch(
    "https://research.example.test/reports/acme",
    browser_policy=REPORT_POLICY,
)
```

The adapter must separately verify provider permission. The HTTP transport
verifies robots rules first, releases its cache lock before offering
`read_preferred_authenticated`, and returns confirmed HTML to the existing
parser without caching it. If the operator declines or no native scope exists,
public HTTP/cache uses the shared classifier, without retrying sign-in after
decline. Specialized clients use the same preflight after their own
permission/robots checks. All MCP tools enter the same lifecycle
scope. API requests using headers must not opt into browser authentication,
and manual-only sources remain manual unless their access policies are reviewed.

## Standalone authentication tool

The MCP adapter exposes `authenticate_source(provider, company)` and
`release_auth_session(auth_session_id)`. Calling the former with no provider
lists the trusted registrations, including compatible research tool names.
`client/auth_registry.py` registers each eligible provider via one immutable
`AuthProvider` entry: a `BrowserAuthPolicy`, whether company is required, a
trusted URL builder that performs provider permission and robots checks
without fetching evidence, and the compatible tool identifiers. The same
clients' `check_research_url` or `LayoffHTTP.check_allowed` checks are reused
by ordinary research and standalone authentication.

```python
# Trusted adapter code, not arbitrary model/user-provided URLs or policies.
AuthProvider(
    policy=REPORT_POLICY,
    requires_company=True,
    prepare_url=prepare_allowed_report_url,  # permission + robots, no evidence
    research_tools=("fetch_report",),
)
```

`client/auth_sessions.py` owns a single serialized ThreadPoolExecutor worker:
Playwright is thread-affine, so an explicit login and its consuming research
call cannot be delegated to unrelated default executor threads. The broker
uses the existing BrowserHandoff and permission/robots checks. On an explicit
sign-in choice the operator confirms the permitted page, then its context is
made offline and all pages close. The broker discards the rendered markup and
retains only the live in-memory browser context and access choice; a public-only
choice retains no browser. An opaque random handle identifies the context
inside one MCP process. One matching research call may consume it within
five minutes. Research repeats ordinary permission/robots checks, preserves
per-page human confirmation, and closes the context in finally. Wrong-tool,
missing, expired and reused handles never authorize research. Abandoned
sessions can be explicitly released, are revoked on replacement, expire on
the owning worker using a scheduled cleanup, and close on server shutdown.
A maximum of four pending sessions bounds resources. Cancellation is propagated
to the worker and an unclaimed session created during cancellation is revoked.

Normal calls without a handle retain their existing automatic authentication
flow and one-call lifetime. SEC, Crunchbase, Reddit and manual-only sources
never participate. Native MCP registration must use the local desktop for the
browser to be visible; this tool does not create a remote browser service.

## Reddit search

`client/reddit_client.py` implements bounded search through the documented
Reddit OAuth search endpoint for approved, compatible external API access.
`JobInsightsAPI.search_reddit` delegates to the client, and the MCP adapter
exposes the same operation. Missing permission, token, or truthful app
identifier yields a manual search URL without network access. The shared
HTTP transport verifies robots without leaking the token, disables evidence
caching, refuses redirects, and bounds response size and request rate.
The parser accepts recognized listings, filters non-public, adult, and
quarantined posts, deduplicates canonical Reddit post links, and limits
titles and excerpts. Access or decoding failures are explicit; only a
recognized listing can report success. There is no website scraping or
browser-based credential collection. The existing culture tool suggests
Reddit as a separate lookup instead of silently searching it. See the
README for Reddit's legacy API migration constraints.

## Curated job discovery

`client/discovery_sources.py` provides an offline catalog of user-curated
LinkedIn references for startup and hiring discovery: Venture With Grace,
Harmonic, and Grace Gong. `JobInsightsAPI.job_discovery_sources` exposes
the same catalog through a thin MCP tool. Initialize instructions route job
discovery requests to that tool first. Each source has a stable ID, exact
manual-review link, coverage, related-source group, and explicit
`browser_only` status. The catalog performs no provider calls, authentication,
or verification of active listings; it is not an authenticated HTML adapter.
Agents must corroborate leads against employer careers pages and use separate
evidence tools for sponsorship and workplace research.
