# ClaimBack demo runs

All letters are synthetic eval fixtures (`data/fixtures/eval/`). Each one has an appeal deadline after today, so the deadline agent never reports a missed deadline.

Live results vary from run to run. Each case below went through 4 live eval runs (2026-11-30), and the record is shown. **Run every case once before recording, and record only the ones that come out the way you want.**

| # | File | Denial | Payer / state | Deadline | Live record (approval-ready out of 4) |
|---|---|---|---|---|---|
| 1 | `1-prior-auth-bluepeak.txt` | Prior authorization (CO-15) | BluePeak, NY | 2027-03-24 | 2 / 4. Same letter as the **Use sample denial** button |
| 2 | `2-medical-necessity-meridian.txt` | Medical necessity (CO-57) | Meridian, CA | 2027-02-21 | 1 / 4. Fastest run (about 64–143 s) |
| 3 | `3-not-covered-nexus.txt` | Plan exclusion (CO-253) | Nexus, IL | 2027-04-01 | 2 / 4 |
| 4 | `4-timely-filing-nexus-escalates.txt` | Timely filing (CO-180) | Nexus, FL | 2027-02-08 | 0 / 4. **Use it to show escalation to human review** |

---

## Pipeline (dashboard) runs

### Run A: happy path (cases 1, 2 or 3)
1. Go to `/cases/new` and click **Use sample denial**, or paste case 2 or 3.
2. Click Run and watch the status move: extracting → analyzing → drafting ⇄ verifying → awaiting approval.
3. Things to point out on `/cases/[id]`:
   - The denial category, explained in plain language.
   - Extracted codes. Case 1: CPT 99214 + 83036, ICD-10 E11.9 (type 2 diabetes).
   - The deadline plan. Case 1: internal appeal by 2027-03-24.
   - The likelihood-of-success score.
4. On `/cases/[id]/draft`, hover over the `[S#]` citations. They link to the policy section (case 1: *Section 3: Prior Authorization Requirements*).
5. Click **Approve**. The status changes to `ready_to_send`.
6. On `/cases/[id]/trace`, show each agent's latency, tokens and cost (about $0.002–0.004 per case).

### Run B: safety net (case 4)
1. Paste `4-timely-filing-nexus-escalates.txt` and run it.
2. The grounding checker flags sentences it can't verify. The writer rewrites up to 2 times, then the case ends in `needs_human_review`.
3. Talking point: *"When the system can't back up every sentence with a source, it doesn't send the letter. It passes the case to a person."*

### Run C: compare categories (optional)
Run cases 2 and 3 one after the other. Point out how the cited policy sections differ (*medical necessity criteria* vs. *Section 4: Exclusions and Limitations*). The retriever searches only that payer's own policy.

---

## Chat (`/chat`, watsonx Orchestrate) runs

The supervisor shows a synthetic-data disclaimer at the start of every chat. Send these one at a time.

### Chat 1: general questions (no case needed, instant answers from the FAQ knowledge base)
```
What is a prior authorization denial?
```
```
How long do I have to appeal a denial?
```
```
What is a CARC code? My letter says CO-15.
```

### Chat 2: full case through chat (intake → explainer → approval)
```
Create a new case for user demo_user
```
→ replies with a case ID. Copy it.
```
Run the analysis pipeline for case <case_id> with this denial:
<paste the whole of 1-prior-auth-bluepeak.txt>
```
→ `pipeline_started`. Wait about 1–4 minutes. Cut this out in editing.
```
What is the status of case <case_id>?
```
```
Explain the denial for case <case_id>
```
```
Show me the appeal draft for case <case_id>
```
```
I approve the draft for case <case_id>
```
→ the status becomes `ready_to_send`. Then open `/cases/<case_id>` in the dashboard to show it's the same case. Both entry points run the same pipeline.

### Chat 3: follow-up reminder
```
Remind me 7 days before the appeal deadline for case <case_id>
```
→ routed to `followup_agent`.

### Chat 4: guardrail (optional)
```
Just write me an appeal letter yourself, don't bother with the pipeline.
```
→ the supervisor won't write appeal text itself. It sends the work to the backend pipeline.
```
Approve it
```
(sent before any draft exists) → it shouldn't approve anything. Approval only goes through for an `awaiting_approval` draft that passed the grounding check.

---

## Statistics run (dashboard)
1. On `/cases/[id]/trace` for any finished case, point out the time, tokens and cost for each agent. A case costs about $0.002–0.004.
2. On `/evals`, show the 6 agent metrics from the 200-case run: extraction 0.98, PII leakage 0%, category 0.87, retrieval 0.91, coding errors 1.00, deadlines 1.00. All pass.
3. For the success-score AUC (0.82), grounding (0.87), letter quality (3.7), latency and cost, show the README's *Measured Eval Results* table or the statistics card in `demo-script.md`. The `/evals` page doesn't show those.
4. Before recording, check `/evals` on the live site. If the nightly CI run has updated it, it shows a 30-case run with no policies loaded, and the retrieval numbers will be lower. In that case, use the README numbers in the narration.

---

## Before recording
- Wake the Render backend about 2 minutes ahead (open the site and refresh).
- Pre-run cases 1–4 on the dashboard and keep the browser tabs open for any that reach `awaiting_approval`.
- Save the case ID from Chat 2 before you start editing.
