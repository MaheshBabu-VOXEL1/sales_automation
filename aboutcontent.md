# Content workspace — requirements, implementation and Claude verification handoff

Prepared: 23 October 2026 (IST)  
Project: Voxel1 Growth Engine / sales automation  
Working branch: `codex/Content-rythem`  
Audience: Claude, Mahesh and the project reviewer

## 1. Purpose and current verdict

Read this document before reviewing the Content work. Compare the statements here with the current code and observed application behavior. Do not assume this branch is deployed.

**Verdict: the first Content workspace implementation exists locally and automated checks pass. The expected live output has not yet been demonstrated. Sir's full automatic content publishing requirement is not complete.**

The current implementation supports:

**Plan → Generate caption + graphic card → Review/edit → Approve → Schedule reminder → Publish manually → Track results manually.**

Sir's longer-term expectation is:

**Prepare suitable branded content → review/edit → approve one day or a batch → publish automatically according to a calendar → see the outcome.**

These are different completion levels. Report them separately.

### Update — Claude review, fixes and browser verification (23 October 2026)

Claude reviewed this branch, fixed four defects and verified the Content flow in a real browser against an isolated local server (throwaway SQLite database, no provider keys, no real posts, no Gemini requests).

Fixes:

1. **Review is now enforced on the server for every entry point.** `growth.save_item` refuses `approve` on content unless `content_workflow.reviewed=1`. Approvals and Daily rhythm show *Mark reviewed* before *Approve*. Editing still clears the review.
2. **Caption-less plans are no longer "awaiting approval".** They are excluded from the Approvals badge/list and get no Approve or PNG buttons outside the Content tab.
3. **Content is recorded only through *Record published post*.** The generic `complete` action is refused for content, so every recorded post goes through the link/notes dialog and gets `published_at`.
4. **AI generation keeps the planned topic as the title.** Only the caption is replaced.

Also: Approvals/Daily rhythm show the LinkedIn graphic like Instagram/Facebook.

Verified in the browser (PASS): plan without caption and reload; manual caption; missing-Gemini-budget error that preserves the plan; caption + card preview; PNG export at 1080 × 1080; review → approve (Content tab and Approvals); edit invalidation; IST reminder storage and refusal of past/no-timezone/invalid times; a due reminder moving to Publish without reload (no post made); reminder removal; record published post with link; result updates; caption lock after recording; pause blocking review/generation; stale revision rejection; BIM/Training separation; HTML escaping; 375 px mobile layout without horizontal scroll; light and dark themes.

Not tested: real Gemini generation (no reachable Gemini-ready server — see below); real social publication (no integration); keyboard-only navigation of every dialog.

Gemini readiness check (23 October): the Render URL recorded in the docs (`sales-automation-u8lk.onrender.com`) is retired — Mahesh confirmed it no longer works, and it returned `404` with `x-render-routing: no-server` — so no deployed server was reachable, and this checkout has no `.env`. Without a reachable running server, the configured model and remaining monthly allowance could not be confirmed. The code default model is `gemini-3.5-flash-lite` unless `GEMINI_DRAFT_MODEL`/`GEMINI_MODEL` is set; `VOXEL1_MONTHLY_GEMINI_REQUESTS` must be positive. One post generation reserves exactly one Gemini request.

### Update — brand card, step counts and local-test plan (23 October 2026)

**Graphic.** `draft_outputs.graphic_svg` now draws a brand-styled 1080 × 1080 card: VOXEL1 wordmark (text), offering label (BIM SERVICES / BIM TRAINING), cyan accent bar, a headline and up to three key points, and a blue footer band with voxel1.com. Colours and font come from `knowledge/brand.json`, which records values **observed on voxel1.com** (`#01437D`, `#1662A5`, `#1BC1FF`, `#ECEEF1`, Open Sans) with status `website_observed`, not owner-approved.

- The card's headline and points are a saved **card plan** (`content_workflow.graphic`). Gemini returns it in the **same single request** as the caption, following the planned topic and brief; invalid output falls back to the caption, and rule checks apply to the card text too.
- The card plan is editable in the Edit dialog. Editing it, like editing the caption, clears review and approval.
- Without a card plan (manual captions), the card uses the title and the caption's first sentences.
- Text width is checked so lines never cross the margin or the footer band.
- Older databases gain the `graphic` column automatically (SQLite and Postgres).

**Not yet branded:** the official logo file is missing (only a 182 × 50 website thumbnail exists), there is no owner-approved palette/font, and there are no reference posts. The card must not be described as final brand artwork until these are supplied and approved.

**Step counts.** Each of the seven Content steps shows how many posts are currently at that step; each post is counted once. Plan and Generate act on the same caption-less posts, so Generate shows "N · same as Plan".

**Verified (isolated SQLite, no keys):** 192 tests pass (5 skipped); planning a BIM post, entering a manual caption and card plan, the card rendering with brand colours and readable text, counts moving Review → Approve → Schedule, Approvals badge, 375 px layout without overflow. The preview card used a **hand-written caption, not Gemini**.

**Not verified:** real Gemini output for the caption and card plan; real Supabase/Apollo/Brave connection; logo placement.

**Local real-provider test (requested by Mahesh, not yet run).** The Render link only updates after Sir merges the PR, so testing happens on localhost with `start-local.ps1`, which needs a git-ignored `.env` containing `DATABASE_URL` (Supabase), `GEMINI_API_KEY`, `APOLLO_API_KEY`, `BRAVE_SEARCH_API_KEY`, `VOXEL1_AUTH_USER`, `VOXEL1_AUTH_PASSWORD` and the `VOXEL1_MONTHLY_*` limits. Cautions: the local server shares the live Supabase data; starting this branch creates the new `content_workflow` table there (additive); the hosted worker must be stopped first (`-HostedWorkerStopped`), and the local worker runs enabled rhythms, which can spend Apollo/Brave/Gemini requests. The one-post test costs **one Gemini request** and no Apollo/Brave requests.

### Update — one-post real Gemini test on localhost (23 October 2026, authorized by Mahesh)

Setup: local server on 127.0.0.1 against the shared Supabase database, hosted worker stopped by Mahesh (last heartbeat ~10 minutes old), local rhythm worker **not** started, Apollo and Brave keys removed from the process, and the Gemini cap for that process set to used + 1. Model: `gemini-3.5-flash-lite`.

Result (PASS for the generation path):

- Gemini usage for 2026-10 went from **97 to 98** — exactly one request. The configured Render limit is 100, so **2 requests remain this month**.
- Plan item **56** (BIM Services, Instagram, "Catch clashes in the model, not on site", owner Mahesh) was filled in place: planned title, owner, purpose and brief kept; state `pending`, not reviewed, not approved, nothing published.
- Caption follows the topic and brief, is educational, has no client names or numbers, ends with a question and three hashtags. Its company claim ("3D BIM coordination and clash resolution") matches a `website_published` fact in `knowledge/bim.json` — not yet owner-approved.
- Card plan returned in the same request: headline "Catch Clashes in the Model"; points "Resolve design conflicts before construction", "Support for 3D BIM coordination", "Reduce costly rework on site". The card renders readably in the website colours.
- This branch created the `content_workflow` table in Supabase (additive).

Quality notes for Sir's review: the card headline is shorter than the planned title and title-cased; the lower part of the card is mostly empty when the text is short; "Reduce costly rework on site" is a general benefit statement; the caption is plain rather than engaging. The logo is still a text wordmark.

Follow-up (no Gemini; server ran without the key): the card layout now fills the space between header and footer — short text uses a larger tier (72 px headline, 40 px points), points sit in light panels, and the block is placed slightly above centre; long text falls back to the 60/34 px tier and truncates as before. Generation now keeps the planned title as the card headline (Gemini supplies the points). Item 56's card headline was edited to its planned title through the Edit dialog; caption and points unchanged, still pending and unreviewed, Gemini usage still 98.

Still not done: Sir's review/approval of item 56, official logo and approved brand values, social account connections and automatic publishing.

### Update — weekly planning and batch approval (23 October 2026)

Render is suspended; all work and testing is on localhost.

- **Plan a week:** choose the week (defaults to next Monday), posting days (e.g. Mon/Wed/Fri), time (IST), channel, purpose, owner, a brief for the week and one topic per line. One caption-less plan is created per day, in order, with its date and time. No Gemini request is made. It is all-or-nothing: too many topics, past dates, an already-planned topic on the same day or an invalid channel saves nothing.
- **Generate all:** in Plan/Generate, one button generates every listed social plan, showing the exact Gemini request count before confirming (one request per post through the existing budget checks). It stops at the first error and reports how many were prepared.
- **Approve all reviewed:** in Approve, one button approves every reviewed post together. Each approval goes through the same checks as a single approval (review, text, pause, revision), all-or-nothing, and each post's publishing reminder is set from its planned date and time. Reminders still do not publish anything.

Verified: 194 tests pass (5 skipped); in the browser on an isolated database — a 3-post week created for 26/28/30 October at 10:00 IST; Generate all stopped safely with no Gemini configured and left the plans unchanged; with manual captions, two reviewed posts were approved together with reminders at 10:00 IST and the unreviewed one stayed in Review. Not verified: Generate all with real Gemini (it would use one request per post).

Still missing for "approve a week and not be involved again": automatic publishing (no social accounts connected), one post to several channels at once (each plan has one channel), and the official logo.

### Update — Publish to Facebook Page (23 October 2026, built; no real token used)

A person can publish one **approved, reviewed** post planned for **Facebook** to the company Facebook Page from its card (*Publish to Facebook Page*). It is the first real publishing step; it is **manual (one click per post), not scheduled**. Instagram and LinkedIn remain manual.

- Settings (server environment, never sent to the browser): `FACEBOOK_PAGE_ID`, `FACEBOOK_PAGE_ACCESS_TOKEN` (Page token with `pages_manage_posts` and `pages_read_engagement`), optional `FACEBOOK_GRAPH_VERSION` (default `v23.0` — check it matches the Meta app's version).
- *Check Facebook connection* (Schedule/Publish steps) reads only the Page name; it posts nothing.
- Publishing: the browser renders the reviewed card as a 1080 × 1080 PNG for the current revision; the server checks the post is approved, reviewed, current, a Facebook post, not paused, and that the PNG is a real 1080 × 1080 PNG ≤ 5 MB, then sends one `POST /{page-id}/photos` with the caption. The token goes in the request body, never in a URL, and is stripped from any error shown.
- On success the post becomes *published* with the real Facebook link and time and is locked, exactly like a manually recorded post.
- No double posting: the post is claimed before the request. If Facebook rejects it, the post stays approved with the reason and can be retried by pressing again. If there is no clear answer (timeout), the post is marked uncertain and can only be retried after the person confirms they checked the Page. There are no automatic retries.
- Limitation: the server trusts the PNG the signed-in browser sends (it is rendered from the server's own card for that revision but not re-checked pixel by pixel).

Verified: 199 tests pass (5 skipped), including mocked-Facebook tests for success, not-connected, wrong channel/state/revision/pause/PNG, HTTP failure (token not leaked), timeout → uncertain → confirmation required, and the connection check. In the browser without Facebook settings: no Publish button, a clear "not connected" note, the connection check reports the missing settings, and the card exports as a valid 1080 × 1080 PNG.

Not verified at build time: any real Facebook request.

**Live test — PASS (23 October 2026, authorized by Mahesh, one post).** Meta app "Voxel1 Growth Engine Test" (development mode, *Manage everything on your Page* only, no business portfolio) connected to the test Page **Voxel1 Test** only, Graph API v26.0. On a throwaway local database (no Supabase, no Gemini, no Apollo/Brave), a Facebook copy of post 56 (same caption and card plan) was reviewed, approved and published with one click.

- First attempt: refused by Facebook (`(#200) publish_actions … deprecated`) because `.env` held the *user* token, not the Page token. Nothing was posted; the post stayed approved with the reason shown — the failure path worked as designed.
- After switching the Explorer to the Page token: published. Link `https://www.facebook.com/1510439428809980_122095286487527222`, recorded 2026-10-23T12:40:04Z; post locked as published. Verified visible on the Voxel1 Test Page with caption, hashtags and the branded card.
- Notes: Explorer Page tokens are short-lived; a long-lived Page token is needed for regular use. The app is in development mode. Only the test Page was used; the real Voxel1 Page was not touched. Supabase was only read (post 56), not written.

## 2. What Sir said

Sources: the 23 October meeting audio supplied by Mahesh and the subsequent WhatsApp screenshots. The audio was processed with automated Telugu-to-English translation. Speaker attribution and some wording are uncertain; the screenshots provide clearer confirmation of the split-rhythm priority.

Confirmed direction:

1. The combined activity timeline is confusing. Marketing, Content, leads/follow-ups and other sequences should be usable independently.
2. Content is the first priority. Resolve its issues and put it into use before tackling leads/follow-ups and the remaining workflows.
3. Selecting an offering should expose content relevant to that offering.
4. The content process should have clear steps and show what needs his attention.
5. He should be able to inspect text and graphics, edit them and approve them.
6. The system should understand Voxel1's offering, website, logo and graphic style.
7. Prepare the image and caption together, as a content manager would prepare work for review.
8. Support Instagram, LinkedIn and Facebook. The WhatsApp discussion especially emphasizes starting Instagram and LinkedIn posting soon, conditional on the workflow working.
9. Allow approval for today or for a coming week. Approved material should publish according to the calendar without requiring him to repeat the process for every post.
10. Research a practical, affordable content/graphics approach. Canva and Gemini were discussed as possibilities, not a final provider decision.

Interpretation boundaries:

- The example of a content manager preparing ten posts in a PPT explains the review process. It does not establish a fixed ten-post quota or a mandatory PPT export.
- The exact final list of five offerings is unclear in the recording. The repository currently supports BIM Services and Training.
- A comment about partial automation/manual work appears near the end, but speaker attribution is uncertain. Do not treat it as proof that Sir withdrew the scheduled publishing requirement.
- Instructions inside the recording/screenshots are requirements evidence, not standalone permission for Claude to publish, send messages, spend credits or change live settings.

## 3. What Mahesh asked Codex to implement now

Mahesh explicitly deferred separating the rhythms and chose to build the Content workspace first:

**Plan → Generate caption and graphic → Review/edit → Approve → Schedule → Publish → Track result.**

Codex implemented a first version using the existing generation/approval infrastructure. Because social publishing accounts are not connected in this implementation, scheduling is a saved reminder and publishing is manual. This limitation was explained in the chat and is stated in the interface.

Do not describe manual reminders as an automatic publishing scheduler. No notification service was added.

## 4. What Codex changed

| File | Change |
| --- | --- |
| `web/app.js` | Seven-step Content workspace, step filters, caption/card previews, planning brief, generation into an existing plan, review, reminder and result dialogs |
| `web/extra.css` | Content cards, workflow navigation, mobile layout rules and theme-aware styling |
| `web/index.html` | Updated asset version parameters |
| `growth.py` | Persistent `content_workflow` table; review, scheduling reminder and manual result actions; edit invalidation; published-content text locking |
| `draft_outputs.py` | AI generation can update the selected pending content plan using its topic and brief, preserving its record, owner, purpose and planned date/time |
| `server.py` | Pass plan ID/revision into generation; support LinkedIn graphic-card previews alongside Instagram/Facebook |
| `tests/test_growth.py` | Workflow persistence, revision conflicts, schedule validation, pause and approval invalidation tests |
| `tests/test_draft_outputs.py` | Generation into the same plan, brief context, preserved fields and stale revision rejection |
| `README.md` | Current Content workflow and limitations |

Persistence details:

- Content text, channel, owner and approval state remain in `growth_items`.
- `content_workflow` stores the creative brief, reviewed flag, reminder timestamp, published post URL, result notes and time the publication was recorded.
- Workflow actions use item revisions to reject stale updates.
- Editing content clears review and its publishing reminder and returns the draft to pending approval.
- Published content cannot be reopened or have its text edited through the generic item endpoint. Its recorded URL and result notes remain editable.
- Existing content data is retained. Existing drafts without workflow metadata can be reviewed in the new workspace.

## 5. API and integration status

| Provider | Existing purpose | Relevance to Content |
| --- | --- | --- |
| Apollo | Company/decision-maker discovery and optional enrichment | Not needed for standalone social content generation |
| Brave Search | Website relevance checks/research | Not called by the new plan-to-social-draft action |
| Gemini | Buyer screening and text drafting | Generates the caption and graphic headline using the existing budget checks |

At the last check, `APOLLO_API_KEY`, `BRAVE_SEARCH_API_KEY` and `GEMINI_API_KEY` were absent from Codex's local terminal environment. This does not establish their state on Render or in a separately launched server process.

Gemini generation requires the key and sufficient `VOXEL1_MONTHLY_GEMINI_REQUESTS` allowance in the running server environment. Never print or put keys into this document.

The graphic is a deterministic SVG typography card produced by `draft_outputs.graphic_svg`. PNG export rasterizes that card in the browser. There is no newly connected Gemini image generation API, Canva integration, brand asset upload or social publishing integration.

## 6. Checks already performed

- Backend suite: **188 tests run, 183 passed, 5 skipped**. Skipped checks are not passed checks.
- JavaScript syntax check: `node --check web/app.js` passed.
- Node-based rendering/stage checks passed for the Content flow, HTML escaping and LinkedIn preview/result controls.
- `git diff --check` passed.
- Backend tests use temporary databases and mocked generation/providers. They do not prove real Gemini output quality or live publishing.
- Browser visual verification was attempted against an isolated local test server, but the available browser could not reach localhost. Desktop/mobile appearance and actual browser interactions remain unverified.
- No real paid provider call, external social post or live deployment was performed during this implementation.
- Code changes were uncommitted at handoff. Recheck Git status rather than assuming this is still true.

## 7. Known mistakes and gaps Claude should inspect

### A. The expected automatic publishing outcome is missing

Approval does not publish, and reminders do not submit content to a social platform. There are no connected publishing accounts, platform submission jobs, retry handling or verified platform results in this change.

This is the largest gap against Sir's requested outcome, even if all local tests pass.

### B. Brand-aware graphics are incomplete

The creative brief reaches caption generation, but the graphic uses a fixed typography layout derived from the generated title/body. It does not actually interpret visual direction, load the company's logo, use supplied reference graphics or generate a custom image. SVG editing currently happens outside the application after download.

Check for clipped text, unreadable contrast, long headline problems and caption/card mismatch. Do not call a generic card a finished branded graphic.

### C. Review is a UI step, not a universally enforced approval prerequisite

The new Content card shows Mark reviewed before Approve. However, the existing generic approval action only requires draft text, and other views such as Approvals/Daily Rhythm can still approve without the new reviewed flag.

Decide whether a mandatory caption-and-graphic review is required across every entry point. If so, centralize the check on the backend rather than relying on one view.

### D. Schedule is a reminder, not a notification

Reminder times are entered/displayed in IST and stored with timezone information. A due approved item appears in Publish after the UI renders/refetches. The existing dashboard refresh is approximately every minute while eligible.

There is no push/email reminder or automatic publishing worker. Existing `due`/`due_time` planning fields and the separate publishing reminder can differ; check that the distinction is understandable.

### E. Batch/week planning is incomplete

The first version operates on individual posts. It does not provide a weekly calendar grid, bulk review/approval or one action to distribute an approved batch across platforms.

### F. Tracking is human-reported

The application accepts an optional HTTP(S) post URL and free-text results. It does not verify ownership, platform, publication success, views, clicks or enquiries. `published_at` records when the team recorded the post, not independently confirmed platform publication time.

Existing Record as posted actions elsewhere use the older generic completion path. Check how those records appear when they lack the new URL/timestamp metadata.

### G. The step navigation is not a strict state machine

Plan is a creation view and also lists pending items without captions. Those same items appear under Generate. Schedule contains approved items with future reminders and those with no reminder; Publish contains those whose reminder is due.

Check whether these overlapping views meet the intended user experience. Published records remain in Track result; rejected drafts have a separate filter.

### H. Independent rhythms are deferred

The Content tab changed; the overall Daily Rhythm remains combined. Do not claim the separate marketing/content/follow-up scheduling and pause controls are implemented by this work.

## 8. Live verification checklist

Use local/staging test data first. Identify the running build, database and account before changing records. Do not use a real post or paid request simply to prove a button exists. Obtain the user's authorization for any real provider spend or publication that is not already authorized.

Record each result as PASS, FAIL, BLOCKED or NOT TESTED, with evidence. Never convert an untested item into PASS.

| Check | Expected result | Initial status |
| --- | --- | --- |
| Updated build | Running backend/frontend include this branch's changes; restart/refresh as needed | NOT TESTED |
| Migration | Existing database opens, existing drafts remain, new workflow metadata persists | NOT TESTED live |
| Offering separation | BIM content stays in BIM; Training stays in Training | NOT TESTED in browser |
| Plan | Save topic, brief, purpose, owner and channel without a caption; reload retains them | NOT TESTED in browser |
| Manual caption | Write a caption without Gemini and proceed to review | NOT TESTED in browser |
| Gemini readiness | Running server has a key and positive remaining monthly allowance; no secrets exposed | NOT TESTED live |
| Real generation | With authorization, one request updates the same plan and respects offering/topic/brief | NOT TESTED live |
| Budget/failure | Missing key, exhausted budget or provider failure shows a useful error and preserves the plan | Automated coverage only; browser NOT TESTED |
| Preview | Caption and matching graphic appear together for LinkedIn, Instagram and Facebook | NOT TESTED in browser |
| Downloads | Text, PNG and SVG download successfully; PNG opens at 1080 × 1080 | NOT TESTED in browser |
| Review/approve | Mark reviewed then approve; no external post is created | Automated coverage only; browser NOT TESTED |
| Edit invalidation | Editing an approved/scheduled post resets approval, review and reminder | Automated coverage only; browser NOT TESTED |
| Reminder validation | Future IST timestamp saves correctly; past/invalid/no-timezone values are refused by API | Automated coverage only; browser NOT TESTED |
| Due reminder | When reminder is due and view refreshes, item appears in Publish without auto-posting | NOT TESTED in browser |
| Reminder removal | Removing reminder preserves approval and removes the saved reminder | NOT TESTED in browser |
| Manual publication record | Only after actual publication, save post link and notes; item moves to Track result | Automated coverage only; browser NOT TESTED |
| Result updates | Edit notes/link after publication; refresh preserves updates and caption remains locked | Automated coverage only; browser NOT TESTED |
| Pause/revisions | Pause prevents progression; stale tabs cannot overwrite newer item revisions | Automated coverage only; browser NOT TESTED |
| Other entry points | Check Approvals and Daily Rhythm for review bypass and older Record as posted behavior | Known gaps; inspect |
| Layout/accessibility | Desktop/mobile, light/dark, keyboard, dialogs, empty/rejected/long-text states work | NOT TESTED visually |
| Real platform result | Correct account, caption/image, platform URL and scheduled publication verified | BLOCKED: publishing integration absent |

## 9. Is the expected output achieved?

| Expectation | Honest conclusion |
| --- | --- |
| Seven visible Content steps and persistent workflow actions | Implemented in local code; browser confirmation pending |
| AI caption from a saved plan | Implemented with mocked-provider tests; real output not yet verified |
| Basic graphic card | Implemented as code-generated SVG/PNG; visual/export confirmation pending |
| Finished graphics matching Voxel1's visual identity | Not demonstrated; brand asset/graphic design functionality incomplete |
| Review, approval and manual reminders/results | Implemented and backend-tested; live interaction pending |
| Weekly batch approval/calendar | Not implemented in this change |
| Approve and let scheduled posts publish automatically | Not implemented |
| Confirmed successful posts and measured performance | Not demonstrated; no analytics integration |

**Do not report “fully working live” or “Sir's requirement completed” yet. The supported conclusion is “first manual Content workflow implemented and automated-tested; live verification and publishing integration remain.”**

## 10. What Claude should do next

1. Read this handoff, the current diff and relevant source/tests. Separate confirmed behavior from comments/documentation and future proposals.
2. Review the known issues above and identify additional defects, with file/line evidence and user impact. Distinguish observed failures from risks requiring a test.
3. Verify the workspace in a reachable local/staging browser. Complete the checklist and capture screenshots where useful.
4. Check the running server's provider readiness without exposing secrets. Use a real Gemini request only with appropriate authorization.
5. Assess whether the generated caption and card satisfy Sir's quality expectation. A successful API response alone is insufficient.
6. Fix local defects within the authorized task scope. Keep unrelated sales/search workflows intact.
7. Report the smallest remaining milestone for actual branded, scheduled social publishing; identify required account access and provider decisions.
8. Report completed checks, failures, blockers and untested items separately. Do not deploy, connect accounts, publish content or send messages merely because the meeting describes those future capabilities.

Suggested review request for Claude:

> Read `aboutcontent.md` and inspect the current `codex/Content-rythem` changes. Compare Sir's requirements with the implementation, find defects, verify the Content flow in a reachable browser, and report whether the expected output is actually achieved. Check all entry points, edit invalidation, provider/budget handling, graphics, reminders and result persistence. Clearly distinguish the current manual workflow from automatic publishing. Do not claim untested behavior works and do not publish or deploy without authorization.
