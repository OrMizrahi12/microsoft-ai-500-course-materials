# Exam AI-500 Simulation #3: Rationale Guide

Evaluation, Observability, Cost Governance & Incident Replay: 50 questions with answers and full explanations.

These are original practice questions written for this course in an exam style. They are not taken from any real exam, and Microsoft does not publish the real exam's question count or format. Skills are mapped to the Exam AI-500 study guide (skills measured as of July 16, 2026). The simulator's 1000-point score is the raw score times 20, not Microsoft's scaled score.

## How to use this guide

1. Take the timed simulation first (`exam_sim_3.html`, opens offline in any browser).
2. Then read every explanation here, including the ones you got right: each distractor fails for a reason you can reuse.
3. Use the course lesson numbers after each question to review the material behind it.

## Domain coverage

| Domain | Skill area | Weight | Questions |
|---|---|---|---|
| D1 | Architect multi-agent solutions | 15–20% | 10 (Q01–Q10) |
| D2 | Develop multi-agent solutions in Azure | 30–35% | 16 (Q11–Q26) |
| D3 | Evaluate, optimize, and monitor multi-agent solutions | 20–25% | 12 (Q27–Q38) |
| D4 | Secure, govern, and deploy multi-agent solutions | 20–25% | 12 (Q39–Q50) |

## Case study: Tidewater Mutual (Q01–Q05)

An insurer is building ClaimForge on Foundry with intake, coverage, fraud, and payout agents. Requirements: (1) triage p95 of 6 seconds at most at 40,000 claims a day, with 5x Monday peaks; (2) each request uses the cheapest model that keeps quality; (3) low trace ingestion cost, yet every failed or slow claim keeps its full trace; (4) no model or prompt change ships without evaluation evidence, and drift is caught within 1 hour.

## D1: Architect multi-agent solutions

### Q01 · Case study · D1.8

ClaimForge's triage prompts range from one-line address changes to multi-page storm claims. Per requirement (2), each request should use the cheapest model that keeps quality, through one endpoint. What should you deploy?

- **A.** The flagship model for every request, because one model keeps quality identical across all claims.
- **B.** A Model Router deployment in Balanced mode, limited to an approved model subset whose smallest context window still fits the largest triage prompt.
- **C.** A Model Router deployment in Quality mode, so every prompt goes to the highest-quality model in the pool.
- **D.** Client code that picks a model at random for each request, weighted toward the mini model to save cost.

**Answer: B**

**Why it wins:** Model Router scores each prompt and, in Balanced mode, picks the cheapest model within a small quality band of the best one, all behind one deployment. The effective context window is the smallest one in the subset, so the subset must fit the largest prompt.

**Why the distractors fail:**

- **A:** One flagship for trivial address changes pays the top price where a smaller model gives the same quality.
- **C:** Quality mode ignores cost and always picks the highest-quality eligible model, which breaks requirement (2).
- **D:** Random routing ignores prompt difficulty, so hard storm claims land on the mini model and quality drops unpredictably.

*Review: Matching task demands to model families with Model Router (D1.8; course L1.1, L6.4)*

### Q02 · Case study · D1.12

Claims arrive on an Azure Service Bus queue. Volume jumps 5x every Monday, nights are nearly idle, and triage must hold its p95 of 6 seconds. The model deployment has a fixed tokens-per-minute quota. Which compute design fits?

- **A.** AKS with a fixed node pool sized for the Monday peak, running all week.
- **B.** Azure Functions on a Consumption plan with no instance cap, so every queued claim starts its own instance at once.
- **C.** Azure Container Apps scaled by a KEDA Service Bus queue-length rule, one warm minimum replica for triage, and a maximum replica count sized to the model's TPM quota.
- **D.** One large virtual machine that pulls claims in a single loop, resized to a bigger SKU before each Monday.

**Answer: C**

**Why it wins:** Queue-driven KEDA scaling follows the Monday burst and shrinks at night, one warm replica keeps cold starts out of the p95, and capping replicas at what the TPM quota can serve stops scale-out from turning into a wall of HTTP 429 errors.

**Why the distractors fail:**

- **A:** A fixed pool sized for the peak pays for Monday capacity seven days a week.
- **B:** Unbounded fan-out floods the fixed TPM quota, so the extra instances mostly collect 429 errors and add retries.
- **D:** One loop on one VM can't absorb a 5x burst, and resizing by hand is slow and error-prone.

*Review: Compute components for scalability, reliability and cost (D1.12; course L1.4, L6.4)*

### Q03 · Case study · D1.13

ClaimForge emits about 30 spans per claim. Requirement (3) says ingestion cost must stay low, yet every failed claim, and every claim slower than 6 seconds, must keep its full trace. Which sampling design fits?

- **A.** Head sampling at 5% in each service's SDK, so the keep-or-drop decision is made when each trace starts.
- **B.** Sample each span independently at 5%, so storage drops evenly across all services.
- **C.** Export every span to an OpenTelemetry Collector that applies tail-based sampling: keep all traces with errors or latency over 6 seconds, plus a small probabilistic share of the rest.
- **D.** Create spans only for claims that fail, so successful claims cost nothing.

**Answer: C**

**Why it wins:** Tail-based sampling decides after a trace completes, so it can see the error status and the duration before choosing. Failed and slow claims are always kept whole, while a small share of healthy traces keeps a baseline at a fraction of the cost.

**Why the distractors fail:**

- **A:** A head decision is made before the outcome is known, so 95% of failed claims are dropped with everything else.
- **B:** Independent span sampling breaks traces apart, so almost no claim keeps its full path.
- **D:** Nobody knows upfront which claim will fail, and with no healthy traces there's no baseline.

*Review: Observability components: tail-based trace sampling (D1.13; course L1.6, L6.5)*

### Q04 · Case study · D1.14

Requirement (4) asks for quality drift on live ClaimForge traffic to be caught within 1 hour. Offline evaluations already run before each release. What should the monitoring design add?

- **A.** A weekly batch evaluation over the previous week's conversations.
- **B.** An alert on the HTTP 5xx error rate, since quality problems always surface as errors.
- **C.** A thumbs-down button in the claims portal as the only quality signal.
- **D.** Continuous evaluation that samples live responses under an hourly run cap, sends scores to Application Insights, and fires a log alert when the 1-hour average falls below baseline.

**Answer: D**

**Why it wins:** Continuous evaluation scores a sample of real production responses as they happen, so drift shows up in the scores within the hour. The run cap bounds evaluation cost, and the scheduled log alert turns a score drop into an action.

**Why the distractors fail:**

- **A:** A weekly batch can find drift up to a week late.
- **B:** Drifting answers are still fluent HTTP 200 responses, so an error-rate alert stays green.
- **C:** Feedback buttons are sparse and skewed toward angry users, and they give no hourly baseline.

*Review: Monitoring: online evaluation and behavioral drift detection (D1.14; course L6.1, L6.6)*

### Q05 · Case study · D1.12

Over a weekend, the coverage agent's model deployment moved to a newer model version on its own, and coverage answers changed with no release. Which change enforces requirement (4) for model versions?

- **A.** Set the deployment's version upgrade option to upgrade once a new default version is available.
- **B.** Pin the deployment with the NoAutoUpgrade option in Bicep, record the model version on every trace, and promote a new version through a second deployment after it passes evaluation.
- **C.** Add a line to the system prompt that tells the model which version it is.
- **D.** Send coverage requests through Model Router in Quality mode.

**Answer: B**

**Why it wins:** NoAutoUpgrade keeps the deployment on its pinned version, so behavior changes only when you release. A new version goes into a second deployment, earns its evaluation evidence, then takes traffic, and the version on each trace keeps replays honest.

**Why the distractors fail:**

- **A:** That option is exactly what caused the silent weekend change.
- **C:** A prompt can't control which model version serves the request.
- **D:** The router picks among models per prompt, which adds variation instead of pinning a version.

*Review: Compute reliability: pinned model versions and evaluated promotion (D1.12; course L1.1, L7.8)*

### Q06 · Scenario · D1.1

A support workflow uses 12 micro-agents, each holding one tool. A typical request crosses 11 handoffs, takes 20 seconds, and repeats context at every hop. Most agents share the same data and permissions. How should you re-decompose it?

- **A.** Add a 13th agent that summarizes context between the other twelve.
- **B.** Merge agents that share data, permissions, and model needs into a few domain agents that each hold several related tools, and keep separate agents only where a real boundary exists.
- **C.** Keep all 12 agents and run every handoff in parallel.
- **D.** Replace every agent with one prompt that lists all 12 tools and has no boundaries at all.

**Answer: B**

**Why it wins:** An agent boundary should earn its cost: a different permission set, model, owner, or context. Grouping related tools into a few domain agents removes most handoffs and repeated context, while the real boundaries stay separate.

**Why the distractors fail:**

- **A:** Another agent adds one more hop and more tokens to every request.
- **C:** Dependent steps can't run in parallel, and the handoff overhead stays.
- **D:** Removing every boundary also removes the security and ownership limits that some steps need.

*Review: Decomposing goals into workflows, agents and tools (D1.1; course L1.3, L5.2)*

### Q07 · Choose two · D1.3

An advisory cost-optimization agent has drafted recommendations for six months. Leadership now wants it to apply some changes on its own. Which TWO updates to its agent specification are sound?

- **A.** Grant full autonomy, because six months without complaints proves it's safe.
- **B.** Add a bounded-autonomy tier limited to reversible changes under a fixed monthly cost threshold, and keep everything else advisory.
- **C.** Let the agent decide for itself which changes count as low risk.
- **D.** Graduate on evidence: compare its past recommendations with human decisions, promote only above an agreed agreement rate, and demote automatically after an error.
- **E.** Turn off its decision logging once it acts alone, to save storage.

**Answer: B + D**

**Why it wins:** A bounded tier makes the new autonomy explicit, small, and reversible, and the agent's measured track record decides the promotion, with an automatic step back when it errs.

**Why the distractors fail:**

- **A:** Silence isn't evidence; nobody measured how often its advice was right.
- **C:** An agent that defines its own risk has no boundary.
- **E:** Acting alone calls for more audit evidence, never less.

*Review: Agent personas, scopes, boundaries and autonomy levels (D1.3; course L1.3, L5.6)*

### Q08 · Scenario · D1.7

Session memory keeps each conversation as one Cosmos DB item that is rewritten on every turn. By turn 40 the item is 300 KB, and each write costs far more RU than the first. How should you redesign session state?

- **A.** Store each turn as its own small item in the session's partition with a TTL, plus a compact running-summary item that agents read first.
- **B.** Raise the container's provisioned throughput until the writes stop throttling.
- **C.** Move every session item to one shared partition key value.
- **D.** Turn off indexing on the container so writes become free.

**Answer: A**

**Why it wins:** Write cost grows with item size, so rewriting a growing document makes every turn more expensive. Appending small turn items keeps each write cheap, the TTL expires old sessions, and the summary item gives agents fast context.

**Why the distractors fail:**

- **B:** More throughput pays for the growth instead of removing it.
- **C:** One shared partition value creates a hot partition and changes nothing about item size.
- **D:** Writes still consume RU, and the queries agents rely on become far more expensive.

*Review: Memory architectures: session state, item size and RU cost (D1.7; course L1.5, L3.1)*

### Q09 · Scenario · D1.6

An investigation agent takes 3 to 6 minutes per request. Users can't tell it is working, so they resubmit, which doubles token spend and creates duplicate cases. Which human-AI experience (HAX) design fixes both problems?

- **A.** Hide the agent until it finishes, then show the full answer at once.
- **B.** Stream step-by-step progress with an honest time estimate and a Cancel action, and show the running job when the same user resubmits the same case.
- **C.** Show a spinner and block the Submit button for 10 minutes.
- **D.** Switch to a smaller model so the agent finishes faster, whatever the quality.

**Answer: B**

**Why it wins:** Visible progress and an estimate set expectations, Cancel keeps people in control, and recognizing a resubmit of the same case shows the job that is already running, so no tokens are spent twice and no duplicate case appears.

**Why the distractors fail:**

- **A:** Silence is exactly what drives users to resubmit.
- **C:** A blind lockout frustrates users and still gives no sense of progress or control.
- **D:** Trading quality for speed dodges the design problem and still adds no progress or deduplication.

*Review: Human-AI experience (HAX) controls and responsible AI (D1.6; course L1.3, L5.6)*

### Q10 · Scenario · D1.15

Developers want to inspect agent traces on their laptops before they push, without sending telemetry to the production Application Insights resource or holding its connection string. What should the dev environment provide?

- **A.** The production connection string in each developer's .env file, filtered later by a developer tag.
- **B.** Console print statements in place of spans during development.
- **C.** A shared developer login to the production workspace with read-only access.
- **D.** An OTLP exporter that targets the local trace viewer in the Foundry Toolkit for VS Code, switched by environment configuration.

**Answer: D**

**Why it wins:** Exporting OTLP to the Foundry Toolkit's local trace viewer shows developers the same spans they will ship, while production telemetry and its connection string stay off developer machines.

**Why the distractors fail:**

- **A:** Production secrets on laptops leak easily, and dev noise lands in production data.
- **B:** Print statements show no span tree, so the tracing you'll ship goes untested.
- **C:** A shared login breaks individual accountability and shows production data instead of local traces.

*Review: Developer tools for the SDLC: local tracing in VS Code (D1.15; course L1.2, L6.5)*

## D2: Develop multi-agent solutions in Azure

### Q11 · Code completion · D2.14

The gateway already runs a semantic cache lookup on inbound requests, yet the hit rate stays at zero. Complete the outbound policy so completions are written to the semantic cache for 10 minutes.

```xml
<inbound>
  <base />
  <llm-semantic-cache-lookup score-threshold="0.05"
      embeddings-backend-id="embeddings-backend"
      embeddings-backend-auth="system-assigned">
    <vary-by>@(context.Subscription.Id)</vary-by>
  </llm-semantic-cache-lookup>
</inbound>
<outbound>
  <base />
  <BLANK_1>
</outbound>
```

- **A.** `<cache-store duration="600" />`
- **B.** `<llm-semantic-cache-lookup duration="600" />`
- **C.** `<llm-semantic-cache-store duration="600" />`
- **D.** `<llm-token-limit tokens-per-minute="600" />`

**Answer: C**

**Why it wins:** llm-semantic-cache-store writes each completion into the semantic cache for the given number of seconds, so later prompts that are close enough in meaning can hit it. With no store step, the lookup never finds anything.

**Why the distractors fail:**

- **A:** cache-store pairs with the exact-match cache-lookup policy, so it never fills the semantic cache.
- **B:** A second lookup still writes nothing, and the lookup policy takes no duration.
- **D:** A token limit throttles usage; it stores no responses.

*Review: Caching strategy: semantic caching at the AI gateway (D2.14; course L5.7)*

### Q12 · Scenario · D2.15

An ingestion job embeds 2 million chunks with one API request per chunk. It hits the requests-per-minute limit long before the token limit and takes 30 hours. How should you change it?

- **A.** Retry every throttled request immediately until it succeeds.
- **B.** Switch to a larger embedding model so each request does more work.
- **C.** Send chunks as arrays of inputs in each embeddings request, sized to stay within the token limits, with bounded concurrency paced to the TPM quota.
- **D.** Embed only the first 100,000 chunks and skip the rest.

**Answer: C**

**Why it wins:** The embeddings API accepts many inputs per request, so batching turns millions of tiny requests into thousands, which removes the RPM bottleneck, and pacing concurrency to the TPM quota keeps the job fast without throttling.

**Why the distractors fail:**

- **A:** Instant retries add requests and deepen the throttling.
- **B:** A bigger model costs more per token and still sends one request per chunk.
- **D:** Skipping chunks leaves most of the corpus unsearchable.

*Review: Scaling and batching: batched embeddings within rate limits (D2.15; course L3.3, L6.4)*

### Q13 · Ordered steps · D2.19

You are building one reusable middleware pipeline for every agent's model calls: tracing, authorization, a response cache, and a token budget guard. In which order should a request pass through them?

- **A.** 1. Response cache → 2. Token budget guard → 3. Authorization → 4. Tracing
- **B.** 1. Tracing and correlation → 2. Authorization → 3. Response cache lookup → 4. Token budget guard, then the model call
- **C.** 1. Token budget guard → 2. Response cache → 3. Tracing → 4. Authorization
- **D.** 1. Authorization → 2. Model call → 3. Token budget guard → 4. Tracing

**Answer: B**

**Why it wins:** Tracing sits outermost, so even denied requests get a correlation ID. Authorization runs before the cache, so no caller reads an answer it may not see. A cache hit returns before any tokens are spent, and the budget guard then checks only real model calls.

**Why the distractors fail:**

- **A:** Serving from the cache before authorization can hand a cached answer to an unauthorized caller.
- **C:** Charging the budget before the cache bills hits that cost nothing, and late tracing misses early failures.
- **D:** A budget check after the model call can't prevent overspend, and tracing last loses the request's context.

*Review: Middleware for reusable capabilities: logging, authorization, caching (D2.19; course L5.7)*

### Q14 · Code completion · D2.17

A LangGraph claims workflow runs five nodes in about 40 seconds. The UI must show progress as each node finishes, sending only what that node changed. Complete the streaming loop.

```python
config = {"configurable": {"thread_id": claim_id}}

for chunk in graph.stream(
    {"messages": [user_msg]},
    config=config,
    stream_mode="<BLANK_1>",
):
    node, update = next(iter(chunk.items()))
    push_progress(claim_id, node, update)
```

- **A.** values
- **B.** updates
- **C.** messages
- **D.** debug

**Answer: B**

**Why it wins:** updates streams one chunk per node as it finishes, keyed by the node name and holding only that node's state changes, so the UI shows real progress with small payloads.

**Why the distractors fail:**

- **A:** values streams the full state after every step, so the payload grows with the state.
- **C:** messages streams LLM tokens with metadata, which shows text instead of node progress.
- **D:** debug streams verbose internal events meant for troubleshooting.

*Review: Multi-agent orchestration frameworks: LangGraph streaming (D2.17; course L5.4)*

### Q15 · Scenario · D2.12

An orchestrator calls all five specialists for every customer request, then merges their answers. Usage data shows that 80% of requests need exactly one specialist. How should you change the orchestration pattern to cut cost?

- **A.** Keep the fan-out and move every specialist to the flagship model to improve the merged answer.
- **B.** Replace the orchestrator with a peer-to-peer group chat in which the specialists decide who answers.
- **C.** Run the five specialists sequentially, so each one can read the previous answers.
- **D.** Add conditional routing: a lightweight intent classifier sends each request to the one matching specialist and fans out only when the intent is ambiguous or spans domains.

**Answer: D**

**Why it wins:** Routing sends the common single-domain request to one specialist, so most traffic drops four of its five specialist calls, while fan-out stays available for the minority of requests that need it.

**Why the distractors fail:**

- **A:** The fan-out still pays for five calls, now at a higher price.
- **B:** An open-ended peer chat adds turns and has no clear stopping point.
- **C:** Sequential calls keep all five costs and add latency on top.

*Review: Orchestration patterns: conditional routing over fan-out (D2.12; course L5.1, L5.2)*

### Q16 · Scenario · D2.13

Approvers in Teams now approve 99.6% of agent payout requests, most within 3 seconds, and audits find approved payouts that break policy. How should you redesign the human-in-the-loop process?

- **A.** Add more approvers so that each one sees fewer requests.
- **B.** Remove the approval step, since approvers add no value.
- **C.** Ask the agent to write longer explanations for every request.
- **D.** Route by risk: auto-approve low-risk payouts under policy with sampled audits, and send high-risk ones with highlighted evidence and policy checks, requiring a reason to approve.

**Answer: D**

**Why it wins:** Near-total approval in seconds is automation bias from too many low-value requests. Risk tiers cut the volume so people focus on the cases that matter, highlighted evidence helps them judge, and a required reason makes each approval deliberate.

**Why the distractors fail:**

- **A:** Spreading the same flood thinner keeps every approval a reflex.
- **B:** Dropping review removes the only check on risky payouts.
- **C:** Longer text adds reading time without making the risky cases stand out.

*Review: Human-in-the-loop processes: approvals, overrides and edge cases (D2.13; course L5.6)*

### Q17 · Scenario · D2.1

An agent chains turns with previous_response_id and passes its policy in the instructions parameter only on the first call. From turn two onward, replies ignore the policy. What should you change?

- **A.** Send the instructions on every call, because instructions from an earlier response aren't carried over when you chain with previous_response_id.
- **B.** Raise the temperature so the model explores more of the earlier context.
- **C.** Start a brand-new conversation on every turn so the first-call behavior repeats.
- **D.** Paste the policy into the first user message so it stays in the history.

**Answer: A**

**Why it wins:** Chained calls inherit the earlier input and output items, while instructions apply only to the call that sends them. Re-sending the policy as instructions on each call keeps it at system priority on every turn.

**Why the distractors fail:**

- **B:** Temperature changes randomness; it can't restore missing instructions.
- **C:** Fresh conversations lose all the history the chain exists to keep.
- **D:** A user message carries user-level authority and can be truncated away as the history grows.

*Review: Prompt engineering: injecting instructions across chained turns (D2.1; course L2.1, L2.2)*

### Q18 · Scenario · D2.3

A gpt-4.1 agent writes excellent claim summaries, but it is expensive at scale. You want gpt-4.1-mini to do the job. Which fine-tuning data and frequency strategy fits?

- **A.** Distill: fine-tune gpt-4.1-mini on gpt-4.1 outputs filtered by evaluator scores, test against a frozen holdout set, and retrain when evaluations show drift or enough new data arrives.
- **B.** Fine-tune on every production trace, including failed ones, and retrain automatically every night.
- **C.** Fine-tune gpt-4.1 itself so that it becomes cheaper per token.
- **D.** Skip evaluation and switch traffic to the fine-tuned model as soon as training finishes.

**Answer: A**

**Why it wins:** Distillation moves a strong model's behavior into a cheaper one, and filtering by evaluator scores keeps only good examples. A frozen holdout proves the student matches the teacher, and evidence-based retraining avoids paying for runs that change nothing.

**Why the distractors fail:**

- **B:** Failed traces teach the failures, and blind nightly retraining adds cost and churn.
- **C:** Fine-tuning doesn't lower a model's per-token price.
- **D:** Without evaluation, nobody knows whether the cheaper model still does the job.

*Review: Fine-tuning strategy: distillation, data selection and frequency (D2.3; course L2.4)*

### Q19 · Scenario · D2.4

A RAG prompt puts the formatting rules first, then 30 retrieved chunks, then the question. Answers often ignore the rules, and the agent misses facts buried mid-context. How should you restructure the injected context?

- **A.** Add more chunks so the right facts appear several times.
- **B.** Move the question to the very top and the rules into the middle.
- **C.** Keep the rules in the system instructions, repeat the key constraints after the context, and inject fewer, reranked chunks with the most relevant nearest the question.
- **D.** Shrink every chunk to one sentence, whatever its content.

**Answer: C**

**Why it wins:** Models weigh the start and the end of a long context most, and material in the middle is the easiest to miss. Repeating the constraints near the end, and placing fewer, better chunks close to the question, keeps both rules and facts in view.

**Why the distractors fail:**

- **A:** More chunks bury the facts deeper and cost more tokens.
- **B:** Rules placed mid-context are the easiest part to lose.
- **D:** One-sentence chunks strip the context that makes facts usable.

*Review: Context management: ordering injected context (D2.4; course L2.2, L2.5)*

### Q20 · Code completion · D2.5

A memory recall query must stay under a budget of 10 RU. Complete the code that reads the request charge of the query that just ran, so you can record it on the trace.

```python
rows = list(container.query_items(
    query=sql,
    parameters=[{"name": "@qvec", "value": qvec}],
    partition_key=[tenant_id, "episodic"],
))
headers = container.client_connection.last_response_headers
ru = float(headers["<BLANK_1>"])
span.set_attribute("memory.query_ru", ru)
```

- **A.** x-ms-activity-id
- **B.** x-ms-session-token
- **C.** x-ms-request-charge
- **D.** x-ms-continuation

**Answer: C**

**Why it wins:** x-ms-request-charge reports the request units the last operation consumed. Reading it after the query runs lets you record RU per recall on the span and alert when a query breaks its budget.

**Why the distractors fail:**

- **A:** The activity ID identifies the request for troubleshooting; it carries no cost.
- **B:** The session token tracks session consistency; it says nothing about cost.
- **D:** The continuation token resumes paging; it reports no RU.

*Review: Memory strategies: storage cost and RU budgets in Cosmos DB (D2.5; course L3.1, L3.2)*

### Q21 · Choose two · D2.6

An Azure AI Search index holds 40 million 1,536-dimension vectors, and vector storage is now the largest cost. You must shrink it sharply while keeping recall close to today's. Which TWO steps should you take?

- **A.** Enable scalar or binary quantization on the vector field through a compression configuration.
- **B.** Lower k from 50 to 3 so that fewer vectors are stored.
- **C.** Delete the vector field and switch to keyword search only.
- **D.** Keep the original vectors for rescoring and set oversampling, so candidates found on compressed vectors are re-ranked at full precision.
- **E.** Store each vector twice, in two fields, for redundancy.

**Answer: A + D**

**Why it wins:** Quantization stores compressed vectors that are several times smaller, and oversampling with rescoring on the originals recovers most of the precision lost to compression, so cost drops while recall stays close.

**Why the distractors fail:**

- **B:** k changes how many results return; it stores nothing less.
- **C:** Keyword-only search loses semantic recall entirely.
- **E:** Duplicate vectors double the storage cost.

*Review: RAG architecture: vector compression and retrieval quality (D2.6; course L3.3)*

### Q22 · Code completion · D2.8

The agent ran the tool the model requested, but the follow-up call fails with HTTP 400 because the tool output isn't linked to the request. Complete the function call output item in the Responses API.

```python
outputs = []
for item in response.output:
    if item.type == "function_call":
        result = run_tool(item.name, json.loads(item.arguments))
        outputs.append({
            "type": "function_call_output",
            "<BLANK_1>": item.call_id,
            "output": json.dumps(result),
        })
followup = client.responses.create(
    model="gpt-4.1", previous_response_id=response.id,
    input=outputs, tools=tools)
```

- **A.** call_id
- **B.** tool_call_id
- **C.** id
- **D.** function_name

**Answer: A**

**Why it wins:** call_id links each function_call_output to the function_call that requested it, so the model receives each result for the right call and the chained request validates.

**Why the distractors fail:**

- **B:** tool_call_id is the Chat Completions field; the Responses API expects call_id.
- **C:** id is the item's own identifier, which differs from the call ID the output must reference.
- **D:** function_name isn't a field of the output item, and a name can't identify one specific call.

*Review: Integrating external resources: function calling in the Responses API (D2.8; course L4.1)*

### Q23 · Scenario · D2.10

A long-running agent call fails with HTTP 400 because the input exceeds the model's context window. The retry policy retries it three times with backoff, and every retry fails the same way. How should error handling change?

- **A.** Raise the retry count to 10, with longer backoff.
- **B.** Classify it as non-retryable as-is: compact or trim the input, or route to a larger-context deployment, then retry once with the changed request.
- **C.** Retry the same request on another region's deployment of the same model.
- **D.** Return the raw error to the user and end the session.

**Answer: B**

**Why it wins:** A context-length error is deterministic, so repeating the same request can't succeed. Changing the request, by compacting history or moving to a model with a larger window, is the only fallback that can work, and it deserves one retry.

**Why the distractors fail:**

- **A:** More retries of an identical request repeat the same failure at more cost.
- **C:** The same model has the same context window in every region.
- **D:** Ending the session gives up when a smaller request would have worked.

*Review: Error handling and fallbacks: retryable versus non-retryable (D2.10; course L4.4)*

### Q24 · Choose two · D2.11

A knowledge tool returns its top five chunks even when none of them match, and the agent then answers from irrelevant text. Which TWO result checks should you implement?

- **A.** Tell the model to be careful with weak sources.
- **B.** Drop chunks below a reranker score threshold, and when nothing passes, return a 'no reliable source' result that routes to a fallback answer or a human.
- **C.** Always pass all five chunks so the model has more to choose from.
- **D.** Raise the temperature so the model doesn't over-trust the chunks.
- **E.** Require the answer to cite chunk IDs, and verify in code that every cited ID was in the returned results.

**Answer: B + E**

**Why it wins:** A score threshold stops weak matches from ever reaching the model, and an explicit no-result path keeps the agent honest, while code-checked citations catch answers that claim sources the tool never returned.

**Why the distractors fail:**

- **A:** Advice to the model is no check; weak chunks still arrive.
- **C:** More irrelevant text makes grounded answers less likely.
- **D:** Randomness doesn't measure relevance.

*Review: Tool result validation and quality checks for retrieval (D2.11; course L4.4, L3.3)*

### Q25 · Scenario · D2.18

You classify 3 million messages a day into 12 fixed intents. The current LLM call costs too much and adds 900 ms. You need latency under 50 ms and predictable cost. What should you implement?

- **A.** A frontier reasoning model with a long prompt that lists all 12 intents.
- **B.** The same LLM call with a semantic cache in front of it.
- **C.** A zero-shot LLM classifier that also writes a short explanation for each label.
- **D.** A small Hugging Face Transformers classifier fine-tuned on labeled intents and served on dedicated compute, with low-confidence cases sent to the LLM.

**Answer: D**

**Why it wins:** A small fine-tuned encoder labels fixed intents in milliseconds on hardware you size yourself, so the cost is predictable, and routing only low-confidence messages to the LLM keeps the hard cases accurate.

**Why the distractors fail:**

- **A:** A reasoning model is slower and pricier, the opposite of both goals.
- **B:** Varied messages produce few cache hits, and every miss still takes 900 ms.
- **C:** Generating explanations adds tokens and latency to a fixed-label task.

*Review: Advanced capabilities with Hugging Face Transformers (D2.18; course L5.5)*

### Q26 · Choose two · D2.9

Your MCP server runs on Azure Functions. After idle periods, the first tool call takes 4 to 7 seconds, which breaks the agent's 2-second tool budget. Which TWO changes help most?

- **A.** Retry the first call faster from the agent side.
- **B.** Host the server on the Flex Consumption plan with always-ready instances for the MCP function.
- **C.** Move the agent to a larger model.
- **D.** Create HTTP and SDK clients once per instance and reuse them, keeping heavy imports out of the request path.
- **E.** Raise the function timeout to 10 minutes.

**Answer: B + D**

**Why it wins:** Always-ready instances remove the cold start after idle periods, and reusing clients avoids rebuilding connections and loading libraries on every call, so the first tool response fits the budget.

**Why the distractors fail:**

- **A:** Retrying a cold instance adds load and still waits on the cold start.
- **C:** The model doesn't run the tool, so a bigger one changes nothing here.
- **E:** A longer timeout allows slow calls; it doesn't speed them up.

*Review: Designing MCP servers on Azure Functions (D2.9; course L4.2)*

## Case study: Brightwave Telecom (Q27–Q31)

CareLoop is a support platform with router, billing, and retention agents. Requirements: (1) 99.9% monthly availability and p95 under 4 seconds per turn; (2) a $60,000 monthly model budget, alerting at 80%; (3) every escalated chat is reproducible from its trace; (4) a weekly LLM judge, calibrated to human QA, scores quality. Last Tuesday, billing and retention passed one chat back and forth 14 times.

## D3: Evaluate, optimize, and monitor multi-agent solutions

### Q27 · Case study · D3.7

Requirement (1) sets a p95 under 4 seconds per turn. Build the query behind the latency chart: one value per 5-minute window that you can compare directly with that target.

```kusto
requests
| where timestamp > ago(1d)
| where name == "careloop.turn"
| summarize turn_latency = <BLANK_1>
    by bin(timestamp, 5m)
| render timechart
```

- **A.** avg(duration)
- **B.** percentile(duration, 95)
- **C.** max(duration)
- **D.** count()

**Answer: B**

**Why it wins:** percentile(duration, 95) returns the time within which 95% of turns finish, which is exactly the statistic the requirement sets, so each 5-minute point compares directly with 4 seconds.

**Why the distractors fail:**

- **A:** An average hides the slow tail that a p95 target exists to catch.
- **C:** The maximum tracks single outliers, which overstates the tail.
- **D:** count measures traffic volume; it says nothing about latency.

*Review: Monitoring performance and SLA adherence with percentiles (D3.7; course L6.6)*

### Q28 · Case study · D3.6

Replaying the looping chat with its recorded tool responses shows get_offer_eligibility returning eligible: null ever since a tool release renamed that field. Billing hands back whenever eligibility is unknown. What is the root cause and the fix?

- **A.** Model hallucination: raise the temperature so that the agents vary their replies.
- **B.** Too few turns: raise the handoff limit from 14 to 30.
- **C.** Silent tool schema drift: validate tool results against a pinned schema version and fail closed to human escalation, add a contract test, and keep a hop limit as a safety net.
- **D.** Model capacity: move the billing and retention agents to the flagship model.

**Answer: C**

**Why it wins:** The replay pins the failure on the tool contract: a renamed field became null, and two agents kept passing an unresolvable case. Strict schema validation turns that drift into a visible error, the contract test blocks the next rename, and a hop limit stops any loop that remains.

**Why the distractors fail:**

- **A:** The agents behaved consistently; more randomness fixes nothing.
- **B:** More turns let the same loop burn more tokens.
- **D:** A bigger model still receives null from the tool.

*Review: Reliability monitoring: replay-based root cause analysis (D3.6; course L6.8)*

### Q29 · Case study · D3.7

For the last hour, 1% of CareLoop turns have failed. Requirement (1) allows 0.1% failures over the month. How fast is the error budget burning, and what alerting fits?

- **A.** A burn rate of 10, which empties a 30-day budget in about 3 days; page on fast burn over short windows, and open a ticket for slow burn over longer windows.
- **B.** A burn rate of 1, so the budget lasts exactly the month and no alert is needed yet.
- **C.** A burn rate of 100, which empties the budget in about 7 hours; page only when the monthly total is spent.
- **D.** Burn rate can't be measured until the month ends, so review it in the monthly report.

**Answer: A**

**Why it wins:** Burn rate is the observed error rate divided by the allowed one: 1% ÷ 0.1% = 10, so a 30-day budget lasts 30 ÷ 10 = 3 days. Multiwindow burn-rate alerts page quickly for steep burns and open tickets for slow ones.

**Why the distractors fail:**

- **B:** A 1% failure rate is ten times the allowed rate.
- **C:** 1% ÷ 0.1% is 10, and alerting after the budget is gone is too late.
- **D:** Burn rate is computed continuously from recent error rates; waiting a month defeats the budget.

*Review: SLA adherence: error budgets and burn-rate alerting (D3.7; course L6.6)*

### Q30 · Case study · D3.9

Finance wants requirement (2): a $60,000 monthly model budget with an alert at 80%. They also assume spending will stop automatically at $60,000. What should you implement?

- **A.** A Cost Management budget on its own, since it shuts down the deployments at 100%.
- **B.** Raise the deployments' TPM quota so that the budget is reached more slowly.
- **C.** A monthly review of the invoice, with manual shutdowns when needed.
- **D.** A Cost Management budget with an 80% actual alert and a 100% forecast alert to an action group, plus hard ceilings from gateway token quotas, because a budget only alerts.

**Answer: D**

**Why it wins:** Cost Management budgets track spend and notify through action groups; they never stop resources. The forecast alert warns early, and enforcement comes from gateway token quotas that reject calls once an allocation is used up.

**Why the distractors fail:**

- **A:** Budgets notify; they don't stop spending on their own.
- **B:** More quota allows faster spending; it caps nothing.
- **C:** A monthly review finds the overspend after it has happened.

*Review: Monitoring and managing cost: budgets, alerts and quotas (D3.9; course L6.7)*

### Q31 · Case study · D3.5

The pairwise judge in requirement (4) agrees with human QA only 61% of the time. It prefers the longer answer and favors whichever answer it sees first. How should you fix the judge?

- **A.** Judge each pair twice with the positions swapped, count a win only when both verdicts agree, score with a rubric that gives length no credit, and re-measure agreement on the human QA set.
- **B.** Ask the judge to be fair in its system prompt and keep the current setup.
- **C.** Replace the human QA set with the judge's own past verdicts.
- **D.** Cap both answers at 50 words so length can't matter.

**Answer: A**

**Why it wins:** Swapping positions cancels order bias, because an inconsistent pair becomes a tie, and a rubric tied to resolution and accuracy removes the reward for length. Re-measuring against human QA shows whether the judge can be trusted again.

**Why the distractors fail:**

- **B:** A plea for fairness doesn't remove systematic position or length bias.
- **C:** Calibrating a judge against itself hides its errors.
- **D:** Truncation damages good answers and hides real quality differences.

*Review: Continuous improvement: LLM-as-a-judge bias and calibration (D3.5; course L6.2)*

### Q32 · Code completion · D3.10

A worker processes claims from a Service Bus queue, but its spans land in the dependencies table, so request-based dashboards and failure rates miss it. Complete the span so that it lands in the requests table.

```python
tracer = trace.get_tracer("careloop.worker")

async def handle(message):
    ctx = propagator.extract(message.application_properties)
    with tracer.start_as_current_span(
        "process claim",
        context=ctx,
        kind=SpanKind.<BLANK_1>,
    ):
        await triage(message)
```

- **A.** INTERNAL
- **B.** CLIENT
- **C.** CONSUMER
- **D.** PRODUCER

**Answer: C**

**Why it wins:** Application Insights maps SERVER and CONSUMER spans to the requests table, so marking the queue-processing span CONSUMER records it as an incoming operation with duration and success, while extract keeps it inside the sender's trace.

**Why the distractors fail:**

- **A:** INTERNAL is the default kind and maps to dependencies, which is the current problem.
- **B:** CLIENT marks an outgoing call and maps to dependencies.
- **D:** PRODUCER marks sending a message, the other side of the queue, and maps to dependencies.

*Review: Tracing: span kinds and Application Insights tables (D3.10; course L6.5)*

### Q33 · Code completion · D3.2

You need a code-based evaluator that scores memory recall: 1.0 when the agent's reply contains the account ID stored in an earlier session, else 0.0. Complete the class so evaluate() can call it.

```python
class MemoryRecallEvaluator:
    def __init__(self, id_field="account_id"):
        self.id_field = id_field

    def <BLANK_1>(self, *, response, context, **kwargs):
        expected = context[self.id_field]
        hit = expected in response
        return {"memory_recall": 1.0 if hit else 0.0}

result = evaluate(
    data="memory_cases.jsonl",
    evaluators={"memory": MemoryRecallEvaluator()},
)
```

- **A.** __call__
- **B.** evaluate
- **C.** run
- **D.** score

**Answer: A**

**Why it wins:** evaluate() accepts any callable as an evaluator, so a class becomes one by defining __call__ with keyword inputs that match the dataset's columns and returning a dictionary of metric values.

**Why the distractors fail:**

- **B:** A method named evaluate is never invoked; the instance itself must be callable.
- **C:** run is an ordinary method name that the SDK never calls.
- **D:** score is ignored too, so the evaluator fails when the SDK calls the instance.

*Review: Evaluations for memory: custom code-based evaluators (D3.2; course L6.1)*

### Q34 · Code completion · D3.6

Each turn logs a groundedness score. Alert when an agent's average over the last 24 hours falls more than 0.4 below its own 7-day baseline. Complete the query.

```kusto
let scores = customMetrics
    | where name == "groundedness"
    | extend agent = tostring(customDimensions.agent);
let baseline = scores
    | where timestamp between (ago(8d) .. ago(1d))
    | summarize base = avg(value) by agent;
scores
| where timestamp > ago(1d)
| summarize current = avg(value) by agent
| <BLANK_1> baseline on agent
| where base - current > 0.4
```

- **A.** union
- **B.** join kind=inner
- **C.** extend
- **D.** project

**Answer: B**

**Why it wins:** join kind=inner matches each agent's current average with its own baseline row on the agent column, so the final filter can compare the two and keep only agents whose score dropped by more than 0.4.

**Why the distractors fail:**

- **A:** union stacks the rows, so no single row holds both base and current.
- **C:** extend adds computed columns; it can't bring in another table.
- **D:** project keeps chosen columns of one table; it can't bring in the baseline.

*Review: Monitoring reliability: drift and quality regression alerts in KQL (D3.6; course L6.6)*

### Q35 · Code completion · D3.8

The summarizer agent sometimes writes 2,000-token replies, which wrecks the per-turn token budget. Cap the generated tokens at 300 per call in the Responses API.

```python
response = client.responses.create(
    model="gpt-4.1-mini",
    instructions=summary_policy,
    input=ticket_text,
    <BLANK_1>=300,
)
print(response.usage.output_tokens)
```

- **A.** max_output_tokens
- **B.** max_tokens
- **C.** max_completion_tokens
- **D.** truncation

**Answer: A**

**Why it wins:** max_output_tokens is the Responses API's upper bound on generated tokens, reasoning tokens included, so each reply stops at 300 and the turn stays inside its budget.

**Why the distractors fail:**

- **B:** max_tokens is the older Chat Completions parameter, and the Responses API rejects it.
- **C:** max_completion_tokens is the Chat Completions name; the Responses API doesn't accept it.
- **D:** truncation controls how input context is dropped when it overflows; it doesn't cap output.

*Review: Optimizing token usage: token limits and loop controls (D3.8; course L6.4)*

### Q36 · Choose two · D3.3

A 150,000-TPM deployment returns HTTP 429 during bursts, and the p95 turn time keeps climbing. Most calls generate fewer than 400 tokens. Which TWO changes help?

- **A.** Set max_tokens to the model maximum on every call so that no reply is ever cut short.
- **B.** Set realistic output caps near 400 tokens, because the rate limiter counts the requested maximum when it estimates usage.
- **C.** Retry every 429 at once, in parallel, until it succeeds.
- **D.** Trim each prompt by dropping unused tool definitions and stale history, because prompt tokens count in full toward the same estimate.
- **E.** Lower the deployment's quota so that 429 errors happen less often.

**Answer: B + D**

**Why it wins:** The TPM limiter estimates each request from its prompt tokens plus the requested maximum, so tight caps and leaner prompts both fit more calls under the same limit, which cuts the 429s and the waiting behind them.

**Why the distractors fail:**

- **A:** Huge caps inflate every estimate, so throttling gets worse.
- **C:** Instant parallel retries create a retry storm.
- **E:** Less quota means more throttling.

*Review: Optimizing task duration: parallelism and rate limits (D3.3; course L6.4)*

### Q37 · Ordered steps · D3.9

Model spend is growing fast, and nobody can say which business unit drives it. Following the FinOps lifecycle, in which order should you act?

- **A.** 1. Buy reservations for all deployments → 2. Set budgets → 3. Tag resources → 4. Publish reports
- **B.** 1. Enforce strict quotas on every unit → 2. Wait for complaints → 3. Tag the loudest units → 4. Raise their quotas
- **C.** 1. Inform: attribute every token to a unit through tags and gateway logs → 2. Inform: publish showback reports per unit → 3. Optimize: right-size models, cache, and reserve steady load → 4. Operate: enforce budgets, quotas, and policies, then repeat
- **D.** 1. Optimize prompts → 2. Operate budgets → 3. Inform finance → 4. Tag resources at the end of the year

**Answer: C**

**Why it wins:** You can't optimize or govern what you can't attribute, so the lifecycle starts by making spend visible per unit. Optimization then targets the real drivers, and operating controls keep the gains before the cycle repeats.

**Why the distractors fail:**

- **A:** Reservations and budgets set before attribution are guesses.
- **B:** Quotas before visibility hit units blindly and reward whoever complains loudest.
- **D:** Tagging last means every earlier step ran without data.

*Review: Monitoring and managing cost: the FinOps lifecycle (D3.9; course L6.7)*

### Q38 · Choose two · D3.9

The gateway's token metric policy emits a TenantId dimension for 400 tenants, but the chargeback report shows spend for only about 100 of them. Which TWO statements explain and fix this?

- **A.** Extend the metric retention period to two years.
- **B.** Metrics are sampled at 25%, so multiply each total by four.
- **C.** Each custom metric dimension keeps a limited number of unique values, so tenants past the limit are silently dropped; keep only low-cardinality dimensions, such as product line, on the metric.
- **D.** Add a client IP dimension so each tenant gets its own series.
- **E.** Build per-tenant chargeback from the gateway's LLM logs in Log Analytics, which record tokens per request, joined to each caller's subscription.

**Answer: C + E**

**Why it wins:** API Management caps the unique values per metric dimension, and data for new values is discarded without an error. Metrics suit a few low-cardinality dimensions, while per-request logs suit attribution across 400 tenants.

**Why the distractors fail:**

- **A:** Retention can't recover data that was never recorded.
- **B:** There is no sampling factor; the missing tenants were never tracked.
- **D:** Another high-cardinality dimension makes the limit bite even harder.

*Review: Cost monitoring: allocations and chargebacks at scale (D3.9; course L6.7)*

## D4: Secure, govern, and deploy multi-agent solutions

### Q39 · Scenario · D4.1

A FinOps reporting agent reads cost and usage data across one subscription to build weekly reports. It must not create or change budgets, exports, or any resources. Which role should its managed identity get?

- **A.** Cost Management Contributor at the subscription
- **B.** Cost Management Reader at the subscription
- **C.** Contributor at the subscription
- **D.** Owner at the resource group that holds the models

**Answer: B**

**Why it wins:** Cost Management Reader can view cost data and configuration, such as budgets and exports, at its scope and can't change any of them, which is least privilege for a reporting agent.

**Why the distractors fail:**

- **A:** Contributor rights include creating and editing budgets and exports.
- **C:** Contributor can change nearly every resource in the subscription.
- **D:** Owner can do anything, including granting access, and the scope misses the rest of the subscription.

*Review: Resource access: least-privilege RBAC for agents (D4.1; course L7.1)*

### Q40 · Code completion · D4.2

API Management fronts the Foundry model endpoint. The gateway must authenticate to the backend with its own managed identity, so no API key is stored anywhere. Complete the inbound policy.

```xml
<inbound>
  <base />
  <set-header name="api-key" exists-action="delete" />
  <authentication-managed-identity
      resource="<BLANK_1>" />
  <set-backend-service backend-id="foundry-models" />
</inbound>
```

- **A.** https://cognitiveservices.azure.com
- **B.** https://management.azure.com
- **C.** https://vault.azure.net
- **D.** https://graph.microsoft.com

**Answer: A**

**Why it wins:** The policy gets a Microsoft Entra token for the named resource and sends it as a bearer token. Foundry model endpoints accept the Azure AI services audience, cognitiveservices.azure.com, so no key is needed once the identity holds a data-plane role.

**Why the distractors fail:**

- **B:** That audience is Azure Resource Manager, for control-plane calls; the model endpoint rejects it.
- **C:** That audience is Key Vault, so the model endpoint rejects the token.
- **D:** That audience is Microsoft Graph, which the model endpoint doesn't accept.

*Review: Authentication flows: managed identity instead of API keys (D4.2; course L4.3, L7.2)*

### Q41 · Scenario · D4.3

Forty agent replicas read the same partner API secret from Key Vault on every request. Under load, Key Vault returns HTTP 429 and agent calls fail. The secret rotates every 30 days. What should you change?

- **A.** Create a second Key Vault and alternate requests between the two.
- **B.** Cache the secret in memory in each replica, and re-read it from Key Vault only when the cached value fails or a rotation event arrives.
- **C.** Copy the secret into an environment variable at build time.
- **D.** Retry each 429 immediately until Key Vault answers.

**Answer: B**

**Why it wins:** Key Vault throttles high request rates, and Microsoft's guidance is to cache retrieved secrets in memory and re-read only when needed. Refreshing on failure or on a rotation event keeps the cache correct across the 30-day rotation.

**Why the distractors fail:**

- **A:** A second vault doubles the secrets to manage and still reads on every request.
- **C:** A build-time copy goes stale at the first rotation and leaks the secret into images.
- **D:** Instant retries add load and deepen the throttling.

*Review: Secrets management: Key Vault throttling, caching and rotation (D4.3; course L7.3)*

### Q42 · Scenario · D4.4

A full AI Red Teaming Agent scan across all risk categories and attack strategies takes 3 hours and costs too much to run on every pull request. How should you keep shift-left coverage?

- **A.** Run a small scan with a few objectives and the riskiest strategies on each pull request, run the full scan nightly and before each release, and block promotion if either fails.
- **B.** Run the full scan only once a quarter.
- **C.** Drop red teaming from the pipeline and rely on content filters.
- **D.** Run the full scan on every pull request and let developers merge while it runs.

**Answer: A**

**Why it wins:** A small, targeted scan gives every change fast feedback, and the full nightly and pre-release scans keep the depth, so coverage stays continuous while cost and waiting time stay low.

**Why the distractors fail:**

- **B:** Quarterly scans let months of risky changes ship untested.
- **C:** Content filters don't replace adversarial probing of the whole agent.
- **D:** Merging before results arrive means the scan gates nothing.

*Review: Shift-left security with the AI Red Teaming Agent (D4.4; course L7.4)*

### Q43 · Scenario · D4.8

You want to compare a new model version's cost per conversation and its quality scores on real production traffic before any customer sees its answers. Which release methodology fits?

- **A.** Canary: send 5% of customers to the new version.
- **B.** Blue/green: switch all traffic at once and switch back if needed.
- **C.** Big bang: replace the old version over a weekend.
- **D.** Shadow deployment: mirror a sample of live requests to the new version with side-effecting tools stubbed, discard its responses, and score its cost and quality offline.

**Answer: D**

**Why it wins:** Shadowing runs real traffic through the new version while customers still get the current version's answers, so you measure cost and quality on production inputs with zero customer exposure.

**Why the distractors fail:**

- **A:** A canary shows the new answers to real customers.
- **B:** Blue/green exposes every customer at the moment of the switch.
- **C:** A big bang exposes everyone and offers no comparison.

*Review: Choosing a release methodology: shadow, canary, blue/green (D4.8; course L7.8)*

### Q44 · Code completion · D4.9

You want to split traffic 90/10 between two Container Apps revisions of an agent, and roll back by moving the weights. Complete the Bicep configuration.

```bicep
configuration: {
  activeRevisionsMode: '<BLANK_1>'
  ingress: {
    external: true
    targetPort: 8080
    traffic: [
      { revisionName: 'careloop--v7', weight: 90 }
      { revisionName: 'careloop--v8', weight: 10 }
    ]
  }
}
```

- **A.** Single
- **B.** Multiple
- **C.** Canary
- **D.** Parallel

**Answer: B**

**Why it wins:** Multiple revision mode keeps several revisions active at once, which traffic weights require, so a rollback is just a weight change back to the old revision.

**Why the distractors fail:**

- **A:** Single mode keeps only one active revision, so there's nothing to split traffic with.
- **C:** Canary isn't a revision mode; you build a canary from weights in Multiple mode.
- **D:** Parallel isn't a valid revision mode.

*Review: Multi-environment release: rollout and rollback with revisions (D4.9; course L7.8)*

### Q45 · Scenario · D4.10

An evaluation gate compares a candidate with the baseline on 40 test cases. Scores move by up to 0.15 between identical runs, and today the candidate is 0.1 lower. How should the automated gate decide?

- **A.** Fail the release, because any drop below the baseline is a regression.
- **B.** Pass the release, because the drop is smaller than 0.15.
- **C.** Score both versions on the same cases, compute a confidence interval for the paired difference, grow the test set if it is too wide, and fail only when the drop is clearly beyond an agreed tolerance.
- **D.** Rerun the evaluation until the candidate scores higher, then ship.

**Answer: C**

**Why it wins:** A 0.1 drop inside 0.15 of run-to-run noise can't be told apart from chance. A paired comparison with a confidence interval, on a set large enough to be decisive, separates real regressions from noise against a stated tolerance.

**Why the distractors fail:**

- **A:** Failing on noise blocks good releases at random.
- **B:** Passing on noise lets real regressions of the same size through.
- **D:** Rerunning until green is cherry-picking.

*Review: Testing strategy: automated evaluation gates and noise (D4.10; course L7.7)*

### Q46 · Choose two · D4.11

Alert rules and action groups differ between test and production, because people create them by hand in the portal. Which TWO practices should the CI/CD design require?

- **A.** Define alert rules and action groups in Bicep modules, parameterized per environment and deployed by the pipeline.
- **B.** Export production alerts to a spreadsheet each month for review.
- **C.** Let each on-call engineer tune alerts in production as needed.
- **D.** Grant write access on production monitoring resources only to the pipeline's deployment identity, and give engineers Monitoring Reader.
- **E.** Create the alerts in the test portal and copy them to production by hand.

**Answer: A + D**

**Why it wins:** Alerts as code make every environment come from the same reviewed source, and limiting production writes to the pipeline identity stops portal edits from creating the drift again.

**Why the distractors fail:**

- **B:** A spreadsheet documents drift; it doesn't prevent it.
- **C:** Ad hoc edits are exactly what caused the drift.
- **E:** Copying by hand repeats the original problem.

*Review: CI/CD requirements: infrastructure as code for monitoring (D4.11; course L7.8, L6.5)*

### Q47 · Ordered steps · D4.9

Agent API v1 must be retired after v2 ships, with no consumer broken without warning. Which release-management sequence is correct?

- **A.** 1. Delete v1 → 2. Announce the change → 3. Watch for errors → 4. Restore v1 if needed
- **B.** 1. Announce deprecation with Deprecation and Sunset headers on v1 responses → 2. Track v1 calls per consumer by version → 3. Help consumers migrate until v1 traffic drains to zero → 4. Remove v1 and release its deployment and quota
- **C.** 1. Move v1's quota to v2 → 2. Let v1 calls fail with 429 → 3. Announce the change → 4. Delete v1
- **D.** 1. Remove v1 → 2. Add Sunset headers to v2 → 3. Track errors → 4. Write the postmortem

**Answer: B**

**Why it wins:** Consumers get advance, machine-readable notice first, version telemetry shows who still depends on v1, the drain proves nobody is left, and only then are v1 and its quota removed.

**Why the distractors fail:**

- **A:** Deleting first breaks every remaining consumer without warning.
- **C:** Starving v1 of quota breaks consumers before anyone is told.
- **D:** Sunset headers belong on the version being retired, and removing v1 first breaks consumers.

*Review: Release management: deprecating and retiring agent versions (D4.9; course L6.7, L7.8)*

### Q48 · Scenario · D4.1

Agents run in a virtual network with no public outbound access. Their traces must still reach Application Insights, and telemetry must not travel over the public internet. What should you configure?

- **A.** Open outbound internet access for the agents' subnet.
- **B.** An Azure Monitor Private Link Scope with a private endpoint in the virtual network, with Application Insights and its workspace added to the scope.
- **C.** A service endpoint for Azure Storage on the agents' subnet.
- **D.** Write traces to local disk and copy them out every night.

**Answer: B**

**Why it wins:** An Azure Monitor Private Link Scope connects the virtual network to Azure Monitor through a private endpoint, so ingestion and queries use private IP addresses with no public egress.

**Why the distractors fail:**

- **A:** Public egress breaks the network requirement.
- **C:** A storage service endpoint doesn't carry Application Insights ingestion.
- **D:** Nightly copies lose live alerting and still need a path out.

*Review: Resource access: network boundaries for telemetry (D4.1; course L7.1)*

### Q49 · Choose two · D4.6

A telecom rule says the retention agent may never promise a bill credit above the customer's plan limit, and compliance needs proof of every blocked promise. Which TWO controls implement this custom guardrail?

- **A.** Add 'never promise large credits' in bold to the system prompt.
- **B.** A deterministic output check that parses any credit amount and compares it with the plan catalog's limit, blocking or rewriting the reply before it is sent.
- **C.** A monthly audit of a random 1% of transcripts.
- **D.** Log each block as a structured event with the trace ID, the plan, and the attempted amount, and alert on spikes.
- **E.** Let the agent decide case by case whether the limit applies.

**Answer: B + D**

**Why it wins:** The catalog comparison enforces the limit in code on every reply, and structured block events give compliance a complete, traceable record, while a spike in blocks reveals a prompt or model regression.

**Why the distractors fail:**

- **A:** Prompt text is advice that persuasive users can talk past.
- **C:** A 1% sample proves nothing about every promise and arrives too late.
- **E:** Case-by-case discretion is the opposite of a fixed limit.

*Review: Custom guardrails for domain-specific constraints (D4.6; course L7.5)*

### Q50 · Scenario · D4.8

You change only a prompt version. You want to expose it to 10% of users, widen it gradually, and turn it off within seconds without a redeployment. What should you use?

- **A.** A feature flag in Azure App Configuration with percentage targeting, read at runtime, that selects the prompt version.
- **B.** A new container image for every prompt version, released by blue/green.
- **C.** Edit the prompt directly in production and watch the dashboards.
- **D.** A separate Foundry resource for the new prompt.

**Answer: A**

**Why it wins:** A runtime feature flag separates release from deployment: targeting widens exposure step by step, and turning the flag off reverts within seconds with no new build.

**Why the distractors fail:**

- **B:** Rebuilding images for a text change is slow, and a rollback still needs a deployment.
- **C:** Editing live gives no gradual exposure and no fast, recorded way back.
- **D:** A new resource adds cost and setup and still gives no percentage rollout.

*Review: Release methodology: feature flags for prompt versions (D4.8; course L7.8)*

## Answer key

Q01: B · Q02: C · Q03: C · Q04: D · Q05: B · Q06: B · Q07: B+D · Q08: A · Q09: B · Q10: D

Q11: C · Q12: C · Q13: B · Q14: B · Q15: D · Q16: D · Q17: A · Q18: A · Q19: C · Q20: C

Q21: A+D · Q22: A · Q23: B · Q24: B+E · Q25: D · Q26: B+D · Q27: B · Q28: C · Q29: A · Q30: D

Q31: A · Q32: C · Q33: A · Q34: B · Q35: A · Q36: B+D · Q37: C · Q38: C+E · Q39: B · Q40: A

Q41: B · Q42: A · Q43: D · Q44: B · Q45: C · Q46: A+D · Q47: B · Q48: B · Q49: B+D · Q50: A
