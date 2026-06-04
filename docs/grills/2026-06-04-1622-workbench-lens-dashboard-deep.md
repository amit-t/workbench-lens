---
created_at: 2026-06-04T16:22:33+05:30
depth: deep
topic: Workbench Lens dashboard PRDs
status: answered
total_questions: 35
answered_at: 2026-06-04T16:24:27+05:30
answer_key_marker: "## Answer key"
shortcuts:
  accept_all_recommendations: "accept all my recommendations"
  accept_all_recommendations_alias: "ACCEPT_ALL_RECOMMENDATIONS"
  accept_all_alt_recommendations: "accept all my alt recommendations"
  accept_all_alt_recommendations_alias: "ACCEPT_ALL_ALT_RECOMMENDATIONS"
  per_question_format: "<question_number>: <option_letter|rec|alt>"
---

# Grill: Workbench Lens dashboard PRDs

> Depth: **deep** · Generated 2026-06-04 16:22 · 35 questions
>
> **How to use this doc:** Read each question. Each has 2 to 4 options labelled `A` / `B` / `C` / `D`, an agent **Recommendation**, and an **Alt** recommendation. Pick an option per question in the **Answer key** at the bottom, or paste one batch shortcut. Reply in chat; the agent will apply answers in one pass.

## Context inspected

- Updated 2026-06-04 16:23 +0530: incorporated repo prefix steering (`wb-`, planned `workbench-`, configurable prefixes).
- `init.wb` tags stamped repos with GitHub topic `ai-workbench`, then writes `project.conf` and `.workbench-state/template-version.json`.
- Lens must support configurable workbench repo prefixes. Defaults include `wb-` and planned `workbench-`; a Lens config can override or extend prefixes per org.
- Workbench artifacts live under `product/`, `design/`, `engineering/`, and `qa/`; lifecycle truth lives in `.workbench-state/*.json`.
- PRDs need `status: draft`, `target_repos`, verifiable ACs, NFRs, rollout, personas, explicit non-goals, and approved epic linkage.
- `org-journey` uses REST pagination, bot filtering, alias mapping, precomputed `data.json`, static HTML, timelines, heatmaps, and author drill-downs.

## Questions

1. **What is the first release decision-maker?**
2. **What outcome proves the product works?**
3. **Which repo discovery contract is authoritative?**
4. **Which remotes should first release scan?**
5. **How should Lens prove a repo was created from `init.wb`?**
6. **How should repository contents be fetched?**
7. **Which GitHub API style should dominate?**
8. **What is the AI-written PR attribution rule?**
9. **How should ambiguous AI PRs display?**
10. **Which AI agents must first release recognize?**
11. **How should completed epics be inferred?**
12. **Which artifact metrics matter first?**
13. **What artifact source should Lens trust?**
14. **Should Lens report template drift?**
15. **Should Lens inspect registered code repos?**
16. **How should `project.conf` be parsed?**
17. **What dashboard build mode is MVP?**
18. **Where should credentials live?**
19. **What data should be stored locally?**
20. **How should rate limits be handled?**
21. **How fresh must dashboard data be?**
22. **What is the primary visualization grammar?**
23. **Which org-journey concepts should carry over?**
24. **Should Lens include fun facts?**
25. **What is the default time window?**
26. **How should team ownership be derived?**
27. **Which risks need first-class UI warnings?**
28. **Should Lens write back to GitHub?**
29. **How should PRDs be split for workbench-lens?**
30. **Which PRD should be built first?**
31. **What should be explicitly out of scope for MVP?**
32. **How should success metrics avoid surveillance framing?**
33. **What testing strategy belongs in PRDs?**
34. **What privacy boundary must be in the first PRD?**
35. **Where should repo prefix configuration live?**

---

<details>
<summary><strong>1. What is the first release decision-maker?</strong></summary>

- **Why it matters:** Persona drives metric naming, page IA, and the PRD split.
- **Options:**
  - **1.A** - Engineering manager reviewing team AI adoption weekly.
  - **1.B** - Workbench owner checking template health and tool ROI.
  - **1.C** - Executive sponsor comparing org-wide delivery signals.
  - **1.D** - Developer or QA pair improving one active workbench.
- **Recommendation:** **B** - Workbench owner can act on repo discovery, artifact quality, and tool health without vanity metrics.
- **Alt:** **A** - Team managers are close to adoption issues and can validate usefulness fastest.

</details>

<details>
<summary><strong>2. What outcome proves the product works?</strong></summary>

- **Why it matters:** Output metrics can look good while teams still misuse workbench.
- **Options:**
  - **2.A** - Find 3 adoption blockers per month that teams fix.
  - **2.B** - Count AI PRs, artifacts, and completed epics org-wide.
  - **2.C** - Reduce manual workbench status reporting by 50% in 60 days.
  - **2.D** - Both A and C, with B as supporting evidence.
- **Recommendation:** **D** - Lens should change decisions and reduce reporting toil; counts alone become a scoreboard.
- **Alt:** **A** - If scope must shrink, blocker discovery is the sharpest outcome.

</details>

<details>
<summary><strong>3. Which repo discovery contract is authoritative?</strong></summary>

- **Why it matters:** False positives pollute every metric and waste API budget.
- **Options:**
  - **3.A** - GitHub topic `ai-workbench` added by `init.wb`.
  - **3.B** - Configured repo prefixes, defaulting to `wb-` and `workbench-`.
  - **3.C** - Template metadata files in repo contents.
  - **3.D** - Prefix filter plus topic primary plus contents verification.
- **Recommendation:** **D** - Prefix config narrows candidates; topic and metadata prove stamped identity across legacy and renamed repos.
- **Alt:** **A** - Topic-only is cheapest if org topic hygiene stays strong.

</details>

<details>
<summary><strong>4. Which remotes should first release scan?</strong></summary>

- **Why it matters:** Cross-remote support doubles auth, dedupe, and error paths.
- **Options:**
  - **4.A** - One configured GitHub org only.
  - **4.B** - Both personal and company remotes in one run.
  - **4.C** - Any number of orgs from config.
  - **4.D** - One org per run, multiple saved profiles later.
- **Recommendation:** **A** - One org matches local run intent and keeps rate limits, tenancy, and UX clear.
- **Alt:** **D** - Profiles are defensible if Amit often compares origin and upstream copies.

</details>

<details>
<summary><strong>5. How should Lens prove a repo was created from `init.wb`?</strong></summary>

- **Why it matters:** Prefix and topic matches cannot distinguish stamped repos from lookalikes.
- **Options:**
  - **5.A** - Accept configured prefix match as proof.
  - **5.B** - Require prefix plus `.workbench-manifest.json`.
  - **5.C** - Require prefix, topic, `project.conf`, and `.workbench-state/template-version.json` when present.
  - **5.D** - Clone every candidate and run `wb.info`.
- **Recommendation:** **C** - Prefix finds candidates; files encode stamped identity, configuration, and template version without full clone.
- **Alt:** **B** - Manifest-only works when older stamps lack topic or template version metadata.

</details>

<details>
<summary><strong>6. How should repository contents be fetched?</strong></summary>

- **Why it matters:** Full clones make local builds slow and leak more data to disk.
- **Options:**
  - **6.A** - GitHub Contents API for known files.
  - **6.B** - Sparse checkout for every candidate.
  - **6.C** - Full clone for every candidate.
  - **6.D** - Contents API first, clone only for deep audits.
- **Recommendation:** **D** - Known files cover metrics; clone fallback handles historical formats and forensic views.
- **Alt:** **A** - Contents-only is best if MVP avoids deep audits.

</details>

<details>
<summary><strong>7. Which GitHub API style should dominate?</strong></summary>

- **Why it matters:** API choice controls pagination cost, shape stability, and query complexity.
- **Options:**
  - **7.A** - REST only, modeled after org-journey.
  - **7.B** - GraphQL only for repo, PR, topic, and file metadata.
  - **7.C** - REST for contents, GraphQL for PR and repo search.
  - **7.D** - Shell out to `gh` for everything.
- **Recommendation:** **C** - REST fits raw files; GraphQL reduces PR pagination and supports richer org queries.
- **Alt:** **A** - REST-only copies org-journey patterns and is easier for a first build.

</details>

<details>
<summary><strong>8. What is the AI-written PR attribution rule?</strong></summary>

- **Why it matters:** Mislabeling human PRs as AI-written will destroy trust.
- **Options:**
  - **8.A** - Author login is Claude, Devin, Codex, or ralph bot.
  - **8.B** - PR body or commit footer contains ralph or agent marker.
  - **8.C** - Branch, author, labels, body, and commit trailers feed confidence score.
  - **8.D** - Manual CSV of known AI PR numbers.
- **Recommendation:** **C** - Use graded confidence; tool identities and conventions change across teams.
- **Alt:** **B** - Marker-only is simpler if ralph PR bodies always include a durable footer.

</details>

<details>
<summary><strong>9. How should ambiguous AI PRs display?</strong></summary>

- **Why it matters:** Binary labels hide uncertainty and invite bad conclusions.
- **Options:**
  - **9.A** - Exclude from AI counts.
  - **9.B** - Count as human.
  - **9.C** - Show as `suspected AI` with confidence and reasons.
  - **9.D** - Let users manually reclassify and persist overrides.
- **Recommendation:** **C** - Separating known and suspected keeps metrics honest without throwing away signal.
- **Alt:** **D** - Overrides help if team leads are willing to curate data.

</details>

<details>
<summary><strong>10. Which AI agents must first release recognize?</strong></summary>

- **Why it matters:** Agent taxonomy affects filters, charts, and attribution confidence.
- **Options:**
  - **10.A** - Ralph only.
  - **10.B** - Claude, Devin, Codex, and ralph.
  - **10.C** - Any bot account plus configurable alias file.
  - **10.D** - B plus configurable aliases and service-account exclusions.
- **Recommendation:** **D** - Matches current workspace and borrows org-journey's alias and non-person filtering idea.
- **Alt:** **B** - Fixed list is adequate if org conventions are stable.

</details>

<details>
<summary><strong>11. How should completed epics be inferred?</strong></summary>

- **Why it matters:** Epic completion has weaker evidence than PR merge counts.
- **Options:**
  - **11.A** - Approved PRDs in `.workbench-state/approved.json`.
  - **11.B** - All downstream artifacts approved for a PRD.
  - **11.C** - Ralph PRs merged for all fix_plan tasks tied to PRD.
  - **11.D** - Jira status when API is configured, otherwise local evidence tiers.
- **Recommendation:** **D** - Jira is source of truth, but local tiers keep Lens useful without Jira credentials.
- **Alt:** **C** - PR merge evidence is strongest if Jira is out of scope.

</details>

<details>
<summary><strong>12. Which artifact metrics matter first?</strong></summary>

- **Why it matters:** Counting files rewards volume, not quality or pipeline progress.
- **Options:**
  - **12.A** - Counts by artifact type and status.
  - **12.B** - Lifecycle funnel: draft, published, approved, rejected.
  - **12.C** - Age, grill receipt, precision flag, target repo coverage.
  - **12.D** - B and C together.
- **Recommendation:** **D** - Funnel plus quality signals shows adoption and process health.
- **Alt:** **B** - Lifecycle funnel alone is the clearest MVP chart.

</details>

<details>
<summary><strong>13. What artifact source should Lens trust?</strong></summary>

- **Why it matters:** Files and ledgers can drift, especially after manual edits.
- **Options:**
  - **13.A** - Frontmatter in product, design, engineering, and QA paths.
  - **13.B** - `.workbench-state/*.json` ledgers only.
  - **13.C** - Both, with drift reported as a finding.
  - **13.D** - Run workbench validators remotely on every repo.
- **Recommendation:** **C** - Files show inventory; ledgers show lifecycle truth; mismatches are valuable adoption signals.
- **Alt:** **B** - Ledger-only avoids parsing errors but misses draft work.

</details>

<details>
<summary><strong>14. Should Lens report template drift?</strong></summary>

- **Why it matters:** Outdated workbenches can produce bad downstream artifacts and bad metrics.
- **Options:**
  - **14.A** - Yes, compare `.workbench-state/template-version.json` to template latest.
  - **14.B** - No, adoption metrics only.
  - **14.C** - Only show drift when it affects artifact schema.
  - **14.D** - Show version, age, and upgrade recommendation per workbench.
- **Recommendation:** **D** - Version drift explains failures and gives owners a concrete next action.
- **Alt:** **A** - Version comparison is enough if recommendation logic waits.

</details>

<details>
<summary><strong>15. Should Lens inspect registered code repos?</strong></summary>

- **Why it matters:** Workbench health may require code repo PRs, not just workbench artifacts.
- **Options:**
  - **15.A** - No, workbench repos only.
  - **15.B** - Yes, repos listed in `project.conf` only.
  - **15.C** - Yes, all org repos touched by AI PRs.
  - **15.D** - Start with workbench repos, add registered code repo PR metrics.
- **Recommendation:** **D** - Artifact adoption and AI PR output need different repo scopes but share workbench routing.
- **Alt:** **B** - Registered code repos are enough if PR metrics are required in MVP.

</details>

<details>
<summary><strong>16. How should `project.conf` be parsed?</strong></summary>

- **Why it matters:** Shell-style config is easy to misparse with ad hoc string splitting.
- **Options:**
  - **16.A** - Parse with a small zsh subprocess and JSON export.
  - **16.B** - Write a Python parser for the needed keys.
  - **16.C** - Ask workbench to expose `wb.info --json` first.
  - **16.D** - Use regexes and accept edge-case failure.
- **Recommendation:** **B** - Lens must work without executing remote repo code; parse only stable fields and report unknown lines.
- **Alt:** **C** - A JSON command would be cleaner, but it creates a dependency on template changes.

</details>

<details>
<summary><strong>17. What dashboard build mode is MVP?</strong></summary>

- **Why it matters:** Runtime mode changes hosting, caching, credentials, and UX.
- **Options:**
  - **17.A** - Local CLI fetches data, writes static dashboard.
  - **17.B** - Hosted app with scheduled GitHub App ingestion.
  - **17.C** - Local server with live API calls per page view.
  - **17.D** - CLI fetch plus optional local dev server preview.
- **Recommendation:** **D** - Matches env-flag local run, keeps credentials local, and still offers app-like UX.
- **Alt:** **A** - Static-only is simpler and follows org-journey closely.

</details>

<details>
<summary><strong>18. Where should credentials live?</strong></summary>

- **Why it matters:** Org-wide repo and PR access is sensitive.
- **Options:**
  - **18.A** - `GITHUB_TOKEN` environment variable only.
  - **18.B** - GitHub CLI auth token via `gh auth token`.
  - **18.C** - GitHub App installation token.
  - **18.D** - Support env token now, app token later.
- **Recommendation:** **D** - Env token fits local runs; app token fits scheduled hosted mode without user PAT sprawl.
- **Alt:** **A** - Env-only keeps first release small.

</details>

<details>
<summary><strong>19. What data should be stored locally?</strong></summary>

- **Why it matters:** Repo metadata can reveal project names, team behavior, and delivery cadence.
- **Options:**
  - **19.A** - Raw API responses and normalized data.
  - **19.B** - Normalized JSON only.
  - **19.C** - Aggregated metrics only.
  - **19.D** - Configurable: raw for debug, normalized by default.
- **Recommendation:** **D** - Debuggability needs raw snapshots sometimes; default should minimize sensitive data.
- **Alt:** **B** - Normalized-only is a good default if debug snapshots are omitted.

</details>

<details>
<summary><strong>20. How should rate limits be handled?</strong></summary>

- **Why it matters:** Org scans can hit API limits and silently bias charts.
- **Options:**
  - **20.A** - Fail fast when remaining budget is low.
  - **20.B** - Back off and resume after reset.
  - **20.C** - Incremental cache with ETags and resume checkpoints.
  - **20.D** - B plus C.
- **Recommendation:** **D** - Backoff prevents failure; caching prevents repeated scans from burning budget.
- **Alt:** **C** - Cache-first can ship before full retry orchestration.

</details>

<details>
<summary><strong>21. How fresh must dashboard data be?</strong></summary>

- **Why it matters:** Freshness drives cache invalidation and user expectations.
- **Options:**
  - **21.A** - On-demand only; user clicks refresh.
  - **21.B** - Daily scheduled scan.
  - **21.C** - Hourly scheduled scan.
  - **21.D** - Show last fetched time and support manual refresh first.
- **Recommendation:** **D** - Manual refresh plus timestamp avoids stale-data confusion and defers scheduling.
- **Alt:** **B** - Daily is right once hosted mode exists.

</details>

<details>
<summary><strong>22. What is the primary visualization grammar?</strong></summary>

- **Why it matters:** Pretty charts can obscure action if visual hierarchy is wrong.
- **Options:**
  - **22.A** - Executive scorecards and trend lines.
  - **22.B** - Funnel charts for lifecycle and PR flow.
  - **22.C** - Workbenches table with drill-down detail.
  - **22.D** - Overview scorecards, funnel, then workbench drill-down.
- **Recommendation:** **D** - Start broad, show flow, then let owners inspect causes.
- **Alt:** **C** - A table-first MVP is easiest to validate with real users.

</details>

<details>
<summary><strong>23. Which org-journey concepts should carry over?</strong></summary>

- **Why it matters:** The inspiration repo is commit-centric, while Lens is workflow-centric.
- **Options:**
  - **23.A** - Static HTML consuming precomputed `data.json`.
  - **23.B** - Bot filtering, aliases, heatmaps, timelines, and author modals.
  - **23.C** - Repo list seed file and threaded fetcher.
  - **23.D** - A and B, adapted from commits to workbench events.
- **Recommendation:** **D** - Static data and rich precomputed views fit local Lens without copying commit vanity metrics wholesale.
- **Alt:** **A** - Static JSON architecture alone is enough for first release.

</details>

<details>
<summary><strong>24. Should Lens include fun facts?</strong></summary>

- **Why it matters:** Playful views can help adoption or trivialize governance data.
- **Options:**
  - **24.A** - No, only operational metrics.
  - **24.B** - Yes, but rename to adoption highlights.
  - **24.C** - Only in a secondary section below action items.
  - **24.D** - Yes, copy org-journey style directly.
- **Recommendation:** **C** - Highlights can motivate, but action items must stay first.
- **Alt:** **A** - Strict operational tone fits governance dashboards.

</details>

<details>
<summary><strong>25. What is the default time window?</strong></summary>

- **Why it matters:** Long histories hide current adoption changes.
- **Options:**
  - **25.A** - Last 30 days.
  - **25.B** - Last 90 days.
  - **25.C** - All time, with filters.
  - **25.D** - Last 90 days default, all-time toggle.
- **Recommendation:** **D** - 90 days catches an epic cycle without burying recent movement.
- **Alt:** **B** - 90-day only is simpler if all-time trends wait.

</details>

<details>
<summary><strong>26. How should team ownership be derived?</strong></summary>

- **Why it matters:** Without ownership, findings become unactionable org trivia.
- **Options:**
  - **26.A** - CODEOWNERS in workbench repo.
  - **26.B** - Created-by metadata in `project.conf`.
  - **26.C** - GitHub repo collaborators and teams.
  - **26.D** - Use all signals, report confidence and missing owners.
- **Recommendation:** **D** - Ownership data is messy; confidence prevents false accountability.
- **Alt:** **A** - CODEOWNERS is the first useful signal from init.

</details>

<details>
<summary><strong>27. Which risks need first-class UI warnings?</strong></summary>

- **Why it matters:** Bad metrics can push teams into gaming workbench usage.
- **Options:**
  - **27.A** - Attribution uncertainty.
  - **27.B** - Missing Jira, stale scans, and template drift.
  - **27.C** - Ledger and file drift.
  - **27.D** - All of the above as data quality badges.
- **Recommendation:** **D** - Every chart needs visible data-quality context or users over-trust it.
- **Alt:** **B** - Stale scans and missing Jira are the most user-visible warnings.

</details>

<details>
<summary><strong>28. Should Lens write back to GitHub?</strong></summary>

- **Why it matters:** Write actions turn a reporting app into an ops tool with higher blast radius.
- **Options:**
  - **28.A** - No writes in MVP.
  - **28.B** - Open issues for adoption blockers.
  - **28.C** - Add topics to missing workbench repos.
  - **28.D** - Export recommendations only; humans apply them.
- **Recommendation:** **A** - Read-only preserves trust and avoids accidental org changes.
- **Alt:** **D** - Exported recommendations help action without write permissions.

</details>

<details>
<summary><strong>29. How should PRDs be split for workbench-lens?</strong></summary>

- **Why it matters:** One huge PRD will block parallel agents and mix concerns.
- **Options:**
  - **29.A** - One PRD for the whole product.
  - **29.B** - Three PRDs: discovery/ingestion, analytics model, dashboard UX.
  - **29.C** - Five PRDs: add attribution, security, and hosting separately.
  - **29.D** - Four PRDs: ingestion, attribution, analytics, dashboard.
- **Recommendation:** **D** - Four slices map to independent agent work while preserving product cohesion.
- **Alt:** **B** - Three PRDs are enough if attribution stays inside analytics.

</details>

<details>
<summary><strong>30. Which PRD should be built first?</strong></summary>

- **Why it matters:** Wrong sequencing can create UI work before data semantics are stable.
- **Options:**
  - **30.A** - Dashboard UX first.
  - **30.B** - Workbench discovery and inventory first.
  - **30.C** - AI PR attribution first.
  - **30.D** - Analytics aggregation first.
- **Recommendation:** **B** - Everything depends on reliable workbench identity and normalized inventory.
- **Alt:** **D** - If discovery is trivial, aggregation can expose schema gaps fast.

</details>

<details>
<summary><strong>31. What should be explicitly out of scope for MVP?</strong></summary>

- **Why it matters:** Clear exclusions protect the first build from becoming a platform.
- **Options:**
  - **31.A** - Jira integration, hosted scheduler, write-back actions, billing ROI.
  - **31.B** - All code repo PR metrics.
  - **31.C** - All artifact quality scoring.
  - **31.D** - Configurable repo prefixes.
- **Recommendation:** **A** - These are valuable but not needed to prove workbench discovery and dashboard utility.
- **Alt:** **B** - Code repo PR metrics can wait only if artifact metrics satisfy the user.

</details>

<details>
<summary><strong>32. How should success metrics avoid surveillance framing?</strong></summary>

- **Why it matters:** Teams may resist if Lens feels like individual monitoring.
- **Options:**
  - **32.A** - No individual contributor ranking.
  - **32.B** - Show team and workbench aggregates by default.
  - **32.C** - Hide names unless user opens detail.
  - **32.D** - B plus no leaderboard semantics.
- **Recommendation:** **D** - Workbench health matters; individual ranking invites gaming and morale issues.
- **Alt:** **B** - Team aggregate default is the minimum acceptable safeguard.

</details>

<details>
<summary><strong>33. What testing strategy belongs in PRDs?</strong></summary>

- **Why it matters:** This project depends on API fixtures and parser correctness more than UI snapshots.
- **Options:**
  - **33.A** - Unit tests for parsers and metric reducers.
  - **33.B** - Contract fixtures for GitHub API shapes.
  - **33.C** - Golden dashboard data snapshots.
  - **33.D** - All three, with fake org fixtures.
- **Recommendation:** **D** - Parsers, API shape, and reducer output must be pinned before visual trust is possible.
- **Alt:** **A** - Parser and reducer tests are the minimum first-release gate.

</details>

<details>
<summary><strong>34. What privacy boundary must be in the first PRD?</strong></summary>

- **Why it matters:** Local scans may expose private org names and PR metadata.
- **Options:**
  - **34.A** - No secrets in logs or generated files.
  - **34.B** - Redact repo names by config option.
  - **34.C** - Keep data local unless hosted mode is enabled.
  - **34.D** - A and C as mandatory, B optional.
- **Recommendation:** **D** - Credential safety and local-only data are non-negotiable; redaction helps demos.
- **Alt:** **A** - Secret hygiene alone is the minimum gate.

</details>

<details>
<summary><strong>35. Where should repo prefix configuration live?</strong></summary>

- **Why it matters:** Discovery must survive the rename from `wb-` to `workbench-` without code edits.
- **Options:**
  - **35.A** - `workbench-lens` project config with `repo_prefixes` per org.
  - **35.B** - Environment variable only, like `WORKBENCH_REPO_PREFIXES`.
  - **35.C** - Hardcode `wb-` and `workbench-` defaults.
  - **35.D** - Config file defaults, environment override, CLI override.
- **Recommendation:** **D** - Config is durable; env and CLI support local one-off scans and CI without edits.
- **Alt:** **A** - Config-only is adequate if local scripts are the only execution mode.

</details>

---

## Answer key

Pick exactly one of three ways to reply. Paste the chosen block back into chat verbatim.

### Option 1 - Accept all my recommendations

```text
accept all my recommendations
```

Alias:

```text
ACCEPT_ALL_RECOMMENDATIONS
```

### Option 2 - Accept all my alt recommendations

```text
accept all my alt recommendations
```

Alias:

```text
ACCEPT_ALL_ALT_RECOMMENDATIONS
```

For any question where Alt is `n/a`, the agent will fall back to the primary recommendation and flag it in the summary.

### Option 3 - Copy/paste this in the chat after reading it back to the agent

Replace each `?` with the option letter you want. One question per line.

```text
1: ?
2: ?
3: ?
4: ?
5: ?
6: ?
7: ?
8: ?
9: ?
10: ?
11: ?
12: ?
13: ?
14: ?
15: ?
16: ?
17: ?
18: ?
19: ?
20: ?
21: ?
22: ?
23: ?
24: ?
25: ?
26: ?
27: ?
28: ?
29: ?
30: ?
31: ?
32: ?
33: ?
34: ?
35: ?
```

You can mix and match: copy this block, fill the ones you have opinions on, and write `rec` or `alt` for the rest.

## Resolved answers

Answered at: 2026-06-04T16:24:27+05:30

- **1:** **rec -> B** - What is the first release decision-maker?
- **2:** **rec -> D** - What outcome proves the product works?
- **3:** **rec -> D** - Which repo discovery contract is authoritative?
- **4:** **rec -> A** - Which remotes should first release scan?
- **5:** **rec -> C** - How should Lens prove a repo was created from `init.wb`?
- **6:** **rec -> D** - How should repository contents be fetched?
- **7:** **rec -> C** - Which GitHub API style should dominate?
- **8:** **rec -> C** - What is the AI-written PR attribution rule?
- **9:** **rec -> C** - How should ambiguous AI PRs display?
- **10:** **rec -> D** - Which AI agents must first release recognize?
- **11:** **rec -> D** - How should completed epics be inferred?
- **12:** **rec -> D** - Which artifact metrics matter first?
- **13:** **rec -> C** - What artifact source should Lens trust?
- **14:** **rec -> D** - Should Lens report template drift?
- **15:** **rec -> D** - Should Lens inspect registered code repos?
- **16:** **rec -> B** - How should `project.conf` be parsed?
- **17:** **rec -> D** - What dashboard build mode is MVP?
- **18:** **rec -> D** - Where should credentials live?
- **19:** **rec -> D** - What data should be stored locally?
- **20:** **rec -> D** - How should rate limits be handled?
- **21:** **rec -> D** - How fresh must dashboard data be?
- **22:** **rec -> D** - What is the primary visualization grammar?
- **23:** **rec -> D** - Which org-journey concepts should carry over?
- **24:** **rec -> C** - Should Lens include fun facts?
- **25:** **rec -> D** - What is the default time window?
- **26:** **rec -> D** - How should team ownership be derived?
- **27:** **rec -> D** - Which risks need first-class UI warnings?
- **28:** **rec -> A** - Should Lens write back to GitHub?
- **29:** **rec -> D** - How should PRDs be split for workbench-lens?
- **30:** **rec -> B** - Which PRD should be built first?
- **31:** **rec -> A** - What should be explicitly out of scope for MVP?
- **32:** **rec -> D** - How should success metrics avoid surveillance framing?
- **33:** **rec -> D** - What testing strategy belongs in PRDs?
- **34:** **rec -> D** - What privacy boundary must be in the first PRD?
- **35:** **rec -> D** - Where should repo prefix configuration live?
