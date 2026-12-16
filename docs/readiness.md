# Release checklist

1. Baseline ce210bf, fix/profile-ci-evidence. The workspace is an exported copy. Remote changes go to a separate branch. The Mac working tree is not accessible. Existing local changes in prompts and architecture must be preserved.
   - Mail, ATS feeds, SQLite, replay, matching cache, manual status receipts, PDF extraction checks, archive and classic targeted edits exist.
   - Direct mode had unstructured feedback and whole-pair retries. Flat evidence scoring could rank Swift fixes above app ownership. No version-bound approval or browser filler.
   - 163 tests passed offline on Python 3.12.16. Locked Python 3.13 environment unavailable here (offline scipy wheel missing).
   - Benchmark supplied by owner, 20261216-153008-878364. Sol/Terra, three jobs, eight calls, $0.1957949 estimated excluding matching, 157.18 seconds, 2/3 accepted. Frontend 89 blocked for invented feature origin, Mobile 91, Platform 92. Human review found ambiguous launch wording and ordering. GPT-5.4/Terra 1/3, nine calls, $0.2229811. These are historical token estimates, not invoices.
2. Isolate direct model defaults and connect citations.
3. Rank accomplishments and control scope.
4. Bound edits, review independently, preserve original.
5. Checkpoint failures and bind approval to immutable files.
6. Guard discovery and support verified manual form completion.
7. Exercise regressions and compare against Sol.
8. Document release gates and rollout.

Phases 2 and 3. Direct writer and reviewer use the exact IDs exercised by the owner. Matching and classic defaults are unchanged. Connected activity hints group source IDs by entry, context and theme, with overlapping facets. They do not prove project identity, seniority or duration. Original IDs remain authoritative. 163 legacy tests passed after ranking changes.

Phases 4 and 5. Direct review uses structured findings with unique quotes. A single optional repair can precede or follow review. No automatic second whole pair. Failed factual review stays in staging even after a patch. An unreviewed patch requires human inspection, and scores refer to the original. Replaying a cached response costs zero new calls. Stage logs under Run.json retain private model output, IDs, prompt hashes and measured tokens. Keep data and applications private. Tests cover failed rendering followed by replay and rejected invented patches.

Phase 6. Public board GET cache and per-host backoff, manual decision keyed to exact artifacts, receipt lock, read-only job check, assisted contact entry. 174 tests discovered, 173 passed, one browser fixture skipped (installed chromium launcher lacks its binary). Form adapter mock passed. Legacy recording retained. No actual portal, email or submission contacted.

## Release candidate, phases 7 and 8

Run from the existing project directory with its private profile, database and .env. No database reset or migration required. Fetch origin and switch to feat/application-readiness. Git will stop on conflicting local edits. Do not force checkout. Restore the former branch to roll back code. Receipts and generated files stay local.

    uv sync --locked --python 3.13
    uv run --locked python -m unittest discover -s tests
    uv run --locked python -m job_agent.web_dashboard

Use the dashboard's direct generation button. Batch generation skips existing applications. Explicit regeneration requests a fresh draft. Matching remains cached separately and can cost another call on a cache miss. The older classic and CLI application paths remain available and have different checks. The new defaults apply to direct mode.

### Flow and limits

Apple Mail and approved feed sources → normalization, cached discovery and duplicate checks → existing match → local evidence groups → one joint writer response → deterministic checks and temporary render → one independent review → optional exact-span repair → final checks → versioned draft → human approval → manual submission and receipt.

The direct workflow uses direct_writer and direct_reviewer in config/settings.toml. The normal target is two calls plus matching when required. A local field correction OR a post-review correction can take the third call. Set direct.max_calls to 2 to disable paid repairs. direct.min_score defaults to 80. The default per-draft stop threshold is USD 0.15. Zero disables the dollar threshold. Token estimates use local rates and cache counts. The last call may overshoot. Check provider billing for actual charges. Discovery settings control the public board response cache, host pause and retry for web searches in the dashboard. No automatic CAPTCHA or login handling.

Private outputs live under applications. The history snapshot contains job, current, review and internal. See Source.json (source and hashes), Run.json (state, responses, call counts and usage), Validation.json (scan and omitted source IDs), Evidence.json, Editorial.json and Quality.json. Before.json and Patch.json describe targeted changes. Issue severity is independent of the numerical score. Major edits still require human confirmation. Unsupported claims stay blocked even after an automatic patch. Never send files from .staging. Review failed runs there. Rerun after a transient fault using unchanged input to reuse cached responses in data/direct-recovery. A different day, prompt or profile can invalidate recovery. Recovery is scoped to the direct generation phase, not atomic across the later dossier and archive steps. Deleting the cache forfeits reuse. Keep these directories private.

### Approval and optional contact entry

Review both current PDFs and the quality report. Then use the module below, replacing JOB_ID with the numeric ID. This is separate from the older job-agent approve command for imported descriptions.

    uv run python -m job_agent.approve JOB_ID

APPROVO binds the decision to the exact PDFs and snapshot. RIFIUTO records rejection. An edited PDF or new version requires a fresh decision. Verify the posting is still open. To approve and open a supported form instead, use the following optional extra, only on portals where assisted entry is permitted.

    uv run --with playwright python -m playwright install chromium
    uv run --with playwright python -m job_agent.approve JOB_ID --fill

Only a standard jobs.ashbyhq.com company/UUID application path is supported. Navigation and typing share contact data with the site, which may autosave. The operator confirms the destination and data first. Only unique visible empty Name, Email and Phone fields are filled. Other fields, files, authentication, legal declarations, work eligibility, relocation and salary require manual input. If the site is unsupported, complete it yourself. The agent has no submit action. After the site confirms your manual submission, record it once in the dashboard. The guard checks job ID, URLs and normalized company/title/description. It cannot detect unrecorded external submissions or all syndicated duplicates. Receipt locking uses POSIX flock (Mac/Linux).

### Benchmark

    uv run python -m job_agent.readiness_benchmark --out data/matrix.json
    uv run python -m job_agent.compare_direct --sol-only
    uv run python -m job_agent.compare_direct --sol-only --live --budget 0.30

First command checks ten synthetic role descriptions locally. It measures retrieval, not hiring outcomes. Use a fresh output name each time. Second checks the three real targets offline. Third is paid and sends job and candidate evidence to OpenAI. Feed explicit numeric IDs if defaults are missing. The run is isolated under data/direct-comparison. It skips matching. Only compare like-for-like job text, candidate evidence and model settings. An old run without input hashes cannot prove identical inputs.

    uv run python -m job_agent.readiness_benchmark --baseline data/direct-comparison/20261216-153008-878364 --candidate data/direct-comparison/NEW_RUN --out data/blind01

Share only the A/B folders privately with the reviewer. Keep the adjacent key file separate until scoring. Compare accuracy against evidence, ownership, relevance of first activities, user benefit, readability, platform scope, repeated ideas and willingness to send. Record independent judgments separately from model ratings. Include failed rows when comparing cost and calls. Only pairs with both documents enter blind review, including failed drafts where PDFs exist. Never submit blind benchmark material. Human-review flags are separate from accepted generation counts.

### Verification status

176 tests discovered, 175 passed and one optional Chromium fixture skipped. Includes two mocked HTTP responses through structured outputs, PDF rendering, archive, approval and invalidation on file change. Mock tokens are fixtures, not a measured cost. For the browser fixture use TEST_CHROMIUM set to an actual local Chromium executable and run the suite with uv run --with playwright. No real network is needed for the fixture.

Baseline Sol mean USD 0.065265 per attempted job and 2.67 calls. New live quality, latency, billing, average call count, real browser compatibility and interview outcomes are unverified. No paid calls made in this environment. No claim of semantic completeness or ATS certification. There is no automated submission. The current program does not enforce browser actions outside itself. Contact-only assisted entry, coarse theme grouping, conservative staging checks and advisory prose heuristics require human review. Full automatic semantic approval of patched claims is deliberately excluded. Validate on a Mac with the locked dependencies before rollout.

### Change map

- config/settings.toml, editorial.py and providers/metrics.py isolate model choices, handle costs and check for existing versions.
- generation/accomplishments.py, composition.py, cv.py and pdf.py handle evidence context, categories, ranking and layout.
- generation/direct.py, assurance.py and targeted.py implement contract checks, review, recovery and patches.
- ingestion/feed_cache.py and services/refresh.py handle public cache, deduplication and cooldowns.
- approve.py, services/approval.py, tracking.py, dashboard_tasks.py and dashboard.html handle decisions, contact entry and receipts.
- compare_direct.py, readiness_benchmark.py, tests/test_editorial.py and tests/test_readiness.py implement evaluation and regression cases.

Future work in priority order: evaluate correction precision on independently labeled job/profile pairs, extend verified form adapters with portal-specific tests, measure interview outcomes by role over a longer interval.

### Compatibility with earlier direct drafts

When Source.json and Run.json are absent, approval checks the original direct Quality.json, Job.json and full description, CV_coverage.json profile hash, Evidence.json citations and archived PDF text against the underlying CV and letter. No metadata is backfilled. If anything is missing or stale, regenerate through the dashboard. Historical approval does not mean the latest reviewer has validated the content. Recheck all facts.

To inspect the original Sol output locally after a failed benchmark:

    uv run python -m job_agent.replay_direct data/direct-comparison/20261216-160058-347508

Only the original joint draft is replayed. No API call, submission or promotion occurs. Outputs in data/local-replay are diagnostics only.
