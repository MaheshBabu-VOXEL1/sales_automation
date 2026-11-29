# Growth Engine: what the team needs to set up

All of these are environment variables on the server (Vercel → Project → Settings → Environment Variables), unless the step says "in the app". Nothing here needs code changes; the app checks each one and says what is missing.

## 1. Outlook: sending emails (needed for every email and client update by email)

1. In Microsoft Entra (Azure) → App registrations → New registration, in the Voxel1 tenant.
2. Redirect URI (Web): `https://<your app domain>/api/outlook/callback`.
3. API permissions (Microsoft Graph, delegated): `offline_access`, `User.Read`, `Mail.Send`, `Mail.ReadWrite`. Grant admin consent.
   - `Mail.ReadWrite` is required: the Sales team mailboxes (sellers) use it to read their inbox and to send a follow-up as a reply in the same email thread. Without it, sellers can't connect. Sellers connected before this change reconnect once.
4. Certificates & secrets → new client secret.
5. Set on the server:
   - `OUTLOOK_CLIENT_ID`: Application (client) ID
   - `OUTLOOK_CLIENT_SECRET`: the secret value
   - `OUTLOOK_TENANT_ID`: Directory (tenant) ID
   - `OUTLOOK_SENDER` (optional): the sending mailbox; without it the app uses `info@voxel1.com`
   - `OUTLOOK_REDIRECT_URI`: the redirect URI from step 2
   - `OUTLOOK_TOKEN_KEY`: an encryption key for the stored login. Create one with
     `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
6. In the app: open **Outlook** (top bar), **Connect Outlook** with the mailbox that should send, then **Send self-test**. Sending stays off until the self-test passes.

## 2. WhatsApp: client updates and phone-only leads

- **Today (no keys needed):** the app opens WhatsApp with the message filled in (`wa.me` link); someone presses send on their phone or WhatsApp Web.
- **To send automatically later (not built yet), the team prepares:**
  1. A Meta Business account with **WhatsApp Business Platform (Cloud API)** and a WhatsApp Business Account.
  2. A dedicated business phone number added and verified there.
  3. A permanent access token (System User) with `whatsapp_business_messaging` permission.
  4. Approved **message templates** for messages that start a conversation (Meta requires templates outside the 24-hour reply window), e.g. "Weekly project update".
  5. A record of each client's opt-in to WhatsApp updates.
  6. Values to have ready: the phone number ID, the WhatsApp Business Account ID and the token.

## 3. LinkedIn

- **Company page posting (built):** `LINKEDIN_CLIENT_ID`, `LINKEDIN_CLIENT_SECRET`, `LINKEDIN_TOKEN_KEY` (Fernet key as above), optional `LINKEDIN_ORGANIZATION_ID`, `LINKEDIN_REDIRECT_URI` = `https://<your app domain>/api/linkedin/callback` (also listed under the LinkedIn app's Auth tab). Then connect in the app.
- **Connection notes and messages to people:** LinkedIn has no API for this. Today it is one tap each in Leads → LinkedIn. Automating it needs a browser agent on a team laptop with Chrome (a later project), not a key.

## 4. API keys the app uses

| Key | What it is for | Status |
|---|---|---|
| `GEMINI_API_KEY` | Drafts emails, posts, client updates; the chat agent; Visibility checks; judging web finds | Required |
| `GEMINI_MODEL`, `GEMINI_DRAFT_MODEL`, `GEMINI_AGENT_MODEL`, `GEMINI_IMAGE_MODEL` | Which Gemini model to use for each job | Optional (defaults exist) |
| `APOLLO_API_KEY` | Finding companies, decision makers and verified emails | Required for Leads |
| `APOLLO_REVEAL_API_KEY`, `APOLLO_WEBHOOK_SECRET` | Revealing mobile numbers (paid Apollo plan) | Optional |
| `APOLLO_ENRICH_DETAILS` | `1` to fetch extra company details (costs more Apollo requests) | Optional |
| `BRAVE_SEARCH_API_KEY` | Web research and the morning web watch | Required for web watch |
| `BRAVE_SEARCH_STORAGE_ALLOWED` | `1` only if the Brave plan allows storing results (the web watch saves finds) | Required for web watch |
| `VOXEL1_MONTHLY_SEARCH_LIMIT`, `VOXEL1_MONTHLY_APOLLO_REQUESTS`, `VOXEL1_MONTHLY_BRAVE_REQUESTS`, `VOXEL1_MONTHLY_GEMINI_REQUESTS` | Monthly spending caps; searches and AI calls stop at the cap | Required |
| `FACEBOOK_PAGE_ID`, `FACEBOOK_PAGE_ACCESS_TOKEN`, `INSTAGRAM_ACCOUNT_ID`, `FACEBOOK_GRAPH_VERSION` | Posting to the Facebook Page and Instagram | Required for those posts |
| `X_API_KEY`, `X_API_SECRET`, `X_ACCESS_TOKEN`, `X_ACCESS_TOKEN_SECRET` | Posting to X | Optional |
| `META_AD_ACCOUNT_ID`, `META_ADS_TOKEN`, `META_ADS_LIVE`, `META_ADS_MAX_BUDGET`, `META_ADS_MIN_CLICKS`, `META_ADS_ADVERTISER`, `META_ADS_EXCLUDE` | Boosting a post as an ad (only ads you approve); `META_ADS_LIVE=1` allows real spend | Optional |
| `DATABASE_URL` | The Postgres database | Required |
| `VOXEL1_AUTH_USER`, `VOXEL1_AUTH_PASSWORD`, `VOXEL1_SESSION_SECRET` | Sign-in to the app | Required |
| `VOXEL1_PUBLIC_URL` | The app's public address (used in links and image URLs) | Required unless Vercel's production URL is used |
| `CRON_SECRET` | Protects the scheduled worker call | Required |

### For later (not built yet)

| What | Needed for |
|---|---|
| Google Search Console access for voxel1.com (a service account added as a user) | Visibility → Search: clicks, rankings, page health |
| OpenAI API key and Perplexity API key | Visibility → checking questions in ChatGPT and Perplexity, not only Gemini |
| VITALS export or API per project | Client updates with numbers pulled automatically instead of typed |
| Outlook `Mail.ReadWrite` permission (see section 1) | Reply detection: stop follow-ups when someone answers |
