# Deploy on Vercel (Pro)

Vercel runs the app only while it answers a request, so there is no always-on worker thread. Instead `vercel.json` sends every request to `api/index.py` (which uses the same `server.Handler`) and Vercel Cron calls `/api/cron/tick` every minute. Each tick does what the worker thread does on Render: prepares approved content, publishes posts that are due, and reads post results. A lease in the database (`worker_lease`) stops two ticks from running at once, and publishing still claims each platform before posting, so nothing is posted twice. Each run may last up to 800 seconds (Pro); a job cut off by that limit is marked "interrupted" after 20 minutes and never repeated.

1. In Vercel, import the GitHub repository, framework preset **Other**, root directory left blank. Leave the build and output settings empty.
2. In **Settings → Environment Variables** (Production), copy every variable from the Render service (Meta, X, Gemini, `VOXEL1_CONTENT_ONLY_WORKER` and so on), except `VOXEL1_HOST` and `PORT`, then add:

   | Name | Value |
   | --- | --- |
   | `DATABASE_URL` | The Supabase **session pooler** URL (the same one Render uses). Required: Vercel's disk is read-only and wiped between runs, so SQLite cannot be used. |
   | `VOXEL1_AUTH_USER`, `VOXEL1_AUTH_PASSWORD` | The sign-in details. |
   | `VOXEL1_SESSION_SECRET` | A long random value (for example the output of `python -c "import secrets; print(secrets.token_urlsafe(48))"`). Sign-ins are signed with it, so they work on every copy of the app Vercel starts. |
   | `CRON_SECRET` | Another long random value. Vercel sends it with each scheduled tick; any other caller gets 401. |
   | `VOXEL1_TRUSTED_PROXY_HOPS` | `1`, so the sign-in limiter counts each visitor's own address. |

   The app refuses to start when `DATABASE_URL`, `CRON_SECRET`, the sign-in details or `VOXEL1_SESSION_SECRET` are missing, rather than run without sign-in or storage. Images for Instagram are linked from the production domain (`VERCEL_PROJECT_PRODUCTION_URL`, set by Vercel); set `VOXEL1_PUBLIC_URL` only to use a custom domain.
   `vercel.json` sets `"framework": null`, because the Python preset would ignore `api/index.py` and every page would answer 401. Vercel also blocks automatic deploys of commits whose author is not on the team; a team member can deploy instead with `vercel deploy --prod` from a clean export of the commit (`git archive`), which leaves out `.env` and uncommitted work.
3. Deploy. Open `https://<project>.vercel.app/api/version`: it shows the deployed commit. Sign in, and after a minute check that the worker status shows a recent tick. **Settings → Cron Jobs** lists the tick and its recent runs.
4. Switch over only after that check: turn Render's service off (or suspend it) once Vercel ticks, so the two do not both run. Posts would still not go out twice (each platform is claimed before posting), but two workers would double the paid calls for preparing content.

# Deploy the demo on Render

This procedure deploys the **current prototype** as a small password-protected demo, not as a production sales platform.

1. In Render, create a **Web Service** from `MaheshBabu-VOXEL1/sales_automation`, branch `main`, root directory left blank, runtime **Python**. A paid web instance is needed for the SQLite disk option; a separate PostgreSQL database can also provide persistence.
2. Set build command to `pip install -r requirements.txt` and start command to `python server.py`.
3. Choose one storage setup:

   - **Render PostgreSQL:** Create a Render Postgres database in the **same region** as the web service. In the web service's Environment page, set `DATABASE_URL` to that database's **Internal Database URL**. Save and redeploy. This selects PostgreSQL; the old local SQLite file is not imported. Do not share the URL or put it in GitHub. Use a plan with a retention period suitable for your data; Render's free Postgres databases expire after 30 days.
   - **SQLite on a paid persistent disk:** Attach a disk mounted at `/opt/render/project/src/data`. The app stores `voxel1.db` there by default. Do not set `DATABASE_URL` for this option. A Free web service cannot attach a persistent disk.

   The current Render app contains test data only, so no SQLite-to-PostgreSQL import is needed. If real data is added before switching, export and migrate it first.
4. Set `VOXEL1_HOST=0.0.0.0`. Choose one access mode:

   - **Open without login:** set `VOXEL1_PUBLIC_NO_AUTH=1`. This overrides any existing `VOXEL1_AUTH_USER` and `VOXEL1_AUTH_PASSWORD` values. Anyone who reaches the public URL can view contact details, edit ICPs and interest statuses, and start searches. Use only for an intentionally public demo without sensitive data.
   - **Private sign-in page:** set `VOXEL1_PUBLIC_NO_AUTH=0`; set both `VOXEL1_AUTH_USER` and `VOXEL1_AUTH_PASSWORD` to private, strong values.

   The environment variables are:

   | Name | Value |
   | --- | --- |
   | `VOXEL1_HOST` | `0.0.0.0` |
   | `VOXEL1_PUBLIC_NO_AUTH` | `1` only when intentionally opening the whole app without login |
   | `VOXEL1_AUTH_USER` | Private mode only: a username chosen by your team |
   | `VOXEL1_AUTH_PASSWORD` | Private mode only: a strong, unique password |

   Render provides `PORT` to the app. Do not put passwords in GitHub, this document, or a chat message. The app refuses public binding unless a complete pair of credentials or the explicit public flag is set.
5. Deploy and open Render's HTTPS `onrender.com` URL. In public mode it opens directly; in private mode it shows the app's `/login` page. Sign in there with the Render credentials. Confirm that the Training and BIM ICPs load, save a harmless test value, refresh, and confirm it persists. Do one small selected-country search and verify the result appears in the company table. After a redeploy, check that saved ICPs and leads are still there.

For the Apollo + Brave pilot, add `APOLLO_API_KEY` and `BRAVE_SEARCH_API_KEY` in the Render web service's **Environment** page, then save and redeploy. Keep both values secret and out of the browser. With only one key, search reports the missing one. With neither, it uses the old public-map sample. In open-without-login mode, API search is blocked until `VOXEL1_ALLOW_PUBLIC_SEARCH=1` is also set. That last setting lets any visitor spend the account's Apollo/Brave credits; prefer private access for the pilot. Search is capped at ten Apollo company candidates per click. Searches stay blocked until the monthly caps `VOXEL1_MONTHLY_SEARCH_LIMIT`, `VOXEL1_MONTHLY_APOLLO_REQUESTS` and `VOXEL1_MONTHLY_BRAVE_REQUESTS` are set, plus `VOXEL1_MONTHLY_GEMINI_REQUESTS` when Gemini is enabled. See the README's "Monthly search budget" section. The caps count requests, not credits, and Apollo account/API access may still reject the selected endpoint.

Optional: `APOLLO_ENRICH_DETAILS=1` enables Apollo organization and person enrichment for at most three matched companies per click. It is off by default because each enrichment may consume credits and store contact details in the app. It never requests personal email reveal, mobile phone reveal, or waterfall enrichment. Use only after reviewing Apollo's credit balance; repeated searches can spend credits again. On an open app, every visitor can see any saved contact details.

The open mode makes all app data and write actions available to visitors; changing the URL name is not access control. For a real CRM, add individual accounts, access controls, audit logs, backups and a durable database strategy.

Without both provider keys, search uses a public OpenStreetMap Overpass city sample, not full-country coverage. It may return few contacts or fail temporarily. The Apollo + Brave mode checks public website evidence but does not use AI, enrich email, send outreach, or book meetings.

If the primary map connection fails, the search switches once to the documented global Private.coffee Overpass instance (`https://overpass.private.coffee/api/interpreter`) and uses that instance for remaining countries in the request. Only public location and industry queries are sent. HTTP rejections, including rate limits, do not trigger this fallback. TLS certificate verification remains enabled. A successful deployment does not confirm outbound access: verify one small search from the deployed app.
