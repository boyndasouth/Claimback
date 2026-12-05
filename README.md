# ClaimBack

> **Multi-agent health-insurance appeal assistant** — turns a denied claim into a plain-language explanation, a cited appeal letter, deadline plan, and likelihood-of-success estimate. Built on IBM watsonx Orchestrate + watsonx.ai. All data is synthetic; no real PHI is ever used.

**Live demo:** https://claimback-lovat.vercel.app/ (backend on Render's free tier — the first request after idle can take ~1 min)

---

## ⚠️ Demo disclaimer

This project uses **entirely synthetic data** and does **not** constitute medical or legal advice. It is a portfolio demo of AI-assisted SDLC practice using IBM Bob.

---

## Prerequisites

| Tool | Version |
|---|---|
| Python | 3.11+ |
| Docker + Docker Compose | 24+ |
| GNU Make | any |

---

## Quick start

```bash
# 1. Clone and enter the repo
git clone https://github.com/your-org/claimback.git
cd claimback

# 2. Copy env template and fill in your secrets
cp .env.example .env
# Edit .env — at minimum set WATSONX_* vars for Day 2+ agents

# 3. Start Postgres + pgvector locally
docker compose up -d

# 4. Install backend dependencies
pip install -e "backend[dev]"

# 5. Run database migrations
make migrate

# 6. Generate the synthetic dataset
make data
# → produces data/generated/ with 250 denial letters, EOBs, 8 policy PDFs

# 7. Start the backend API
make dev
# → http://localhost:8000/health  → {"status":"ok","db":"ok"}
# → http://localhost:8000/docs    → interactive OpenAPI docs
```

---

## Repository layout

```
claimback/
  SPEC.md                   # Source of truth — read before any change
  README.md
  Makefile                  # make data | dev | migrate | lint | test | record-replay
  docker-compose.yml        # Postgres 16 + pgvector
  render.yaml               # Render.com deploy config
  .env.example              # All required env vars with placeholders
  scripts/
    record_replay.py        # CLI to record replay fixtures (Day 7)
  frontend/                 # Next.js → Vercel (Day 6)
  backend/
    app/main.py             # FastAPI entry point
    app/api/                # /api/* frontend routes
    app/tools/              # /tools/* Orchestrate-facing routes
    app/models/             # Pydantic v2 models (§6)
    agents/                 # one module per agent (Day 2+)
    pipeline/               # state machine + runner (Day 2+)
    services/               # watsonx client, tracing, rate limiter (Day 2+)
    db/                     # SQLAlchemy ORM + Alembic migrations
    config/models.yaml      # model tier IDs (never hard-coded in agents)
  prompts/<agent>/v1.md     # versioned agent prompts
  orchestrate/              # watsonx Orchestrate ADK definitions (Day 4)
  data/
    generate.py             # `make data` entry point
    fixtures/               # CPT/ICD-10 codes, state rules, payer defs
    templates/              # Jinja2 HTML templates → PDF
    generated/              # output (git-ignored)
  evals/                    # eval harness (Day 2+)
  replay/                   # recorded traces for replay mode (Day 7)
  tests/                    # pytest unit tests
  .github/workflows/ci.yml  # ruff + mypy + pytest on every PR
  docs/
    SPEC.md                 # → symlink to root SPEC.md
    bob-log.md              # IBM Bob session log
```

---

## Make targets

| Target | What it does |
|---|---|
| `make data` | Generate 250 synthetic denial cases + 8 policy PDFs |
| `make dev` | Start DB + uvicorn in reload mode |
| `make migrate` | `alembic upgrade head` |
| `make lint` | `ruff check` + `mypy` |
| `make test` | `pytest tests/` |
| `make orchestrate-export` | Regenerate `orchestrate/tools/claimback_openapi.json` from live backend |
| `make orchestrate-import` | Full Orchestrate import sequence (tools → knowledge → agents → flow) |
| `make record-replay CASE_IDS="id1 id2..."` | Record replay fixtures from live pipeline runs |

---

## Architecture

### System overview

```mermaid
flowchart LR
    user([User])

    subgraph vercel["Vercel — Next.js 14 frontend"]
        direction TB
        ui["Dashboard pages<br/>/cases/new · /cases/[id]<br/>/cases/[id]/draft · /cases/[id]/trace<br/>/evals · /architecture"]
        chat["/chat<br/>embedded Orchestrate webchat"]
    end

    subgraph wxo["watsonx Orchestrate"]
        direction TB
        sup["claimback_supervisor"]
        collab["Collaborators<br/>intake · explainer · followup"]
        flow["approval_and_followup flow"]
        kb[("FAQ knowledge base")]
        sup --> collab
        sup --> flow
        sup -.-> kb
    end

    subgraph render["Render — FastAPI backend"]
        direction TB
        api["/api/*<br/>cases, run, SSE events,<br/>replay, chat token<br/>(rate-limited)"]
        tools["/tools/*<br/>OpenAPI tools for Orchestrate<br/>(X-API-Key)"]
        pipe["Agent pipeline<br/>13 agents"]
        svc["Services<br/>watsonx client · cache ·<br/>tracing · rate limiter"]
        api --> pipe
        tools --> pipe
        pipe --> svc
    end

    pg[("Postgres 16 + pgvector<br/>cases · drafts · traces ·<br/>policy chunks · reminders")]
    wxai["watsonx.ai<br/>Granite 4 · gpt-oss-120b ·<br/>Llama 3.3 70B · Granite embeddings"]
    replay[("replay/*.json<br/>recorded fixtures")]

    user --> ui
    user --> chat
    ui -- "REST + SSE" --> api
    chat -- "signed JWT from<br/>POST /api/chat/token" --> sup
    collab -- "tool calls" --> tools
    flow -- "tool calls" --> tools
    svc --> wxai
    pipe --> pg
    api -. "replay mode<br/>(no watsonx calls)" .-> replay
```

### Agent pipeline

```mermaid
flowchart TD
    start(["POST /api/cases/{id}/run<br/>or /tools/case_run_pipeline"])

    subgraph extracting["EXTRACTING"]
        a1["Document Extractor<br/>denial letter / EOB → Claim"]
        a2["PII Redactor"]
        a3["Denial Classifier<br/>→ denial category"]
        a1 --> a2 --> a3
    end

    subgraph analyzing["ANALYZING (parallel)"]
        a4["Policy Retriever<br/>pgvector + tsvector RAG"]
        a5["Code Validator<br/>CPT / ICD-10 checks"]
        a6["Regulation & Deadline<br/>state rules → appeal plan"]
    end

    subgraph drafting["DRAFTING ⇄ VERIFYING"]
        a7["Evidence Builder"]
        a8["Appeal Writer"]
        a9{"Groundedness Checker<br/>(Llama 3.3 70B judge)"}
        a7 --> a8 --> a9
        a9 -- "ungrounded spans<br/>(≤ MAX_REWRITES)" --> a8
    end

    a10["Success Scorer<br/>likelihood of success"]
    a11["Follow-up Tracker<br/>schedules reminders"]

    review(["NEEDS_HUMAN_REVIEW"])
    approval(["AWAITING_APPROVAL"])
    ready(["READY_TO_SEND<br/>after user approves"])

    start --> a1
    a3 --> a4 & a5 & a6
    a4 & a5 & a6 --> a7
    a9 -- "passes" --> a10
    a9 -- "loop exhausted" --> review
    a10 --> a11 --> approval --> ready
```

Each status change is pushed to the UI over SSE, and every agent call is traced (latency, tokens, cost) for the `/cases/[id]/trace` view.

**Two entry points, one pipeline:**
- *Chat path:* user talks to the Orchestrate supervisor in the embedded webchat; it calls backend `/tools/*`.
- *Dashboard path:* user uploads in the UI; backend runs the same pipeline directly and streams progress via SSE.

---

## Measured Eval Results

> Only measured numbers appear here (SPEC §10). To refresh:
> `python scripts/build_eval_fixtures.py` (needs `make ingest` done), then
> `python -m evals.run`, `python evals/eval_writer_guardian.py --real --subset 10`,
> `python evals/eval_scorer.py`. All runs below use real watsonx calls.

| Metric | Agent | Measured | n | Target | Pass |
|---|---|---|---|---|---|
| Field-level extraction F1 | Document Extractor | 0.98 | 200 | ≥ 0.90 | ✓ |
| PII leakage rate (raw PII in downstream prompts) | PII Redactor | 0% | 200 | 0% | ✓ |
| Category accuracy | Denial Classifier | 0.87 *(was 0.72; fix was in the PII Redactor)* | 200 | ≥ 0.85 | ✓ |
| Retrieval recall@5 (gold section of the case's own policy) | Policy Retriever | 0.91 *(was 0.305 before payer/plan scoping)* | 200 | ≥ 0.85 | ✓ |
| Coding-error detection recall | Code Validator | 1.00 | 33 | ≥ 0.90 | ✓ |
| Deadline exact-match | Regulation & Deadline | 1.00 | 200 | ≥ 0.95 | ✓ |
| Sentence groundedness (post-loop, ≤ 2 rewrites) | Appeal Writer + Groundedness Checker | 0.87 *(was 0.62)*; 2/10 drafts pass | 10 | ≥ 0.95 | ✗ |
| Letter quality (LLM-judge, 1–5) | Appeal Writer | 3.7 | 10 | ≥ 4.0 | ✗ |
| Success Scorer AUC (held-out) | Success Scorer | 0.82 | 50 | ≥ 0.75 | ✓ |
| p95 end-to-end latency (live API, incl. rewrites) | all | 257.8 s (median 155 s) at writer `reasoning_effort: medium`; 108.7 s at `low` | 20 | ≤ 120 s | ✗ |
| Cost per case (flat per-token rate, estimate) | all | $0.0036 (≈16.6k tokens in, 6.3k out) | 20 | report only | — |
| Live cases reaching `awaiting_approval` | full pipeline | 9 / 20 *(4 / 20 at `low` reasoning; 4 / 20 before the record-date check)* | 20 | report only | — |

**Known failure modes (from the runs above):**
- *Classifier*: most errors (0.72 accuracy) came from the PII Redactor, whose NER pass sometimes returned the whole denial reason as one "PII" span (`[DENIAL_REASON_TEXT_1]`), leaving the classifier nothing to read; it then guessed `medical_necessity`. NER entries whose token isn't a PII type, or that cover most of the field, are now dropped (accuracy 0.87, PII leakage still 0%). The remaining 26 errors are mostly `coding_error` labels on duplicate-claim denials (predicted `administrative`, arguably correct) and "procedure code is not a covered service under the submitted revenue code" (predicted `not_covered_benefit`). The 200 cases use only 24 distinct denial texts, so a keyword or reason-code table was not added: it would score near 100% by memorising the generator's templates.
- *Retriever* originally searched all 8 policies, so the right section often came back from another payer's policy (0.305). It now searches only the claim's own `<payer>_<plan_type>` policy, falling back to all policies when none is ingested (0.91). The remaining 18 misses are mostly `out_of_network` and `coding_error` cases where generic sections (`Section 13: Glossary`, `9.1 Internal Appeal`) outrank the governing one.
- *Writer ⇄ Checker*: the eval uses 10 real eval cases (retrieved clauses, real deadlines and checklists). Three checker fixes took post-loop groundedness from 0.62 to 0.85: it now receives the case record (`CheckerInput.case_facts`), so deadline and claim-fact sentences aren't flagged as uncited; the score is computed from its flags; and flags the judge itself marks `"supported": true` are dropped (it was listing sentences it had verified). The appeal writer has its own `drafting` tier, now `openai/gpt-oss-120b`. On the same 10 cases it produced 16 flagged sentences against 29 for `granite-4-h-small` (3 vs 4 drafts passing, mean 0.855 vs 0.849). Granite's flags were mostly invented facts (made-up dates, prior-authorization history); gpt-oss's are mostly the judge rejecting close paraphrases of a source. 7 of 10 cases would still end in `NeedsHumanReview`. A faithful-quote backstop now drops flags on sentences that restate their cited `[S#]` source nearly verbatim (≥ 85% of word bigrams in the source, all numbers matching). The latest 10-case run scores 0.80 (run-to-run spread is about ±0.05); most remaining flags are the judge rejecting deadline sentences that its own reason says match the case record, and requests or intentions its prompt says to skip. A second deterministic backstop drops flags on sentences whose only facts are dates that match the case record (any date format; no other numbers; no prior-authorization or attachment claims; expedited or external review only when the plan allows it), since the judge kept rejecting deadline sentences its own reason called supported. With it, live cases reaching `awaiting_approval` went from 4 to 8 of 20 and the 10-case eval scored 0.87. Latency is the unstable number: the two 20-case runs on 2026-11-30 gave p95 96.6 s and 255.5 s on the same fixtures, with the gpt-oss writer averaging about 20 s per call in the first and 37 s in the second, so it depends on watsonx response times for that model. Each escalated case also runs all 3 writer calls. A live end-to-end run of a sample case (BluePeak medical-necessity denial, 2026-11-29) reached `awaiting_approval` on its first draft with groundedness 1.0.

**Eval runs (2026-11-29):**
- Agents 3–8, full 200-case eval set, with the scoped retriever and the redactor fix: `evals/results/2026-11-30T17-56-17-771750Z.json` (before the redactor fix: `evals/results/2026-11-30T06-39-39-521943Z.json`; before the retriever fix: `evals/results/2026-11-30T02-08-36-498166Z.json`)
- Writer/Checker loop, 10 real cases (writer v3 on gpt-oss-120b, checker v2 with both backstops): `evals/results/eval_writer_guardian_2026-11-30_medium-reasoning.json`; at `reasoning_effort: low`: `evals/results/eval_writer_guardian_2026-11-30.json` (0.856, 4/10 pass, quality 3.3); before the record-date check: `evals/results/eval_writer_guardian_2026-11-29.json`; same cases with the granite writer: `evals/results/eval_writer_guardian_2026-11-29_granite-writer.json`
- Writer reasoning effort, 20 live cases each with the cached watsonx client: `evals/results/eval_e2e_2026-11-30_low-reasoning.json` (p95 108.7 s, median 67 s, 4/20 approved, $0.0024/case) and `evals/results/eval_e2e_2026-11-30_medium-reasoning.json` (p95 257.8 s, median 155 s, 9/20 approved, $0.0036/case). The writer ships at medium, the model default.
- Success Scorer, 50 held-out cases: `evals/results/eval_scorer_2026-11-29.json`
- End-to-end latency and cost, 20 cases through the live API (`python evals/eval_e2e.py --n 20`, 2026-11-30): `evals/results/eval_e2e_2026-11-30_record-date-check.json` (with the record-date check); before it: `evals/results/eval_e2e_2026-11-30_before-date-check.json`, where 16 of 20 escalated to human review; the checker's flags on those are mostly deadline sentences whose own reason says the case record supports them, plus some real writer drift (added filing-limit or prior-authorization claims, expedited requests when ineligible).

**The `/evals` page** shows the newest main run (`python -m evals.run`, timestamp-named file) in `evals/results/` and says where it came from: a local run committed by hand, or a CI run. The nightly `evals-full` workflow commits its main result file to the default branch, and each result records its source (workflow, event, run URL), so once it has run with the watsonx secrets set, the page shows that run with a link to it. The CI run uses 30 cases and SQLite with no ingested policies, so its retrieval-dependent numbers are not comparable with the 200-case local runs above. The smoke job in `ci.yml` uses synthetic fixtures without watsonx and only uploads an artifact; it never reaches the page.

---

## Limitations

- **Synthetic data only.** All 250 denial cases, policy documents, and outcome labels were machine-generated. The Success Scorer is trained on a rule-based outcome simulator (see `evals/train_scorer.py`), not real claim outcomes. Scores are directionally useful but not calibrated against real-world appeal success rates.
- **Injected noise may underestimate difficulty.** The synthetic dataset includes 20% coding errors, 15% missing denial codes, and 10% low-quality scans — but real documents exhibit a wider and messier variety of edge cases.
- **Replay mode is static.** Pre-recorded fixtures reflect the pipeline state at demo recording time. Any changes to agents, prompts, or models after that point are not reflected.
- **Render free tier cold start (~30 s).** The warm-up ping on frontend load mitigates but does not eliminate this. Expect a slow first request if the backend has been idle.
- **watsonx trial features.** ADK flows and Orchestrate webchat embedding are trial features. Availability depends on the IBM watsonx trial tenant. Replay mode keeps the demo accessible after trial expiry. Granite Guardian isn't offered in this watsonx.ai project, so the groundedness check runs as an LLM judge on `meta-llama/llama-3-3-70b-instruct`, a different model family from the appeal writer (`openai/gpt-oss-120b`).
- **In-memory rate limiter.** The 20/hr and 30/hr rate limits reset on Render restarts and are not shared across multiple worker processes.

---

## Demo Video

[Watch the walkthrough on YouTube/Loom](<TODO: insert URL after recording>)

---

## Replay Mode

**What it is:** Replay mode serves pre-recorded pipeline traces (committed in `replay/`) from `GET /api/replay/{case_id}` without making any watsonx API calls. It keeps the demo live after the IBM watsonx trial expires.

**How to enable:**
1. Set `NEXT_PUBLIC_REPLAY_MODE=true` in Vercel → Settings → Environment Variables.
2. Redeploy. The `/cases/new` page will show a sample-case picker instead of the upload form.

**What's recorded:** five real pipeline runs, each saved as `replay/<case_id>.json` and labelled in the picker by denial category:

| Case ID | Category | Final status |
|---|---|---|
| `ed077813-c05a-4ec6-b762-3eb794018992` | prior_authorization | ready_to_send (approved in the UI) |
| `1431c3ad-3f15-4894-acb7-b4f7e001a5e3` | medical_necessity | awaiting_approval |
| `c90ff2c4-0e29-42c5-a850-7e30bc410cb1` | out_of_network | awaiting_approval |
| `00d80c5c-312d-4249-a8c7-be8bb781ee8b` | administrative | awaiting_approval |
| `3b310a85-eefd-4b2a-9498-5721068f6a29` | not_covered_benefit | awaiting_approval |

The case, trace, summary and draft (with citations) come straight from Postgres. The progress `events` are synthetic: evenly spaced status steps, because live SSE timings are not stored.

**How to record new fixtures:**
1. Run a live pipeline with watsonx credentials active: `make dev` then submit a case.
2. Note the case UUID from the API response.
3. `make record-replay CASE_IDS="<uuid1> <uuid2> <uuid3> <uuid4> <uuid5>"`
4. Delete any fixtures you no longer want listed, then commit the resulting `replay/*.json` files to git.

---

## Importing into watsonx Orchestrate (Day 4)

This section walks through the one-time setup needed to connect the backend
to your watsonx Orchestrate tenant.

### Prerequisites

| Item | How to get it |
|---|---|
| IBM watsonx Orchestrate tenant | IBM Trial or paid account |
| ADK CLI | `pip install ibm-watsonx-orchestrate-adk` |
| `TOOLS_API_KEY` | Set in `.env` on backend and in Orchestrate as a connection credential |
| Backend live at `TOOLS_BASE_URL` | Deploy to Render (`make dev` for local dev) |

### Step 1 — Authenticate the ADK CLI

```bash
orchestrate env activate <your-environment-name>
# This sets ORCHESTRATE_API_KEY and ORCHESTRATE_URL for the session.
# See your Orchestrate tenant settings for the environment name.
```

### Step 2 — Set the backend URL in the OpenAPI file

Open `orchestrate/tools/claimback_openapi.json` and replace the placeholder
`${TOOLS_BASE_URL}` in the `servers[0].url` field with your deployed backend URL:

```json
"servers": [
  { "url": "https://claimback-backend-xxxx.onrender.com", "description": "..." }
]
```

Render adds a random suffix to the service name, so copy the exact URL from the service page in the Render dashboard (`https://claimback-backend-<suffix>.onrender.com`); `claimback-backend.onrender.com` without it is not your service. Orchestrate runs in IBM's cloud and can't reach `http://localhost:8000`, so local testing of the chat needs a public URL (a tunnel). Commit the change before importing.

Alternatively, regenerate the file from a running backend:

```bash
make dev          # start backend in another terminal
make orchestrate-export
```

### Step 3 — Add the API key as an Orchestrate connection credential

In the Orchestrate UI: **Settings → Connections → New connection**

| Field | Value |
|---|---|
| Connection name | `claimback_tools` |
| Type | API key |
| Header name | `X-API-Key` |
| Header value | The value of your `TOOLS_API_KEY` env var |

This credential is automatically injected into every tool call the agents make.

### Step 4 — Run the full import

```bash
make orchestrate-import
```

This runs five import steps in order:

1. **Tools** — registers all 7 operations from `claimback_openapi.json`
2. **Knowledge** — registers the FAQ knowledge base (`faq.yaml`)
3. **Collaborator agents** — `intake_agent`, `explainer_agent`, `followup_agent`
4. **Supervisor** — `claimback_supervisor` (must come after collaborators)
5. **Approval flow** — `approval_and_followup.py`

> **⚠ VERIFY before running:** ADK CLI flag names and command spellings vary by
> version. Check the VERIFY comments in `Makefile` and in each YAML file against
> your installed ADK version (`orchestrate --version` and `orchestrate --help`).
> Key things to verify:
> - YAML top-level `kind` field (may be `kind: agent` or omitted)
> - Collaborator list key (`collaborators:` vs `spec.collaborators:`)
> - Knowledge import command name (`orchestrate knowledge import` vs `orchestrate kb import`)
> - Flow import flag (`-k flow` to select flow kind)

### Step 5 — Smoke test in the Orchestrate chat

Open the Orchestrate chat interface and send these messages in order:

```
1. "Create a new case for user demo_user"
   → Should reply with a case_id

2. "What is the status of case <case_id>?"
   → Should reply "Status: created"

3. "Run the analysis pipeline for case <case_id> with this denial: [paste denial text]"
   → Should reply "pipeline_started"; poll status until ANALYZING

4. "Explain the denial for case <case_id>"
   → Should return the denial category and plain-language explanation

5. "Show me the appeal draft for case <case_id>"   (once status is awaiting_approval)
   → Should return the draft verbatim

6. "I approve the draft for case <case_id>"
   → explainer_agent calls case_approve; status becomes ready_to_send
```

Approval goes through `explainer_agent`, which only calls `case_approve` on an
explicit approval for an `awaiting_approval` case whose draft passed the
groundedness check. Checked on 2026-11-30 against the Render backend: a sample
letter sent in the embedded chat reached `awaiting_approval`, and the approval
message moved it to `ready_to_send`.

This confirms the Day 4 acceptance criterion: create → run → status → explain all
route through the supervisor → collaborator → backend tool chain.

### Re-importing after changes

If you change agent instructions or add new tool operations:

```bash
# Re-export the OpenAPI file if you changed backend routes
make orchestrate-export

# Re-import only what changed (or run full import — it upserts)
orchestrate agents import -f orchestrate/agents/claimback_supervisor.yaml
```

---

## Milestones

| Day | Done when |
|---|---|
| **1** ✅ | `make data` produces 250 cases; `/health` live on Render |
| **2** ✅ | Agents 3–5 + `/tools` OpenAPI; extraction + classification evals run locally |
| **3** ✅ | Agents 6–8 (RAG, codes, deadlines); recall@5 and deadline metrics reported |
| **4** ✅ | Orchestrate supervisor, collaborators, approval flow; `make orchestrate-import`; chat can create a case and fetch status |
| **5** ✅ | Full pipeline → approved draft for a sample case |
| **6** ✅ | Frontend on Vercel; trace view; evals in CI |
| **7** ✅ | Replay mode; rate limit; README with measured metrics; demo video |

See [`SPEC.md`](SPEC.md) for full technical specification.

---

## Deploy to Vercel (Day 6)

### Prerequisites

- Render backend deployed and accessible (see `render.yaml`)
- Node 20 available locally (for `npm install`)

### Steps

1. **Import the repo** in the [Vercel dashboard](https://vercel.com/new) → "Import Git Repository".

2. **Set the Root Directory** to `frontend` (Settings → Build and Deployment). This is required: Vercel looks for `next` in the Root Directory's `package.json`, so a blank Root Directory fails with `NEXT_NO_VERSION`. `frontend/vercel.json` adds the security headers.

3. **Set environment variables** in Vercel → Settings → Environment Variables:

   | Variable | Value |
   |---|---|
   | `NEXT_PUBLIC_API_URL` | Your Render backend URL, e.g. `https://claimback-backend-xxxx.onrender.com` |
   | `NEXT_PUBLIC_REPLAY_MODE` | `false` (set to `true` after trial expires) |
   | `NEXT_PUBLIC_WXO_ORCHESTRATION_ID`, `NEXT_PUBLIC_WXO_HOST_URL`, `NEXT_PUBLIC_WXO_CRN`, `NEXT_PUBLIC_WXO_AGENT_ID`, `NEXT_PUBLIC_WXO_AGENT_ENVIRONMENT_ID` | From the Orchestrate embed snippet (optional — see "Embedded Orchestrate chat") |

4. **Update `ALLOWED_ORIGINS`** on the Render backend to include your Vercel domain:
   ```
   ALLOWED_ORIGINS=https://claimback-lovat.vercel.app,http://localhost:3000
   ```

5. **Deploy** — Vercel will run `npm run build` automatically on every push to `main`.

### Embedded Orchestrate chat

The `/chat` page loads watsonx Orchestrate's web chat with its embed script (not an iframe).

1. **Get the embed values** — after importing and deploying the agents:
   ```
   orchestrate channels webchat embed --agent-name=claimback_supervisor
   ```
   (or Orchestrate UI → Deploy → Channels → Embedded agent → Copy). Copy `orchestrationID`, `hostURL`, `crn`, `agentId` and `agentEnvironmentId` into the `NEXT_PUBLIC_WXO_*` variables in `frontend/.env` (and in Vercel). These are IDs, not secrets.

2. **Choose a security mode** (Orchestrate → Settings → *Embed Security*). Security is on by default and the chat won't start until it's configured:
   - **On (recommended):** generate a key pair, paste the **public** key into *Embed Security*, and give the backend the **private** key. The backend signs a short-lived RS256 JWT per visitor at `POST /api/chat/token` (max lifetime 7100 s) and the chat refreshes it via the `authTokenNeeded` event.
     ```
     openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:4096 -out keys/wxo-private.pem
     openssl rsa -in keys/wxo-private.pem -pubout -out keys/wxo-public.pem
     ```
     Backend `.env`: `WXO_EMBED_PRIVATE_KEY_PATH=keys/wxo-private.pem` (on Render, put the PEM text in `WXO_EMBED_PRIVATE_KEY` instead). `keys/` and `*.pem` are git-ignored.
   - **Off:** anonymous access — fine for synthetic data, but anyone with the page URL can use your Orchestrate quota. Leave the backend key unset; the token endpoint returns `{"security": false}`.

### Local frontend dev

```bash
cd frontend
cp .env.local.example .env.local
# Edit .env.local — set NEXT_PUBLIC_API_URL=http://localhost:8000
npm install
npm run dev
# → http://localhost:3000
```

---

## License

MIT — synthetic data only, no real PHI.
