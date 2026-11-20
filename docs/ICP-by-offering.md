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
| (not in the app yet) | 3. AI Agents, 5. Rebar Studio | needs two new offerings |

* **Buyer and Disqualify** go to Gemini with every candidate (who the buyer is, what rules a company out, employee count).
* **Job titles** searched at each company come from the Buyer line; a Sales Goal's own "Decision-maker roles" overrides them.
* **Evidence terms**: Building Services and Academy look for BIM / Revit on the company's own site. VITALS and XIM sell to
  developers that often never mention BIM, so they look for what developers do (residential, township, design-build).
* Existing clients (Bagmane, My Home, Applus, Clear Design, Aparna) are **not** excluded: they can appear as leads, and Sales Goal →
  Existing clients is what the cross-sell drafts use.

## What Apollo cannot filter (judged from public pages by Gemini, or left to people)

Project size (5 lakh sq ft, 1M+ sq ft), triggers (BIM mandated in a tender, a new launch, handover approaching), and "choose on hourly
rate alone" cannot be searched in Apollo. They are only ever a judgement from what the company's own pages say.

## Suggested Sales Goal values (enter in each offering's Sales Goal)

| Setting | BIM Services | VITALS | XIM Platform | Academy |
|---|---|---|---|---|
| Countries | Saudi Arabia, UAE, Qatar, India | India, Saudi Arabia, UAE, Qatar | India, UAE, Saudi Arabia | India, UAE, Saudi Arabia, Qatar |
| Industries | architecture, engineering, real_estate | real_estate | real_estate, construction | architecture, construction, engineering, education |
| Minimum company size | 50 (sir) | 200 (to confirm) | 100 (to confirm) | 100 (to confirm) |
| Exclude keywords | training, outsourcing, staffing, recruitment | software, outsourcing | software, outsourcing | outsourcing, software |

## The full text from sir

See the message of 20 Nov 2026: profiles 1 to 6 (Building Services, XIM Platform, AI Agents, VITALS, Rebar Studio, Academy), each with
Who, Buyer, Triggers, Pain, Entry and Disqualify lines, and the priority and expansion path above.
