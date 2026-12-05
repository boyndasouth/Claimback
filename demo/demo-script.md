# ClaimBack demo script (about 4 minutes)

Text in [brackets] is what's on screen. Everything else is narration.
The example inputs are in `demo-runs.md`, in this folder.

**Before you record:** open https://claimback-lovat.vercel.app/ a couple of minutes early so the Render backend wakes up. Pre-run the cases you'll show, because a live run takes 1–4 minutes.

---

## 1. Hook: the problem (0:00–0:45)
[Title card with the problem statistics below, then the landing page]
> "Nearly 1 in 5 insured adults had a health insurance claim denied last year. Most of them don't know they have the right to appeal. 69% didn't, and 85% never filed a formal appeal."
> "On HealthCare.gov plans, insurers denied about 1 in 5 in-network claims in 2023, and less than 1% of those denials were appealed. When people do push back, they often win. In Medicare Advantage, more than 80% of appealed prior-authorization denials were overturned, at least in part."
> "The problem isn't that appeals don't work. It's that appeals are hard. The letters are full of codes, and the deadlines are hard to find. ClaimBack turns a denial letter into a plain-language explanation, an appeal letter with sources cited, a deadline plan and an estimate of the chance of success."
[Architecture page or logo card: IBM watsonx Orchestrate + watsonx.ai]
> "It's built on IBM watsonx. watsonx Orchestrate runs the chat assistant, which hands each request to a specialist agent: intake, explanation or follow-up. watsonx.ai runs the models behind the agents. IBM Granite reads and classifies the letter and searches the policies. A second model writes the appeal, and a third, from a different model family, checks that every sentence is backed by a source."

## 2. Upload a denial (0:45–1:00)
[`/cases/new`: click **Use sample denial**, then Run]
> "Here's a prior-authorization denial from BluePeak Health. All the data is synthetic, so no real patient information is used. When I click Run, 13 agents built on IBM watsonx get to work."

## 3. Pipeline in action (1:00–1:25)
[`/cases/[id]`: status steps updating. Cut the wait.]
> "First, the agents pull out the claim details, remove personal information and work out the type of denial. Then three agents run at the same time. One searches this patient's own policy, one checks the billing codes, and one applies state rules to find the appeal deadline."

## 4. The appeal letter (1:25–1:55)
[`/cases/[id]/draft`: hover over a `[S#]` citation]
> "Here's the appeal letter. Each claim is linked to the section of the policy it came from. A separate checker model on watsonx.ai compares every sentence with those sources. If a sentence isn't supported, the letter goes back for a rewrite."
[Point to the success score and the deadline, 2027-03-24]
> "You also get an estimated chance of success and the exact date you need to file by."

## 5. Approval and safety net (1:55–2:20)
[Click Approve. The status becomes `ready_to_send`.]
> "Nothing is sent until the user approves it."
[Switch to the pre-run timely-filing case (letter 4), showing `needs_human_review`]
> "If the system can't back up every sentence after two rewrites, it doesn't produce a letter. It passes the case to a person."

## 6. Statistics: how well it works (2:20–3:05)
[`/cases/[id]/trace`]
> "Every agent call is traced, with its time, token count and cost. A whole case costs about a third of a cent."

[`/evals`: go down the six rows]
> "We measured every agent on 200 synthetic denial cases with real watsonx calls. Here are the results:
> - It reads the denial letter with 98% field accuracy, and no personal information reached the AI models.
> - It identifies the type of denial correctly 87% of the time.
> - It finds the right section of the patient's own policy 91% of the time. That figure started at 30%. Limiting the search to the patient's own plan fixed it.
> - It caught every billing-code error, and it got every appeal deadline right."

[README "Measured Eval Results" table on GitHub, or a title card with the numbers below]
> "The success-score model has an AUC of 0.82 on cases it wasn't trained on. We're also publishing where we fall short. Sentence grounding is at 0.87, against a 0.95 target. Letter quality is 3.7 out of 5, against a target of 4. A full case takes about two and a half minutes. That's why the human-review step exists, and why every number on this page is measured rather than estimated."

## 7. Chat and close (3:05–3:55)
[`/chat`: "Explain the denial for case …", then "I approve the draft for case …"]
> "You can do all of this by chat too. A watsonx Orchestrate agent hands each request to a specialist agent, and they all call the same backend."
[Back to the problem title card]
> "Less than 1% of denied claims get appealed, but the ones that are appealed are often overturned. ClaimBack is built to close that gap. It was built with IBM Bob, and the whole project is open source. The link is below."

---

## Problem statistics card (scene 1)

| Statistic | Source |
|---|---|
| **18%** of insured adults had a claim denied in the past year (**27%** of the heaviest users of care) | KFF Survey of Consumer Experiences with Health Insurance, 2023 |
| **69%** of people with a denied claim didn't know they had appeal rights | KFF consumer survey, 2023 |
| **85%** of people with a denied claim didn't file a formal appeal | KFF consumer survey, 2023 |
| HealthCare.gov insurers denied about **19%** of in-network claims in 2023 | KFF, *Claims Denials and Appeals in ACA Marketplace Plans in 2023* |
| Consumers appealed **less than 1%** of those denied claims | KFF, same brief |
| Medicare Advantage: **11.7%** of denied prior-authorization requests were appealed, and **81.7%** of those appeals were overturned at least in part | KFF, Medicare Advantage prior-authorization analysis (2023 data) |

Put "Source: KFF" on the card. The links are at the bottom of this file.

**How to word these accurately**
- The 19% and under-1% figures are for **ACA Marketplace (HealthCare.gov) plans only**, not all insurance.
- The 81.7% figure is for **Medicare Advantage prior-authorization denials**, not all claims. Say "more than 80%" and "at least in part." KFF's brief may cover 2019–2023 for this number, so check the KFF chart before quoting the exact year.
- Marketplace appeals did less well: insurers upheld 56% of appealed in-network denials in 2023. So don't say "most appeals win" without saying which kind of plan.
- All ClaimBack data is synthetic. Keep the real-world statistics in the problem scenes and the synthetic results in scene 6.

**Sources**
- [KFF: Consumer Survey Highlights Problems with Denied Health Insurance Claims](https://www.kff.org/affordable-care-act/issue-brief/consumer-survey-highlights-problems-with-denied-health-insurance-claims/)
- [KFF: Claims Denials and Appeals in ACA Marketplace Plans in 2023](https://www.kff.org/private-insurance/issue-brief/claims-denials-and-appeals-in-aca-marketplace-plans-in-2023/)
- [KFF news release: HealthCare.gov insurers denied nearly 1 in 5 in-network claims in 2023](https://www.kff.org/affordable-care-act/press-release/healthcare-gov-insurers-denied-nearly-1-in-5-in-network-claims-in-2023-but-information-about-reasons-is-limited-in-public-data/)
- [KFF: Medicare Advantage prior authorization determinations](https://www.kff.org/medicare/issue-brief/medicare-advantage-insurers-made-nearly-53-million-prior-authorization-determinations-in-2024/)
- [AHA summary of the 2023 Medicare Advantage figures](https://www.aha.org/news/headline/2025-01-29-kff-ma-insurers-made-nearly-50-million-prior-authorization-determinations-2023)

---

## Statistics card (if you want one on screen for scene 6)

All numbers were measured with real watsonx calls in November 2026 and are listed in the README.

| What | Result | Target |
|---|---|---|
| Letter field extraction (F1) | **0.98** ✓ | ≥ 0.90 |
| Personal information sent to AI models | **0%** ✓ | 0% |
| Denial type accuracy | **0.87** ✓ | ≥ 0.85 |
| Right policy section found (recall@5) | **0.91** ✓ | ≥ 0.85 |
| Billing-code errors caught | **100%** ✓ | ≥ 90% |
| Appeal deadline exact match | **100%** ✓ | ≥ 95% |
| Success-score AUC (held-out cases) | **0.82** ✓ | ≥ 0.75 |
| Sentence grounding | 0.87 ✗ | ≥ 0.95 |
| Letter quality (AI judge, 1–5) | 3.7 ✗ | ≥ 4.0 |
| Time per case | median 155 s, p95 258 s ✗ | p95 ≤ 120 s |
| Cost per case | **$0.0036** | — |

Number of cases tested: 200 for the agent metrics, 33 for the billing-code check, 50 for the success score, 10 for grounding and letter quality, and 20 for time and cost.

**Short version (if you're running long):**
> "Tested on 200 synthetic cases, it reads the letters with 98% accuracy, never leaks personal information, finds the right policy section 91% of the time and gets every deadline right. All for about a third of a cent per case."
