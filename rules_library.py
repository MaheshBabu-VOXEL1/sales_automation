"""The rules every play follows. Each one is used by something real; edit or switch it off in Rules.

kind:  fixed     a standing rule, always applied, not editable here
       text      an instruction given to the writer(s) named in `used_by`; edit the text to change it
       number    a limit the system applies; edit the number
       hours / workweek / pauses   sending windows per country, applied when emails go out; edit the lines
       toggle    an optional behaviour: the only kind with an on/off switch
used_by: who applies it. Writers get the text in their instructions; the rest are checks in code.
Research behind the rules (27 Nov 2026): see `why` and `url`.
"""

AREAS = ["Goal", "Approvals", "Leads", "Emails", "Signature", "Sending", "Posts", "Clients", "Visibility", "Events", "Web watch"]

# key, area, label, default value, kind, used_by, why, url
LIBRARY = [
    ("goal_projects", "Goal", "Projects to win this quarter", "", "number", "Playbook", "The number of projects to win this quarter; the agent works towards it.", ""),
    ("approval", "Approvals", "Approval", "Each channel below says whether it needs your approval. Anything that does waits in To approve.", "fixed", "Sending", "Your rule.", ""),
    ("approve_leads", "Approvals", "Leads need my approval", "New leads wait in To review for your Approve or Reject", "toggle", "Agent",
     "Off: the agent approves a lead when it has a full name, a verified email, a Yes from Gemini for an offering, and is not a client or Kunal Arora's; the rest wait for you. It never rejects.", ""),
    ("subject_tests", "Emails", "Subject-line tests", "The agent tests subject lines on each running play and keeps what gets replies", "toggle", "Subject tests",
     "Up to 3 lines per play take turns; a line is dropped only after 30 sends each and when it has under a 5% chance of being the best. Every decision is in the play's Results.", ""),
    ("reply_drafts", "Emails", "Answers to replies", "The agent drafts an answer when someone replies", "toggle", "Reply drafts",
     "For positive replies, 'not now' and questions; never for STOP, not interested, wrong person or out of office. The answer goes in the same thread, from the same person, after your approval.", ""),
    ("subject_never", "Emails", "Never in a subject", "handmade, hand made, hand-made", "text", "Email writer, Subject tests, Agent",
     "Words you ruled out (sir, 1 Dec: \"don't use handmade\"). Lines with them are never tested, waiting emails are changed, and no writer uses them.", ""),
    ("approve_emails", "Approvals", "Emails need my approval", "Emails to leads wait for you before they go out", "toggle", "Sending", "Off: drafts that pass the email rules are approved on their own.", ""),
    ("approve_posts", "Approvals", "Social posts need my approval", "Posts wait for you before they are published", "toggle", "Post schedule", "Off: posts are approved on their own and published at their time.", ""),
    ("approve_updates", "Approvals", "Client updates need my approval", "Weekly client updates wait for you before they go out", "toggle", "Sending", "Off: updates are approved on their own.", ""),
    ("free_poc", "Approvals", "Offers", "Free POCs and free tools are allowed; never offer a discount", "text", "Email writer, Post writer, Client update writer", "Your decision (27 Nov 2026).", ""),
    ("ad_spend", "Approvals", "Ad spend", "Only ads you approve", "text", "Agent", "Your decision.", ""),

    ("leads_email", "Leads", "Verified email", "A lead is kept only with a verified work email", "fixed", "Lead search", "Unverified addresses bounce and hurt the sending domain.", ""),
    ("daily_leads", "Leads", "New leads a day", "5", "number", "Lead search", "Your setting.", ""),
    ("linkedin_daily", "Leads", "LinkedIn requests a day", "10", "number", "LinkedIn route", "LinkedIn limits invitations (about 100 a week); a few personal ones a day stay safe.", "https://www.linkedin.com/help/linkedin/answer/a5571946"),
    ("linkedin_potential", "Leads", "LinkedIn route for", "Leads with no email or phone go to LinkedIn only when they have a profile and real potential (decision-maker, size, or a play account); the rest stay out of the way", "toggle", "LinkedIn route", "Keeps your team's list to the leads worth it.", ""),
    ("no_clients_cold", "Leads", "Clients are not cold leads", "Never send a first-contact email to a company that is already a client", "toggle", "Sending", "Avoids cold-emailing your own clients.", ""),

    ("email_words", "Emails", "Most words in an email", "90", "number", "Email writer", "Gong: top cold emails are 50–100 words. Hunter (34M emails): shorter gets more replies.", "https://hunter.io/blog/cold-email-word-count"),
    ("one_to_one", "Emails", "One person, their project", "Write to one person about their own project, tender, plant or need; never a mass mail", "text", "Email writer", "Personalised emails get about twice the replies (Woodpecker, 20M emails).", "https://woodpecker.co/blog/cold-email-statistics/"),
    ("one_ask", "Emails", "One easy question", "End with one easy question about interest, not a request for a meeting slot", "text", "Email writer", "Gong (304K emails): interest-based asks did best.", "https://www.gong.io/resources/labs/this-surprising-cold-email-cta-will-help-you-book-a-lot-more-meetings/"),
    ("subject", "Emails", "Subject style", "Sentence case, like the approved 'Saving on structural steel': a capital first letter, names and acronyms as written (3D, BBS, BIM, Bar Bending Schedules), the rest small; never all lowercase, never Title Case On Every Word. 2–7 plain words, no hype, no exclamation marks, no 'free', no RE: or FW:. A company name is written without Pvt. Ltd., Limited or LLP.", "text", "Email writer, Subject tests, Agent",
     "Every subject writer gets this (first emails, the agent's edits, subject tests), whichever AI model is used; the app also corrects the case and company name of every subject it saves (sir, 1 Dec). Short, plain subjects do best across Lavender, Reply.io and Hunter data.", "https://reply.io/reply-research-subject-lines/"),
    ("email_content", "Emails", "Never in an email", "Discounts, a price that is not approved, or an invented client, project or number", "fixed", "Email writer", "From the build spec (claudePlane.md), checked before a draft is saved. Real results from Voxel1's own facts are allowed.", ""),
    ("optout", "Emails", "Opt-out line", "Every email ends with a small grey footnote: \"If this isn't relevant, just reply STOP and we won't email you again.\"", "fixed", "Email writer", "Required by anti-spam rules (UK PECR and others).", "https://ico.org.uk/for-organisations/direct-marketing-and-privacy-and-electronic-communications/guidance-on-direct-marketing-using-electronic-mail/how-do-we-comply-with-the-pecr-electronic-mail-marketing-rules/"),

    ("auto_send", "Sending", "Approved emails go out on their own", "When an email is approved it is queued with Outlook for the recipient's working hours, no extra Send step", "toggle", "Sending",
     "Saves a step per email. Every approved email counts as your confirmation that it is a one-to-one business email to a work address.", ""),
    ("send_hours", "Sending", "Sending hours (their local time)", "09:00–17:00: everywhere else", "hours", "Sending", "Standard business hours in the recipient's own time zone. Add a line per country to differ, e.g. 10:00–16:00: Saudi Arabia, Qatar", ""),
    ("workweek", "Sending", "Working days", "Sun–Thu: Saudi Arabia, Qatar, Kuwait, Oman, Bahrain\nMon–Fri: everywhere else", "workweek", "Sending",
     "Saudi Arabia and Qatar work Sunday–Thursday; the UAE moved to Monday–Friday in 2022.", "https://www.thenationalnews.com/uae/government/2021/12/07/breaking-uae-makes-major-changes-to-working-week"),
    ("pauses", "Sending", "Pause dates", "", "pauses", "Sending", "For Ramadan, Eid or Diwali weeks. One line each, e.g. 2027-02-08 to 2027-03-09: Saudi Arabia, UAE, Qatar", "https://mohre.gov.ae/en/media-center/news/12/2/2026/reduction-of-working-hours-for-private-sector-employees-by-two-hours-daily-during-the-holy-month-of"),
    ("send_cap", "Sending", "Emails per offering a day", "5", "number", "Sending", "Keeps volume low and personal; protects the sending domain.", ""),
    # The signature under every email (sir, 30 Nov): the sender's name in bold, their title, the company in bold, what we
    # do, their phone. Sellers' names, titles and phones are in their Sales team profiles; yours and the shared lines are here.
    ("default_sender", "Signature", "Who sends when no one is set", "", "text", "Sending",
     "A seller's name. Emails from a play with no seller, your named accounts' play and client updates go from their mailbox, with their signature. Empty: those emails wait. Nothing automated goes from your own mailbox.", ""),
    ("sig_title", "Signature", "Title when a person has none", "Business Development Manager", "text", "Email signature", "Used under a seller's name when their profile has no title (sir, 1 Dec).", ""),
    ("sig_company", "Signature", "Company (bold)", "Voxel1 Construction Technologies", "text", "Email signature", "Every email says who it is from (anti-spam rules everywhere).", "https://ico.org.uk/for-organisations/direct-marketing-and-privacy-and-electronic-communications/business-to-business-marketing/"),
    ("sig_line", "Signature", "What we do", "BIM · XIM · Vitals · Rebar Studio", "text", "Email signature", "One line under the company name.", ""),
    ("sig_website", "Signature", "Website", "www.voxel1.com", "text", "Email signature", "Last line of every signature (sir, 29 Nov: the website, no email address).", ""),
    ("owner_name", "Signature", "Your name (bold)", "", "text", "Email signature", "For emails from your own mailbox (your named accounts).", ""),
    ("owner_title", "Signature", "Your title", "", "text", "Email signature", "Left out when empty.", ""),
    ("owner_phone", "Signature", "Your phone", "", "text", "Email signature", "Left out when empty.", ""),
    ("not_interested", "Sending", "Not interested", "Anyone marked not interested is never emailed again", "fixed", "Sending", "Respect every opt-out.", ""),

    ("posts_per_day", "Posts", "Posts a day", "4", "number", "Post schedule", "Your setting; posts at least 2 hours apart, offerings mixed.", ""),
    ("format_mix", "Posts", "Format mix", "Rotate formats every week: document or carousel, multi-image, short video and text; never mostly single images", "text", "Post writer",
     "Socialinsider (2.45M LinkedIn posts): documents 7.0%, multi-image 6.5%, video 6.0%, image 5.3%, text 4.5% engagement.", "https://www.socialinsider.io/blog/linkedin-study/"),
    ("hook", "Posts", "First line", "The first line (about 140 characters) must work on its own, before \"see more\"", "text", "Post writer", "The \"see more\" cut-off on mobile.", "https://authoredup.com/blog/linkedin-character-limit"),
    ("hashtags", "Posts", "Most hashtags", "3", "number", "Post writer", "Instagram allows 5 at most; hashtags do not add reach.", "https://www.socialmediatoday.com/news/instagram-implements-new-limits-on-hashtag-use/808309/"),
    ("links", "Posts", "Links", "No link-preview cards; put any link in the first comment", "text", "Post writer", "Preview cards roughly halve reach (MagicPost, 567K posts).", "https://magicpost.in/blog/linkedin-external-links-reach"),
    ("video", "Posts", "Video", "Feed videos 30–90 seconds, with the point in the first 10 seconds", "text", "Post writer", "LinkedIn: show the key content in the first 10 seconds.", "https://business.linkedin.com/advertise/ads/sponsored-content/video-ads/tips"),

    ("client_value", "Clients", "Show the value", "Say what it saved them: rework avoided, days saved, clashes caught, and what that is worth", "text", "Client update writer",
     "Gartner: clients renew and expand on value they can see.", "https://www.gartner.com/en/newsroom/press-releases/2019-09-19-gartner-says-customers-who-are-confident-in-their-dec"),
    ("client_flag", "Clients", "Flag after days without an update", "10", "number", "Clients", "A weekly update is the rhythm; a gap is an early warning.", ""),
    ("referral", "Clients", "Referrals", "Ask for a referral or case study right after a delivered milestone, never while an issue is open", "text", "Agent", "Bain: B2B promoters buy more and refer.", "https://www.bain.com/insights/do-your-b2b-customers-promote-your-business"),

    ("weekly_check", "Visibility", "Weekly check", "Ask every tracked question in Gemini every Monday", "toggle", "Visibility check", "Track how often AI tools name Voxel1, week by week.", "https://searchengineland.com/ai-recommendation-lists-rarely-repeat-study-468076"),

    ("web_watch", "Web watch", "Morning web watch", "Every morning, search the past week's news, tenders and job posts about each play's accounts and topics", "toggle", "Web watch",
     "Triggers (a contract won, a new plant, a hiring post) make outreach timely; they show up in What happened.", "https://martech.org/how-signal-based-outreach-is-changing-outbound/"),
    ("watch_searches", "Web watch", "Web searches a day", "10", "number", "Web watch", "Each search is one Brave request against the monthly cap; accounts and topics take turns day by day.", ""),
    ("followup_hours", "Events", "Follow up a meeting within (hours)", "24", "number", "Events", "HBR: fast follow-up multiplies qualification.", "https://hbr.org/2011/03/the-short-life-of-online-sales-leads"),
    ("prebook", "Events", "Book before the show", "Book meetings with named accounts before every show; don't rely on booth traffic", "text", "Agent", "CEIR: only 1% of visitors came because of a generic invite.", "https://www.iaee.com/?p=27305"),
]

COUNTRY_ZONES = {
    "saudi arabia": ["Asia/Riyadh"], "qatar": ["Asia/Qatar"], "kuwait": ["Asia/Kuwait"], "oman": ["Asia/Muscat"], "bahrain": ["Asia/Bahrain"],
    "uae": ["Asia/Dubai"], "united arab emirates": ["Asia/Dubai"], "india": ["Asia/Kolkata", "Asia/Calcutta"], "singapore": ["Asia/Singapore"],
    "uk": ["Europe/London"], "united kingdom": ["Europe/London"], "germany": ["Europe/Berlin"], "usa": ["America/New_York", "America/Chicago", "America/Denver", "America/Los_Angeles"],
}
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
