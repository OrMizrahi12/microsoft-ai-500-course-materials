# Exam AI-500 Expert Architecture Decision Matrix

Meridian OpsGrid AI · Microsoft Certified: Multi-Agent AI Solutions Expert.
Skills and weights checked on Microsoft Learn on 2026-12-05 (study guide
last updated 2026-07-16). Each row says when to choose an option and when to
avoid it; the number is the course lesson that built it. The Signals line
lists the words that point to each pick in a question.

Method: find the constraint, match its signal words, cross out every option
whose "avoid when" fits, then pick. Drill it with the decision drill:
`uv run python src/opsgrid/exam/decision_drill.py`.

| Domain                             | Weight | Skills | Matrix tables    |
|------------------------------------|--------|--------|------------------|
| D1 Architect multi-agent solutions | 15-20% | 15     | 1, 2, 3, 4, 7    |
| D2 Develop multi-agent solutions   | 30-35% | 19     | 1, 2, 3, 4, 5, 6 |
| D3 Evaluate, optimize and monitor  | 20-25% | 10     | 5, 6             |
| D4 Secure, govern and deploy       | 20-25% | 11     | 7, 8, 9          |

## 1. Orchestration patterns · D1 D2

| Pick (lesson)       | Choose when                    | Avoid when                |
|---------------------|--------------------------------|---------------------------|
| Single loop (2.1)   | one goal, one agent, few tools | many roles or reviewers   |
| Sequential (5.1)    | step N needs step N-1          | steps are independent     |
| Parallel (5.1)      | independent, lowest latency    | a branch needs another    |
| Hub-and-spoke (5.1) | a hub routes to few experts    | spokes must talk directly |
| Orchestrator (5.1)  | decompose + checkpoints        | one fixed SOP chain       |
| Peer group (5.1)    | debate, capped rounds          | tight latency or audit    |
| A2A (5.3)           | a partner's opaque agent       | tools you own and type    |

Signals: Sequential "in order" · Parallel "at the same time" · Hub "central router"
Orchestrator "break it down" · Peer "roundtable" · A2A "partner agent"

Trap: a peer chat without a termination condition and max rounds never
ends. Orchestrator means orchestrator-subagent: scoped briefs, durable state.

## 2. Frameworks and hosting · D1 D2

| Pick (lesson)         | Choose when                 | Avoid when                  |
|-----------------------|-----------------------------|-----------------------------|
| Agent Framework (5.1) | Azure-native Python or .NET | team already runs LangGraph |
| LangGraph (5.4)       | cycles, reducers, interrupt | a short linear chain        |
| Foundry hosted (1.4)  | managed runtime, least ops  | sidecars or custom GPU      |
| Container Apps (7.8)  | services, revisions, KEDA   | tiny event handlers         |
| Functions (4.2)       | bursty MCP tool servers     | long stateful agents        |
| AKS (1.4)             | GPU, mesh, full control     | a managed option fits       |

Signals: Agent Framework "AutoGen and Semantic Kernel successor" · LangGraph "cyclic
graph" · Hosted "least overhead" · Container Apps "traffic split" · Functions
"pay per execution" · AKS "custom CNI"

Trap: Container Apps with minimum replicas 1 is never free while idle. Bound
every LangGraph cycle with a revision limit.

## 3. Protocols and integration · D1 D2

| Pick (lesson)      | Choose when                 | Avoid when               |
|--------------------|-----------------------------|--------------------------|
| MCP (4.2, 4.3)     | typed tools you own         | an opaque partner agent  |
| A2A (5.3)          | agent in another org        | a plain typed API call   |
| OpenAPI tool (4.3) | existing REST API + spec    | long tasks, negotiation  |
| Service Bus (1.4)  | durable async, retries, DLQ | interactive, low latency |

Signals: MCP "tools/list", "standard tool interface" · A2A "agent card", "vendor
tenant" · OpenAPI "existing REST API" · Service Bus "dead-letter", "durable"

Trap: shared state between agents still needs an ETag check (If-Match); a
stale write must fail with 412 (5.3).

## 4. Memory and knowledge stores · D1 D2

| Pick (lesson)           | Choose when                 | Avoid when                 |
|-------------------------|-----------------------------|----------------------------|
| Cosmos DB DiskANN (3.1) | durable memory, SQL filters | sub-ms session scratch     |
| Shard key (3.2)         | per-tenant vector isolation | a single-tenant app        |
| Foundry memory (3.1)    | turnkey user preferences    | custom TTL tiers, erasure  |
| Redis (1.5, 5.7)        | session state, TTL, cache   | long-term system of record |
| Foundry IQ (3.3, 3.4)   | document RAG, hybrid rerank | agent-written memories     |

Signals: DiskANN "long-term semantic memory" · Shard key "never scan another tenant"
· Foundry memory "minimal effort" · Redis "session" · Foundry IQ "runbooks"

Trap: the shard key is vectorIndexShardKey on /tenantId; scrub PII before
embedding, because vectors are hard to erase.

## 5. Context window failures · D2 D3

| Pick (lesson)           | Choose when                 | Avoid when                |
|-------------------------|-----------------------------|---------------------------|
| Sliding window (6.3)    | an early rule is lost later | the value changed instead |
| Summary drift (6.3)     | numbers mutate hop by hop   | facts simply missing      |
| Vector-only (6.3)       | exact ID or NOT is missed   | ranking already correct   |
| Entity continuity (6.3) | alias hits the wrong asset  | every ID is explicit      |

Signals: Window "after twelve turns" · Drift "re-summarized" · Vector-only "decoy
ranked first" · Entity "unit 4", "the tripped one"

Fix: pinned slot · anchored JSON state + source pointers · hybrid BM25 + ID
filter + RRF · entity registry in the handoff envelope (2.5, 6.3).

## 6. Caches and Model Router · D2 D3

| Pick (lesson)         | Choose when                   | Avoid when                |
|-----------------------|-------------------------------|---------------------------|
| Prompt cache (5.7)    | 1,024+ static prefix repeats  | dynamic text at the top   |
| Semantic cache (5.7)  | paraphrased repeats, no call  | fresh or personal answers |
| Response cache (5.7)  | identical idempotent reads    | write or mutating tools   |
| Router Balanced (6.4) | lower cost, near-best quality | one pinned model required |
| Router Quality (6.4)  | quality first, cost second    | a tight budget            |
| Router Cost (6.4)     | biggest savings               | accuracy matters most     |

Signals: Prompt "same long system prompt" · Semantic "different words, same question"
· Response "identical request" · Router "mixed traffic, no hand-coded choice"

Trap: a prompt cache still calls the model; a semantic cache at the APIM
gateway skips it. Partition semantic caches by tenant, role and version.

## 7. Identity, auth and secrets · D1 D4

| Pick (lesson)        | Choose when                | Avoid when                  |
|----------------------|----------------------------|-----------------------------|
| Entra Agent ID (7.1) | one identity per agent     | the user's rights needed    |
| On-behalf-of (7.2)   | act for the signed-in user | no user present (daemon)    |
| Impersonation (7.2)  | legacy, tightly scoped     | the default choice          |
| Key Vault RBAC (7.3) | secrets, certs, keys, CMK  | a keyless Entra path exists |

Signals: Agent ID "each agent its own identity", "sponsor" · OBO "on behalf of the
user", "both in the audit" · Key Vault "rotate", "certificate"

Trap: impersonation hides which agent acted. Key Vault uses Azure RBAC mode,
with soft delete and purge protection; legacy access policies are out.

## 8. Guardrails and red teaming · D4

| Pick (lesson)           | Choose when                  | Avoid when                 |
|-------------------------|------------------------------|----------------------------|
| Input guard P1 (7.5)    | jailbreaks before the model  | attacks inside tool output |
| Tool call P2 (7.5)      | allow-list, parameter bounds | read-only, no tools        |
| Tool result P3 (7.5)    | injection in tool results    | the user prompt itself     |
| Output guard P4 (7.5)   | final answer, PII, citations | stopping a tool call       |
| Domain rule (7.5)       | hard rules as code (lockout) | a system prompt alone      |
| Red Teaming Agent (7.4) | pre-release scan, ASR        | production monitoring      |
| Synthetic tests (7.6)   | TPR, FNR and FPR on mixes    | attack-only datasets       |

Signals: P1 "jailbreak", "Base64" · P2 "before the tool runs" · P3 "hidden instruction
in a document" · P4 "final response" · Red teaming "attack success rate"

Trap: a guard that over-refuses fails like one that leaks; validate it on
benign boundary data too (7.6).

## 9. Release and rollback · D4

| Pick (lesson)       | Choose when                 | Avoid when            |
|---------------------|-----------------------------|-----------------------|
| DTAP (7.8)          | every change, one build     | the only safety net   |
| Blue/green (7.8)    | breaking schema or contract | gradual live exposure |
| Canary (7.8)        | prompt, model or tool risk  | breaking changes      |
| Auto rollback (7.8) | metric gates fail           | waiting for a human   |
| Eval gate (7.7)     | block promotion on quality  | unit tests only       |

Signals: DTAP "dev, test, acceptance, prod" · Blue/green "swap", "instant switch" ·
Canary "5% of traffic", "watch metrics" · Rollback "within seconds"

Trap: blue/green moves every user at once; canary moves 5%, then 25%, then
100%, and rolls back on error rate, p95, groundedness or attack success.

## 10. Final cheat sheet

### Exam facts (Microsoft Learn, checked 2026-12-05)

- Pass mark: 700 or more on a 1-1,000 scale. It is scaled, so it may not equal
  70% of the points. Answer everything: some questions are unscored.
- Role-based exams run 100 minutes (120 when labs may appear) and usually hold
  40-60 questions. Microsoft does not publish the exact AI-500 count.
- Microsoft Learn opens inside expert exams: learn.microsoft.com only, without
  Q&A or practice assessments, and the timer keeps running. Look up a detail,
  never every question.
- Question types are not announced; try the exam sandbox. During a break the
  clock runs, and you cannot return to questions seen before it.
- No AI-500 practice assessment is listed yet. Preview features can appear when
  they are commonly used.
- Retakes: 24 hours after the first attempt, then 14 days, at most five a year.

### Seven-day plan

| Day | Focus                       | Do this                                    |
|-----|-----------------------------|--------------------------------------------|
| 1   | D2 Develop (30-35%), part 1 | Tables 2-4; rerun the 3.x and 4.x audits   |
| 2   | D2 Develop, part 2          | Tables 1 and 6; rerun the 5.x audits       |
| 3   | D3 Evaluate (20-25%)        | Tables 5-6; read a trace and a scorecard   |
| 4   | D4 Secure (20-25%)          | Tables 7-9; replay a canary rollback       |
| 5   | D1 Architect (15-20%)       | Draw the capstone stack from memory (8.1)  |
| 6   | Full simulation, timed      | A Section 9 exam; map each miss to a table |
| 7   | Light review, logistics     | Traps, signals, sandbox, ID check, sleep   |

### Renewal roadmap

- Expert certifications expire every year. Renewal is free: a short online
  assessment on Microsoft Learn, unproctored and open book.
- The window opens six months before expiry. Pass it and the certification
  extends one year from the expiration date; retry as often as needed until then.
- Each quarter: rerun this drill, reread the study guide's skills list and update
  any matrix row whose service changed.
