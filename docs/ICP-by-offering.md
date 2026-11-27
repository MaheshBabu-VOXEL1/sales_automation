# Voxel1 ICP by offering (sir, 20 Nov 2026)

Sir's six profiles, kept so the Growth Engine's targeting can be checked against them. "Growth Engine: make the six profiles
the targeting rules for the per-offering agents. Each offer agent prospects only against its own ICP, triggers and disqualifiers."

Revenue now: Building Services and VITALS. Moat: XIM. Expansion: Services → VITALS (same developer) → XIM on the next project →
Agents across the portfolio → Academy for their team.

## What the app does with them today

| Offering in the app | Sir's profile | Where it is applied |
|---|---|---|
| BIM Services (`bim`) | 1. Building Services | `provider_search.ICP_RULES["bim"]`, `DEFAULT_TITLES["bim"]` |
| XIM Platform (`xim`) | 2. XIM Platform | `ICP_RULES["xim"]`, `DEFAULT_TITLES["xim"]`, evidence terms residential / design-build |
| VITALS (`vitals`) | 4. VITALS | `ICP_RULES["vitals"]`, `DEFAULT_TITLES["vitals"]`, evidence terms residential / township |
| Academy (`training`) | 6. Academy | `ICP_RULES["training"]`, `DEFAULT_TITLES["training"]` |
| AI Agents (`agents`) | 3. AI Agents | `ICP_RULES["agents"]`, `DEFAULT_TITLES["agents"]`, evidence terms BIM / ISO 19650 (added 25 Nov) |
| Rebar Studio (`rebar`) | 5. Rebar Studio | `ICP_RULES["rebar"]`, `DEFAULT_TITLES["rebar"]`, evidence terms precast / rebar (added 25 Nov) |

* **Buyer, Signals and Disqualify** go to Gemini with every candidate and every lead check: who the buyer is, the signs of a good fit
  (size, triggers, pain; added 25 Nov) and what rules a company out.
* **Job titles** searched at each company come from the Buyer line; a Sales Goal's own "Decision-maker roles" overrides them.
* **Evidence terms**: Building Services and Academy look for BIM / Revit on the company's own site. VITALS and XIM sell to
  developers that often never mention BIM, so they look for what developers do (residential, township, design-build).
* Existing clients (Bagmane, My Home, Applus, Clear Design, Aparna) are **not** excluded: they can appear as leads, and Sales Goal →
  Existing clients is what the cross-sell drafts use.

## Sir's brief: "Voxel1 Offerings & ICP — Growth Engine Brief" (25 Nov 2026)

The brief (8 pages, by K) is now the source for every offering's rules in `provider_search.ICP_RULES`: what we deliver,
buyer, problems and signals, and "not for". Client names and prices in it are internal: they are not sent to Gemini and
must never appear in posts or emails.

* **Main offering + add-on per lead** (`lead_fit.LEAD_TYPES`): Gemini picks the lead type; the main offering and add-on
  come from the brief's table, not from Gemini. Shown on each lead card; the main offering's tag is outlined in the list.

| Lead type | Main offering | Add-on |
|---|---|---|
| Developer, new project at design stage | XIM | AI Agents |
| Developer, project under construction | VITALS Construction | Rebar Studio |
| Developer, project near handover or operating | VITALS Operations | As-built modelling |
| Developer or consultant needing BIM capacity | Building Services | AI Agents |
| Precast factory or yard | Rebar Studio | |
| EPC contractor | Rebar Studio | VITALS Construction |
| FM or operations company | VITALS Operations | |
| Graduates, BIM staff or HR team | Voxel1 Academy | |

* **Focus countries, all offerings:** USA, UK, UAE, Saudi Arabia, Singapore, India, Germany (Qatar kept; leads elsewhere welcome).
* **Size, all offerings:** large-scale developments, or clients already using BIM.
* **Public copy rules:** say India or worldwide, never Hyderabad; no client or project names; never the word "build";
  "autonomous", not "agentic". Free POCs and free tools are allowed (owner, 27 Nov 2026).

## The daily lead search (sir, 25 Nov 2026)

* **5 leads a day in total**, not split by offering.
* **Countries:** India, UAE, Saudi Arabia, Qatar, USA, UK, Germany, Singapore.
* **One search against the whole ICP** (`daily_leads.py`, `ICP_RULES["icp"]`): except for Academy, every lead is relevant to
  every offering, so Gemini approves a company that plausibly buys any one of Building Services, XIM, VITALS, AI Agents or
  Rebar Studio, and the search stops at 5 approved companies. Academy keeps its own search by hand.
* Gemini's lead check then marks which offerings each lead fits. Nothing is drafted or emailed: Outlook is connected only
  once Leads and Content run fully automated and bug free.
* Switch and time: Leads → Team tools → Daily lead search. Off until turned on; runs once a day after the set time.

## What Apollo cannot filter (judged from public pages by Gemini, or left to people)

Project size (5 lakh sq ft, 1M+ sq ft), triggers (BIM mandated in a tender, a new launch, handover approaching), and "choose on hourly
rate alone" cannot be searched in Apollo. They are only ever a judgement from what the company's own pages say, which is why Gemini
is given them as signals.

## Sales Goal values (entered in the live app on 25 Nov)

| Setting | Building Services | VITALS | XIM Platform | AI Agents | Academy |
|---|---|---|---|---|---|
| Countries | India, UAE, Saudi Arabia, Qatar | India, UAE, Saudi Arabia, Qatar | India, UAE, Saudi Arabia, Qatar | India, UAE, Saudi Arabia, Qatar | India, UAE, Saudi Arabia |
| Industries | architecture, engineering, real_estate | real_estate | real_estate, construction | architecture, construction, engineering | architecture, construction, engineering, education |
| Minimum company size | 50 | 200 | 100 | 50 | 200 |
| Keywords | design consultancy, engineering consultancy | real estate developer, township, master developer, residential | real estate developer, design-build, residential | BIM, ISO 19650 | BIM |
| Exclude keywords | bim services, bim outsourcing, cad services, staffing, recruitment | software, outsourcing, real estate brokerage, property agency, property management | software, bim services, staffing, recruitment, real estate brokerage | bim services, software, staffing, recruitment | training provider, e-learning, staffing, recruitment |

## The full text from sir

See the message of 20 Nov 2026: profiles 1 to 6 (Building Services, XIM Platform, AI Agents, VITALS, Rebar Studio, Academy), each with
Who, Buyer, Triggers, Pain, Entry and Disqualify lines, and the priority and expansion path above.
