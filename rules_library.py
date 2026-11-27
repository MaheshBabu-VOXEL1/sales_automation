"""The rules every play follows, from research done on 27 Nov 2026 (sources below each rule).

status: "code"    the app enforces it today; editing it records a change request until the code follows.
        "you"     a choice you set; the agent follows it and you can change it at any time.
        "planned" researched and agreed, not built yet; shown so you can see what is and is not enforced.
strength: how good the evidence is: strong (official or large independent study), medium (vendor dataset), weak (practice or opinion).
"""

AREAS = ["Approvals", "Leads", "Outreach", "Deliverability", "Content", "Visibility", "Clients", "Events", "Ads", "Compliance", "Timing by region"]

# key, area, label, value, status, why (evidence), source, url, strength
LIBRARY = [
    # Approvals and the agent
    ("approval", "Approvals", "Emails and posts", "Nothing goes out until you approve it", "code", "Your rule.", "", "", ""),
    ("agent", "Approvals", "The agent", "Can pause or resume a play, save a note, add an account; never sends or posts", "code", "Your rule.", "", "", ""),
    ("free_poc", "Approvals", "Free POCs and free tools", "Allowed", "you", "Your decision (27 Nov 2026).", "", "", ""),
    ("ad_spend", "Approvals", "Ad spend", "Only ads you approve", "you", "Your decision.", "", "", ""),

    # Leads
    ("leads_email", "Leads", "Verified email only", "A lead is kept only with a verified work email", "code", "Unverified addresses bounce and hurt the sending domain.", "", "", ""),
    ("daily_leads", "Leads", "Daily lead search", "5 leads a day", "code", "Your setting.", "", "", ""),
    ("buying_group", "Leads", "Several people per account", "Find 3–4 people per target account in different roles, never just one", "planned",
     "Buying groups are typically 6–10 people (Gartner). Won deals have more buyer-side contacts (Gong: 87% win rate with 4+ people vs 56% with one).", "Gong", "https://www.gong.io/resources/guides/the-data-backed-guide-to-multi-threading-and-team-selling", "medium"),
    ("triggers", "Leads", "Lead with a trigger", "Prefer accounts with a recent trigger (tender won, new plant, hiring, project) and cite it with its source", "planned",
     "Vendors report 2–4x replies; no independent study. We will A/B test it ourselves.", "MarTech", "https://martech.org/how-signal-based-outreach-is-changing-outbound/", "weak"),
    ("no_clients_cold", "Leads", "Never cold-email clients", "Accounts in Clients or in talks are never cold-emailed", "planned", "Common sense; avoids embarrassing duplicates.", "", "", "weak"),

    # Outreach
    ("email_content", "Outreach", "What emails may say", "No prices, no discounts, no case studies; India, never a city", "code", "Your rules, checked before a draft is saved.", "", "", ""),
    ("optout", "Outreach", "Every email ends with", "\"If you would rather not hear from us, reply and we will not contact you again.\"", "code", "Required by UK PECR and good practice everywhere.", "ICO", "https://ico.org.uk/for-organisations/direct-marketing-and-privacy-and-electronic-communications/guidance-on-direct-marketing-using-electronic-mail/how-do-we-comply-with-the-pecr-electronic-mail-marketing-rules/", "strong"),
    ("email_length", "Outreach", "Email length", "50–100 words (the app allows up to 150 today)", "planned",
     "Gong: top cold emails are 50–100 words. Hunter (34M emails): 20–39 words got most replies (correlation).", "Hunter", "https://hunter.io/blog/cold-email-word-count", "medium"),
    ("one_fact", "Outreach", "One real fact about them", "Every first email names one specific fact about the account (a project, tender, plant or post)", "planned",
     "Woodpecker (20M emails): 18% reply with personalisation vs ~9% without.", "Woodpecker", "https://woodpecker.co/blog/cold-email-statistics/", "medium"),
    ("one_ask", "Outreach", "One easy ask", "End with one low-friction interest question, not a meeting request", "planned",
     "Gong (304K emails): interest-based CTAs did best.", "Gong", "https://www.gong.io/resources/labs/this-surprising-cold-email-cta-will-help-you-book-a-lot-more-meetings/", "medium"),
    ("subject", "Outreach", "Subject lines", "2–6 plain words, no hype; test two versions", "planned", "Studies disagree on the exact length (Lavender, Reply.io, Hunter).", "Reply.io", "https://reply.io/reply-research-subject-lines/", "weak"),
    ("sequence", "Outreach", "Sequence", "3–4 emails per person in one thread: day 1, day 4, then 4–7 days apart", "planned",
     "Most replies come from the first email and fall with each step (Instantly, Belkins 16.5M emails).", "Belkins", "https://belkins.io/blog/sales-follow-up-statistics", "medium"),
    ("stop_on_reply", "Outreach", "Stop on reply", "When anyone at the account replies, stop the sequence for the whole account and answer within an hour", "planned",
     "HBR audit of 2,241 firms: replying within an hour made qualifying ~7x likelier.", "HBR", "https://hbr.org/2011/03/the-short-life-of-online-sales-leads", "medium"),
    ("send_cap", "Outreach", "Sending limit", "Up to 5 emails per offering per day, 09:00–17:00 in the recipient's timezone", "code", "Your setting; protects the sending domain.", "", "", ""),

    # Deliverability
    ("dns_auth", "Deliverability", "Sender authentication", "SPF, DKIM (2048-bit) and DMARC set up and aligned before any send", "planned",
     "Required by Google and Yahoo for bulk senders since Feb 2024.", "Google", "https://support.google.com/a/answer/81126", "strong"),
    ("spam_rate", "Deliverability", "Spam complaints", "Keep complaints under 0.1%; pause sending above it", "planned", "Google: must stay under 0.3%, aim for under 0.1%.", "Google", "https://support.google.com/a/answer/81126", "strong"),
    ("unsubscribe", "Deliverability", "One-click unsubscribe", "Add one-click unsubscribe headers; honour within 2 days; check a suppression list before every send", "planned",
     "Google and Yahoo bulk sender rules.", "Yahoo", "https://senders.yahooinc.com/best-practices/", "strong"),
    ("warmup", "Deliverability", "Warm up and bounces", "New inboxes start at 10–20 a day and ramp over 2–4 weeks; pause if hard bounces pass 2%", "planned",
     "Vendor consensus; Google's hard cap is 2,000/day.", "Instantly", "https://instantly.ai/blog/automate-cold-email-campaign-pauses-for-deliverability/", "medium"),

    # Content
    ("posts", "Content", "Posts per day", "At most 4 a day, 2 hours apart, offerings mixed", "code", "Your setting.", "", "", ""),
    ("format_mix", "Content", "Format mix", "Each week: at least one document (PDF carousel) and one multi-image post; no format over 40% of 4 weeks; avoid link-preview posts", "planned",
     "Socialinsider (2.45M LinkedIn posts): documents 7.00%, multi-image 6.45%, video 6.00%, image 5.30%, text 4.50%, poll 4.20%, link 3.25% engagement.", "Socialinsider", "https://www.socialinsider.io/blog/linkedin-study/", "medium"),
    ("instagram_mix", "Content", "Instagram", "Alternate carousels and Reels; few single images; at most 5 hashtags", "planned",
     "Socialinsider (35M posts): carousels 0.55%, Reels 0.52%; Instagram caps hashtags at 5 since Dec 2025.", "Social Media Today", "https://www.socialmediatoday.com/news/instagram-implements-new-limits-on-hashtag-use/808309/", "strong"),
    ("video_length", "Content", "Video", "Feed videos 30–90 seconds, the point in the first 10 seconds; long walkthroughs go to YouTube", "planned",
     "LinkedIn: show the key content in the first 10 seconds. Studies on ideal length conflict.", "LinkedIn", "https://business.linkedin.com/advertise/ads/sponsored-content/video-ads/tips", "medium"),
    ("cadence", "Content", "Steady cadence", "2–5 posts a week per account, never a gap of 7 days", "planned", "Buffer (4.8M posts).", "Buffer", "https://buffer.com/resources/best-time-to-post-on-linkedin/", "medium"),
    ("hook", "Content", "First line", "The first ~140 characters work on their own as a hook", "planned", "The \"see more\" cut-off on mobile; LinkedIn has not confirmed the number.", "AuthoredUp", "https://authoredup.com/blog/linkedin-character-limit", "weak"),
    ("links", "Content", "Links", "No link-preview cards; at most 1 post in 5 carries a link", "planned", "Preview cards roughly halve reach (MagicPost, 567K posts).", "MagicPost", "https://magicpost.in/blog/linkedin-external-links-reach", "medium"),
    ("people_post", "Content", "People, not just the page", "Every company post gets a version for a founder's profile, in their own voice", "planned",
     "LinkedIn: employees have 10x the connections of a company's followers and 2x the click-through.", "LinkedIn", "https://business.linkedin.com/content/dam/me/business/en-us/elevate/Resources/pdf/elevate-infographic.pdf", "strong"),
    ("first_hour", "Content", "First hour", "Post only when someone can reply to comments in the first hour", "planned", "Early comments lift reach (secondary summary of van der Blom).", "", "", "weak"),
    ("repurpose", "Content", "One asset, many posts", "Turn each case or project into 4–6 posts in different formats over 2–4 weeks", "planned", "No dataset; follows from the format rules.", "", "", "weak"),

    # Visibility (AEO / SEO)
    ("answer_first", "Visibility", "Answer first", "Every answer page opens with a 40–60 word direct answer, then the detail", "planned",
     "GEO paper (KDD 2024): optimised content raised visibility in AI answers by up to 40%.", "GEO paper", "https://arxiv.org/abs/2311.09735", "strong"),
    ("stats_quotes", "Visibility", "Facts, quotes, citations", "Each key page has a sourced number, a quote from a named expert and links to authoritative sources", "planned",
     "The best-performing methods in the GEO paper; keyword stuffing did not help.", "GEO paper", "https://arxiv.org/abs/2311.09735", "strong"),
    ("rank_first", "Visibility", "Rank on Google first", "Track Google position for each target question; AI Overviews mostly cite pages that already rank", "planned",
     "Google: AI features need no special optimisation. Ahrefs: 38–76% of AI Overview citations come from the top 10.", "Google", "https://developers.google.com/search/docs/appearance/ai-features", "strong"),
    ("fresh", "Visibility", "Fresh pages", "Show a real \"last updated\" date; refresh key pages at least yearly with new facts", "planned",
     "Ahrefs (17M citations): AI assistants cite content 25.7% fresher than organic results.", "Ahrefs", "https://ahrefs.com/blog/do-ai-assistants-prefer-to-cite-fresh-content/", "medium"),
    ("author", "Visibility", "Named expert author", "Every expert page names its author with credentials and real project experience", "planned", "Google helpful-content guidance: make clear who created it.", "Google", "https://developers.google.com/search/docs/fundamentals/creating-helpful-content", "strong"),
    ("mentions", "Visibility", "Be talked about", "Earn mentions on Reddit, YouTube, LinkedIn and industry sites; they matter more than backlinks", "planned",
     "Ahrefs (75K brands): brand mentions correlate 0.66 with AI visibility vs 0.22 for backlinks.", "Ahrefs", "https://ahrefs.com/blog/ai-overview-brand-correlation/", "medium"),
    ("same_facts", "Visibility", "Same facts everywhere", "Company name, services and locations identical on the website, LinkedIn and directories", "planned", "Inference: engines learn about a brand from other sites.", "", "", "weak"),
    ("schema", "Visibility", "Markup", "Organization, Article and FAQ markup that matches the visible text; not a citation booster", "planned", "Ahrefs (1,885 pages): small, mixed effect.", "Ahrefs", "https://ahrefs.com/blog/schema-ai-citations/", "medium"),
    ("no_llms_txt", "Visibility", "Skip llms.txt", "Don't spend effort on llms.txt; make sure robots.txt lets AI crawlers in", "planned", "SE Ranking (300K domains): no effect on citations.", "SE Ranking", "https://seranking.com/blog/llms-txt/", "medium"),
    ("share_of_voice", "Visibility", "Measure share of voice", "Ask each buyer question several times per AI tool each week and track how often we are named, not our position", "planned",
     "AI recommendation lists rarely repeat for the same prompt (SparkToro study).", "Search Engine Land", "https://searchengineland.com/ai-recommendation-lists-rarely-repeat-study-468076", "medium"),

    # Clients
    ("client_value", "Clients", "Value in money and days", "Every client update states rework avoided, days saved or clashes caught, and what that is worth", "planned",
     "Gartner: customers renew and expand on value they can see; confident buyers are 2.6x likelier to expand.", "Gartner", "https://www.gartner.com/en/newsroom/press-releases/2019-09-19-gartner-says-customers-who-are-confident-in-their-dec", "medium"),
    ("client_cadence", "Clients", "Update rhythm", "A short update every week during a project; a review each quarter on bigger accounts; alert at 35 days without one", "planned",
     "A convention, not proven by a study.", "", "", "weak"),
    ("client_health", "Clients", "Health score", "Score clients on behaviour (replies, new requests, invoice delays, contact changes) before surveys", "planned", "Gartner: no fixed formula; behaviour signals warn earlier.", "Gartner", "https://www.gartner.com/en/documents/6388643", "weak"),
    ("referral_timing", "Clients", "When to ask for a referral", "Ask happy clients for a referral or case study right after a delivered milestone, never with an open issue", "planned",
     "Bain: B2B promoters buy more and refer; timing is our inference.", "Bain", "https://www.bain.com/insights/do-your-b2b-customers-promote-your-business", "medium"),
    ("no_weak_stats", "Clients", "Don't quote weak figures", "Never quote \"5% more retention = 25–95% more profit\" as a general fact", "planned", "It is a 2000 e-commerce claim (Reichheld and Schefter).", "Bain", "https://media.bain.com/Images/BB_Prescription_cutting_costs.pdf", "strong"),

    # Events
    ("prebook", "Events", "Book meetings before the show", "Invite named target accounts to booked slots before every show", "planned",
     "CEIR: ~90% of attendees pre-plan; only 1% came because of a generic invite.", "CEIR", "https://www.iaee.com/?p=27305", "medium"),
    ("followup_24h", "Events", "Follow up within 24 hours", "Every qualified lead from an event gets a personal email within 24 hours; hot ones the same day", "planned",
     "HBR: speed of response multiplies qualification (online leads).", "HBR", "https://hbr.org/2011/03/the-short-life-of-online-sales-leads", "medium"),
    ("capture", "Events", "Capture with notes", "Record need, project, timeline and role at the booth; scans without notes go to nurture", "planned", "CEIR exhibitor research.", "CEIR", "https://www.iaee.com/?p=27305", "medium"),
    ("webinar", "Events", "Webinars", "One reminder about an hour before; judge by show-up rate (30–57% is normal) and meetings booked", "planned",
     "ON24 57%, Goldcast ~33% show-up; one reminder beats none or two (WebinarGeek).", "ON24", "https://www.on24.com/blog/key-takeaways-from-the-webinar-benchmarks-report/", "medium"),
    ("event_roi", "Events", "Event ROI", "Judge events by revenue they lead to against full cost, with meetings and cost per meeting along the way", "planned", "CEIR (568 exhibitors).", "CEIR", "https://ceir.iaee.com/?p=460", "medium"),

    # Ads
    ("audience_size", "Ads", "Audience size", "Only run LinkedIn audiences of 300+ matched members, aiming for 50,000+", "planned", "LinkedIn's minimum and recommendation.", "LinkedIn", "https://www.linkedin.com/help/lms/answer/106247", "strong"),
    ("ad_refresh", "Ads", "Refresh creative", "Refresh an ad when frequency is 4+ and click-through has dropped 30% from week one", "planned", "LinkedIn has no fixed cap; thresholds are ours.", "LinkedIn", "https://www.linkedin.com/help/linkedin/answer/39575", "weak"),
    ("ad_budget", "Ads", "Budget floor", "At least $10 a day per campaign; plan weekly, a day can run 50% over", "planned", "LinkedIn budget rules.", "LinkedIn", "https://www.linkedin.com/help/linkedin/answer/1393", "strong"),

    # Compliance (not legal advice; confirm with a lawyer)
    ("uk_pecr", "Compliance", "UK", "Cold email only to companies and LLPs; sole traders and partnerships need consent. Record a legitimate-interest note.", "planned",
     "PECR regulation 22; recheck after the Data (Use and Access) Act 2025. Confirm with a lawyer.", "ICO", "https://ico.org.uk/for-organisations/direct-marketing-and-privacy-and-electronic-communications/business-to-business-marketing/", "strong"),
    ("sender_identity", "Compliance", "Who is sending", "Every marketing email names Voxel1 with a postal address and a working opt-out", "planned", "PECR regulation 23; anti-spam laws elsewhere.", "ICO", "https://ico.org.uk/for-organisations/direct-marketing-and-privacy-and-electronic-communications/guidance-on-direct-marketing-using-electronic-mail/how-do-we-comply-with-the-pecr-electronic-mail-marketing-rules/", "strong"),
    ("india_dpdp", "Compliance", "India", "Store where each Indian contact came from and why it is allowed; full DPDP duties apply from about May 2027", "planned",
     "DPDP Rules notified Nov 2025, phased over 18 months. B2B scope is unclear; confirm with a lawyer.", "MeitY", "https://static.pib.gov.in/WriteReadData/specificdocs/documents/2025/nov/doc20251117695301.pdf", "strong"),
    ("saudi_pdpl", "Compliance", "Saudi Arabia", "No cold marketing without prior opt-in consent; always an opt-out", "planned",
     "PDPL enforced since Sept 2024; SDAIA has acted on unconsented marketing. Confirm with a lawyer.", "IAPP", "https://iapp.org/news/a/saudi-arabia-s-data-protection-authority-steps-up-enforcement", "strong"),
    ("qatar_pdppl", "Compliance", "Qatar", "Explicit prior consent for electronic marketing; label messages as marketing", "planned", "Law No. 13 of 2016, Article 22. Confirm with a lawyer.", "DLA Piper", "https://www.dlapiperdataprotection.com/?c=QA&t=law", "strong"),
    ("uae_pdpl", "Compliance", "UAE", "Lawful-basis note and opt-out for every contact; detailed rules still unsettled", "planned", "Decree-Law 45/2021; executive regulations pending. Confirm with a lawyer.", "DLA Piper", "https://www.dlapiperdataprotection.com/?t=law&c=AE", "medium"),
    ("sg_spam", "Compliance", "Singapore", "Bulk commercial email carries <ADV>, an accurate header and an unsubscribe honoured within 10 business days", "planned", "Spam Control Act 2007; B2B is outside the Do Not Call registry.", "Singapore Statutes", "https://sso.agc.gov.sg/Act/SCA2007", "strong"),

    # Timing by region
    ("workweek", "Timing by region", "Local work week", "Send on local working days: Saudi Arabia and Qatar Sunday–Thursday; UAE Monday–Friday (short Friday); India, Singapore, UK Monday–Friday. Today the app sends Monday–Friday everywhere.", "planned",
     "UAE moved to a Saturday–Sunday weekend in 2022; Saudi Arabia and Qatar keep Friday–Saturday.", "The National", "https://www.thenationalnews.com/uae/government/2021/12/07/breaking-uae-makes-major-changes-to-working-week", "strong"),
    ("best_days", "Timing by region", "Best days", "Prefer Tuesday–Thursday (local equivalent) for first emails", "planned", "Small effect (Belkins: 0.48% Wed–Thu vs 0.44% Fri).", "Belkins", "https://belkins.io/blog/best-time-to-send-email", "weak"),
    ("ramadan", "Timing by region", "Ramadan", "Fewer messages, sent mid-morning, during Ramadan for Gulf accounts", "planned", "UAE private sector works 2 hours less; Saudi Muslim staff 6 hours a day. Pace is our judgement.", "MOHRE", "https://mohre.gov.ae/en/media-center/news/12/2/2026/reduction-of-working-hours-for-private-sector-employees-by-two-hours-daily-during-the-holy-month-of", "strong"),
    ("india_calendar", "Timing by region", "India calendar", "No cold outreach in Diwali week; push Indian accounts in February–March before the financial year ends", "planned", "Financial year April–March is law; the timing effects are practice.", "", "", "weak"),
]
