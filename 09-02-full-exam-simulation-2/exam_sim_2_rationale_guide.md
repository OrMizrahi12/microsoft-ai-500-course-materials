# Exam AI-500 Simulation #2: Rationale Guide

Production Orchestration, A2A, Context Failures, Tracing & Zero Trust: 50 questions with answers and full explanations.

These are original practice questions written for this course in an exam style. They are not taken from any real exam, and Microsoft does not publish the real exam's question count or format. Skills are mapped to the Exam AI-500 study guide (skills measured as of July 16, 2026). The simulator's 1000-point score is the raw score times 20, not Microsoft's scaled score.

## How to use this guide

1. Take the timed simulation first (`exam_sim_2.html`, opens offline in any browser).
2. Then read every explanation here, including the ones you got right: each distractor fails for a reason you can reuse.
3. Use the course lesson numbers after each question to review the material behind it.

## Domain coverage

| Domain | Skill area | Weight | Questions |
|---|---|---|---|
| D1 | Architect multi-agent solutions | 15–20% | 10 (Q01–Q10) |
| D2 | Develop multi-agent solutions in Azure | 30–35% | 16 (Q11–Q26) |
| D3 | Evaluate, optimize, and monitor multi-agent solutions | 20–25% | 12 (Q27–Q38) |
| D4 | Secure, govern, and deploy multi-agent solutions | 20–25% | 12 (Q39–Q50) |

## Case study: Corvane Robotics (Q01–Q05)

An industrial robot maker is building ServiceForge, a multi-agent field-service platform on Microsoft Foundry. Requirements: (1) a defect-photo model Corvane fine-tuned from open weights on Hugging Face must run inside Corvane's network, and no customer data may leave it; (2) the warranty team's LangGraph investigation agent on AKS stays as it is, an investigation can take two days, and a warranty flag never rejects a claim on its own; (3) the parts agent orders parts for the signed-in technician, while the scheduling agent runs overnight with no user; (4) most defect photos are routine, but uncertain ones must get a closer look before a technician acts on them.

## Case study: Aerovale Airlines (Q41–Q45)

An airline is building CrewDesk, a multi-agent assistant for crew schedulers on Microsoft Foundry and Azure Container Apps. Requirements: (1) no service may be reachable from the internet, and agent tools may call out only to approved destinations; (2) agents act for the signed-in scheduler, who must never see another crew base's records; (3) every release passes an adversarial safety scan and moves through dev, test, acceptance and production; (4) scheduler conversations span many turns, and a bad release must be reversible in minutes.

## D1: Architect multi-agent solutions

### Q01 · Case study · D1.12

*Case study: Corvane Robotics*

Requirement 1 covers the defect-photo model. Where and how should ServiceForge host it?

- **A.** Package it in a container on Azure Functions Flex Consumption with virtual network integration, so it scales to zero between jobs and only Corvane's own subnets can reach it.
- **B.** Call the public Hugging Face inference service with an access token stored in Azure Key Vault.
- **C.** Deploy it as a serverless API endpoint with pay-as-you-go billing, reached through the hub's private endpoint, so Corvane pays only for tokens and never manages GPU capacity, scaling, or patching.
- **D.** Deploy it to managed compute: a dedicated online endpoint on a GPU instance, with public network access disabled, a private endpoint, and Microsoft Entra token authentication.

**Answer: D**

**Why it wins:** Open and custom models, including Hugging Face weights Corvane fine-tuned itself, deploy to managed compute: a dedicated endpoint on VMs Corvane controls, so it can disable public access, reach it through a private endpoint, and require Entra tokens instead of keys.

**Why the distractors fail:**

- **A:** Functions instances have no GPU, and loading a large vision model on every cold start makes each job wait.
- **B:** A public third-party inference service sends customer photos outside Corvane's network, which requirement 1 forbids.
- **C:** Serverless API endpoints host a fixed set of catalog models billed per token; open and custom weights such as Corvane's own fine-tuned checkpoint deploy to managed compute.

*Review: Open-weight models on Foundry managed compute (D1.12; course L1.4, L5.5)*

### Q02 · Case study · D1.5

*Case study: Corvane Robotics*

The ServiceForge coordinator, built with Microsoft Agent Framework, must hand cases to the warranty team's LangGraph agent and get the verdict back. How should the two agents communicate?

- **A.** Rewrite the warranty graph in Microsoft Agent Framework so every agent runs in one process.
- **B.** Wrap the LangGraph graph as an MCP server tool, register it in the coordinator's tool list, and call it with tools/call, holding the HTTP request open until the investigation returns its verdict.
- **C.** Expose the LangGraph agent as an A2A server with an Agent Card; the coordinator sends a message that creates a task, registers a push notification webhook, and reads the result with tasks/get.
- **D.** Have both agents share one Cosmos DB work-order document: the coordinator writes a request field and polls the document every second until the warranty agent writes its verdict there.

**Answer: C**

**Why it wins:** A2A is the protocol for delegating work to an independent agent built on another framework. A task tracks the long-running investigation, and push notifications tell the coordinator when its state changes, so nothing holds a connection open for two days.

**Why the distractors fail:**

- **A:** Requirement 2 says the LangGraph agent stays as it is; a rewrite adds cost and risk and is not needed for interoperability.
- **B:** An MCP tool call is a short request and response for a tool; a two-day investigation by an autonomous agent cannot sit behind one open HTTP request.
- **D:** One-second polling burns request units for two days and gives no task lifecycle, authentication contract, or cancellation.

*Review: Agent-to-agent protocol choice across frameworks: A2A tasks and push notifications (D1.5; course L1.4, L5.3, L5.4)*

### Q03 · Case study · D1.4

*Case study: Corvane Robotics*

Requirement 3 describes two agents with different callers. Which identity and authentication design should you specify?

- **A.** A separate Microsoft Entra agent identity for each agent: the parts agent uses on-behalf-of with the technician's token, and the scheduling agent uses its own identity with application permissions.
- **B.** On-behalf-of for both agents, with the scheduling agent reusing the last technician token it received during the day and refreshing it overnight as needed.
- **C.** Store each technician's refresh token so both agents can sign in as that technician at any time, day or night.
- **D.** One shared service principal for both agents, with a client secret in Azure Key Vault and every permission either agent might need, so both always authenticate the same way.

**Answer: A**

**Why it wins:** Each agent gets its own identity so its actions are attributable and scoped. An agent working for a signed-in person delegates with on-behalf-of, and an agent with no user present acts as itself with only the application permissions it needs.

**Why the distractors fail:**

- **B:** There is no signed-in user overnight; reusing a stale token borrows someone else's permissions and breaks as soon as it expires.
- **C:** Signing in as the user with stored tokens is impersonation: broad, invisible in the audit trail, and a high-value secret to steal.
- **D:** A shared principal gives both agents every permission, hides which agent acted, and one leak exposes both.

*Review: Agent identity vs on-behalf-of vs impersonation per agent (D1.4; course L1.3, L7.1, L7.2)*

### Q04 · Case study · D1.3

*Case study: Corvane Robotics*

ServiceForge has three agents: dispatch (assigns technicians), warranty (investigates claims), and parts (spends money; orders above $2,000 need a manager). Which autonomy assignment fits?

- **A.** No fixed tiers: each agent compares its own confidence score with a threshold at run time and asks a human only when the score is low, so autonomy adapts to every case automatically.
- **B.** Dispatch: bounded autonomous within scheduling rules. Warranty: advisory, it raises a flag and a person decides. Parts: autonomous under $2,000, human-in-the-loop above it.
- **C.** All three advisory, so a person clicks to confirm every assignment, flag, and parts order.
- **D.** All three agents fully autonomous inside their tool scopes, with every decision logged and a compliance team auditing a sample of the logged decisions each week.

**Answer: B**

**Why it wins:** Autonomy follows the risk of each agent's actions: routine scheduling can run on its own inside rules, a warranty flag must never reject a claim on its own, and spending above the limit waits for a manager.

**Why the distractors fail:**

- **A:** A model's self-reported confidence is not a control; autonomy levels must be fixed in the specification and reviewable.
- **C:** Making the low-risk dispatch work advisory wastes people's time without lowering any real risk.
- **D:** A weekly audit finds wrong rejections and large orders after the damage, breaking requirement 2 and the $2,000 rule.

*Review: Agent personas, scopes, and autonomy levels (D1.3; course L1.3)*

### Q05 · Case study · D1.2

*Case study: Corvane Robotics*

How should ServiceForge's photo-assessment workflow meet requirement 4 without sending every photo to the most expensive path?

- **A.** Run three different models on every photo and take a majority vote, so no single model's mistake can reach a technician, and log every disagreement between the models for the quality team to review.
- **B.** Run the fine-tuned model first; below a calibrated confidence threshold, escalate to a larger multimodal model, and if that is still unsure, to a human reviewer before the technician acts.
- **C.** Send every photo to the largest multimodal model available, since it is the most accurate, and skip the fine-tuned model entirely to keep the workflow simple.
- **D.** Ask the fine-tuned model to add the word 'uncertain' to its answer when it is unsure, and let each technician decide whether to act.

**Answer: B**

**Why it wins:** A confidence-gated cascade sends the routine majority through the cheap specialized model, and only uncertain photos climb to a stronger model and then to a person, so the control loop matches effort to risk.

**Why the distractors fail:**

- **A:** Three models on every photo triples the cost for the routine cases, and a vote still has no human check for the hard ones.
- **C:** Routing every photo to the largest model pays the top price for the routine majority and ignores the model Corvane trained for this job.
- **D:** Self-described uncertainty in text is not calibrated, and nothing stops the technician from acting on an unchecked result.

*Review: Workflow control loops: confidence-gated escalation and human-in-the-loop (D1.2; course L1.3, L5.6)*

### Q06 · Scenario · D1.1

A trip-planning coordinator must stay in charge of the conversation with the traveler. For visa questions it needs a specialist with its own instructions, tools, and model, and it must combine the specialist's answer with flight and hotel details in one reply. How should you compose the two agents?

- **A.** Hand the conversation off to the visa specialist whenever a visa question appears, and let the specialist keep talking with the traveler until the visa topic is closed, then hand it back.
- **B.** Expose the visa specialist to the coordinator as a function tool (agent as a tool), so the coordinator calls it, receives its answer, and writes the combined reply itself.
- **C.** Copy the specialist's instructions and visa tools into the coordinator's own prompt and tool list, and remove the separate visa agent so only one model runs per request.
- **D.** Run both agents in a group chat on every request, with a manager that picks the next speaker, so the visa specialist can add to every answer, including flight and hotel questions.

**Answer: B**

**Why it wins:** An agent wrapped as a tool keeps its own instructions, tools, and model, yet the caller stays in control: the coordinator decides when to call it and composes the final answer. In Microsoft Agent Framework, as_tool() turns an agent into a function tool for another agent.

**Why the distractors fail:**

- **A:** A handoff transfers control of the conversation to the specialist, which breaks the rule that the coordinator stays in charge and writes one combined reply.
- **C:** Merging the prompts loses the specialist's own instructions and model, and grows one prompt and tool list with every new specialty.
- **D:** A group chat adds a manager and extra turns to every request, including the many that never touch visas.

*Review: Composing agents: agent as a tool versus handoff (D1.1; course L1.3, L5.2)*

### Q07 · Choose TWO · D1.7

A coordinator shares context with an internal specialist and with a partner's agent over A2A. The partner must receive only what its task needs, and the coordinator's internal memory must never be exposed. Which TWO designs fit?

- **A.** Expose internal memory to the partner through an MCP tool that runs with the coordinator's credentials and returns any record the partner asks for.
- **B.** Remove personal names from the coordinator's full context and send the rest of it to the partner with every task.
- **C.** Give the partner's agent read access to the shared memory container, filtered by a task ID field, so it can look up whatever context it needs.
- **D.** Define an outbound context contract for each partner skill, with an allow list of fields, and build every A2A message from that contract.
- **E.** Keep internal memory behind the coordinator: the partner receives task inputs and returns artifacts, and never gets a handle to the memory store.

**Answer: D + E**

**Why it wins:** Context sharing across a trust boundary should be explicit and minimal: a per-skill contract decides exactly which fields leave, and memory stays an internal tier that only the coordinator reads.

**Why the distractors fail:**

- **A:** A tool running with the coordinator's credentials hands the partner everything the coordinator can read.
- **B:** Stripping names still sends internal data the task never needed, and other identifiers remain.
- **C:** Direct read access exposes the whole store to the partner, and a task ID filter is the partner's own choice to respect.

*Review: Context sharing and memory boundaries between agents (D1.7; course L1.5, L5.3)*

### Q08 · Scenario · D1.8

A phone-support agent must hold a natural spoken conversation, answer within about a second, and let callers interrupt it mid-sentence. Which model choice fits these task demands?

- **A.** Speech to text, then a reasoning model, then text to speech, called in sequence for every turn, with the reasoning model set to high effort for accuracy.
- **B.** An embedding model that matches each caller utterance to the closest prepared answer and plays its recording.
- **C.** A realtime speech model over a low-latency streaming connection (the Realtime API over WebRTC or WebSocket), with tools for lookups.
- **D.** A text model with a very large context window, so the whole call transcript always fits in every request.

**Answer: C**

**Why it wins:** Realtime speech models take audio in and produce audio out over a streaming connection, which gives the low latency and interruption handling a spoken conversation needs.

**Why the distractors fail:**

- **A:** Three models in sequence add their latencies on every turn, and nothing in the chain handles a caller interrupting.
- **B:** Matching to prepared recordings cannot hold a natural conversation or handle new questions.
- **D:** A large window does not produce or understand speech, and latency is the constraint here.

*Review: Matching task demands to model families: realtime audio (D1.8; course L1.1, L1.3)*

### Q09 · Scenario · D1.9

Forty teams have built agents and MCP servers. Nobody can find what already exists, duplicates keep appearing, and security wants an inventory with owners and lifecycle status. Which integration component should you specify?

- **A.** A naming convention for agent and MCP server resources, so engineers can search for them in the Azure portal.
- **B.** A central registry in Azure API Center that catalogs the organization's MCP servers and agent APIs with owners, versions, and lifecycle stage, used for discovery and governance.
- **C.** A shared wiki page where each team lists its agents and MCP servers with an owner and status column, plus a reminder email every quarter asking owners to keep their entries up to date.
- **D.** One combined MCP server that merges every team's tools into a single endpoint, so there is only one place to look.

**Answer: B**

**Why it wins:** A registry turns scattered endpoints into a governed catalog: teams discover and reuse what exists, and security sees every MCP server and agent API with its owner and stage.

**Why the distractors fail:**

- **A:** Naming conventions help searching but record no owners, versions, or lifecycle status.
- **C:** A hand-edited wiki goes stale and gives security no governed inventory or lifecycle data.
- **D:** Merging every tool into one server destroys ownership boundaries and creates one giant permission scope.

*Review: Integration components: registries for agents and MCP servers (D1.9; course L1.4, L4.3)*

### Q10 · Code completion · D1.15

Your repository has general Copilot instructions. You need extra rules that apply only when someone edits Python files under src/agents. Complete the path-specific instructions file.

```
# .github/instructions/agents.instructions.md
---
<BLANK_1>: "src/agents/**/*.py"
---
- Every agent declares max turns and a token budget.
- Tool inputs and outputs are Pydantic models.
- No keys or endpoints in code; use DefaultAzureCredential.
```

- **A.** globs
- **B.** include
- **C.** applyTo
- **D.** paths

**Answer: C**

**Why it wins:** Path-specific instruction files end in .instructions.md, live in .github/instructions, and start with front matter whose applyTo glob says which files they cover.

**Why the distractors fail:**

- **A:** globs is a front-matter key from another editor's rule files, not from Copilot instruction files.
- **B:** include is not a recognized key, so the rules would never be scoped to the agent files.
- **D:** paths is a GitHub Actions trigger filter, not an instructions key.

*Review: Developer environment and repository AI instructions (D1.15; course L1.2)*

## D2: Develop multi-agent solutions in Azure

### Q11 · Code completion · D2.17

A LangGraph node must start one grading branch per photo, where the number of photos is known only at run time, and all grades must be merged into one list. Complete the routing function.

```
class State(TypedDict):
    photos: list[str]
    grades: Annotated[list[dict], operator.add]

def fan_out(state: State):
    return [<BLANK_1>("grade_photo", {"photo": p})
            for p in state["photos"]]

builder.add_conditional_edges("collect", fan_out, ["grade_photo"])
```

- **A.** interrupt
- **B.** add_edge
- **C.** Command
- **D.** Send

**Answer: D**

**Why it wins:** Returning a list of Send objects from a conditional edge starts one run of grade_photo per item, each with its own input, and the operator.add reducer merges every grade into the shared list.

**Why the distractors fail:**

- **A:** interrupt pauses the graph for human input; it does not start branches.
- **B:** add_edge is a builder method for static edges, not something a routing function returns.
- **C:** Command updates state and routes from inside a node; it does not create one branch per item with its own input.

*Review: Dynamic fan-out in LangGraph with Send and reducers (D2.17; course L5.4)*

### Q12 · Code completion · D2.12

An underwriting peer review must end as soon as the three agents reach consensus, and must never run more than six rounds even if they never agree. Complete the Microsoft Agent Framework workflow.

```
workflow = GroupChatBuilder(
    participants=[underwriter, actuary, compliance],
    selection_func=round_robin,
    termination_condition=has_consensus,
    <BLANK_1>=6,
).build()
```

- **A.** max_rounds
- **B.** max_iterations
- **C.** timeout_seconds
- **D.** recursion_limit

**Answer: A**

**Why it wins:** In a group chat the termination condition ends the chat early on consensus, and max_rounds is the hard ceiling that stops a peer discussion that never converges.

**Why the distractors fail:**

- **B:** max_iterations is not a GroupChatBuilder argument.
- **C:** A time limit is not a round limit: fast agents could still run many rounds, and slow ones would be cut off mid-round.
- **D:** recursion_limit is a LangGraph run setting, not a GroupChatBuilder argument.

*Review: Peer-to-peer group chat orchestration in Agent Framework (D2.12; course L5.1)*

### Q13 · Scenario · D2.17

A LangGraph assistant with a persistent checkpointer sometimes shows one technician the draft another technician was writing. Every request is invoked with the config thread_id set to 'service-desk'. What should you change?

- **A.** Use a unique thread ID per conversation, such as the user ID plus a conversation ID, because the checkpointer saves and resumes state per thread.
- **B.** Add the technician's name to the graph state, and instruct every node in its prompt to ignore any draft whose author field does not match the technician who sent the request.
- **C.** Clear the checkpoint after every step, so no draft remains for another technician to see.
- **D.** Switch to the in-memory checkpointer, which keeps each technician's state in the memory of the process that served them.

**Answer: A**

**Why it wins:** A thread is LangGraph's unit of conversation state: one fixed thread ID means every user reads and writes the same checkpoint, so each conversation needs its own ID.

**Why the distractors fail:**

- **B:** A prompt asking nodes to ignore data is not isolation; the shared thread still mixes everyone's state.
- **C:** Clearing checkpoints after every step destroys resumability, the reason for having a checkpointer.
- **D:** The in-memory checkpointer still keys state by thread ID and also loses everything on restart.

*Review: LangGraph threads, checkpointers, and state isolation (D2.17; course L5.4)*

### Q14 · Code completion · D2.18

An instruction-tuned open-weight model rambles because the role messages were joined into one plain string. Complete the call so the prompt uses the model's own role markers and ends where the assistant should start.

```
tok = AutoTokenizer.from_pretrained(model_id)
model = AutoModelForCausalLM.from_pretrained(model_id, device_map="auto")

messages = [{"role": "system", "content": policy},
            {"role": "user", "content": ticket_text}]
inputs = tok.<BLANK_1>(messages, add_generation_prompt=True,
                       return_dict=True, return_tensors="pt").to(model.device)
out = model.generate(**inputs, max_new_tokens=256)
```

- **A.** batch_decode
- **B.** encode
- **C.** from_pretrained
- **D.** apply_chat_template

**Answer: D**

**Why it wins:** apply_chat_template formats the messages with the chat template stored with the model, and add_generation_prompt appends the assistant header so the model answers instead of continuing the user's text.

**Why the distractors fail:**

- **A:** batch_decode turns token IDs back into text, the opposite direction.
- **B:** encode tokenizes one plain string and knows nothing about roles or the model's template.
- **C:** from_pretrained loads a tokenizer or model; it does not format messages.

*Review: Hugging Face Transformers chat templates for open-weight agents (D2.18; course L5.5)*

### Q15 · Scenario · D2.18

Eight agents call one open-weight model on managed compute. A small web app runs a Transformers pipeline per request, so requests queue while the GPU sits half idle. The agents expect an OpenAI-compatible chat route. What should you change?

- **A.** Serve the model with vLLM or Text Generation Inference, which batch requests continuously, behind the managed online endpoint with an OpenAI-compatible chat route.
- **B.** Add a second web worker process on the same GPU that runs another pipeline copy, and put a round-robin load balancer in front so the two workers share the agents' requests.
- **C.** Move to CPU instances and scale out to twenty of them.
- **D.** Load a copy of the model inside each of the eight agent processes with device_map set to auto, so every agent gets its own model instance and never waits for the shared one.

**Answer: A**

**Why it wins:** Serving engines batch many requests together on the GPU and manage the attention cache efficiently, which raises throughput and keeps the GPU busy, and they expose the OpenAI-style route the agents already speak.

**Why the distractors fail:**

- **B:** A second pipeline copy doubles memory use, and each worker still handles one request at a time.
- **C:** CPU generation for a large model is far slower per token than a GPU, whatever the instance count.
- **D:** Eight copies of the weights multiply memory use and cost, and agent processes rarely have a GPU at all.

*Review: Serving Hugging Face models for multi-agent workloads (D2.18; course L5.5)*

### Q16 · Code completion · D2.16

A partner's Agent Card declares streaming: true. Your client must receive status updates and artifacts over one Server-Sent Events connection while the task runs. Complete the A2A request.

```
payload = {
    "jsonrpc": "2.0", "id": "req-41",
    "method": "<BLANK_1>",
    "params": {"message": {"role": "user", "messageId": "m-41",
        "parts": [{"kind": "text", "text": "Assess work order 7731"}]}}
}
async with client.stream("POST", agent_url, json=payload,
                         headers=auth_headers) as resp:
    async for line in resp.aiter_lines():
        handle_event(line)
```

- **A.** tools/call
- **B.** tasks/get
- **C.** message/send
- **D.** message/stream

**Answer: D**

**Why it wins:** message/stream sends the message and keeps one Server-Sent Events response open, delivering task status updates and artifact updates as the partner produces them.

**Why the distractors fail:**

- **A:** tools/call is an MCP method for invoking a tool, not an A2A method.
- **B:** tasks/get reads the state of an existing task by its ID; it does not send a message.
- **C:** message/send returns a single response; it does not stream events.

*Review: A2A streaming with message/stream (D2.16; course L5.3)*

### Q17 · Ordered steps · D2.16

A task you sent to a partner's A2A agent needs one extra detail from you before it can finish. Which sequence of task states and client actions is correct?

- **A.** 1. submitted → 2. working → 3. input-required: the client polls tasks/get until the task continues on its own → 4. completed
- **B.** 1. submitted → 2. working → 3. input-required: the client sends a message with the detail on the same task and context ID → 4. working, then completed with artifacts
- **C.** 1. working → 2. submitted → 3. completed → 4. input-required: the client sends the detail after the result
- **D.** 1. submitted → 2. input-required: the client cancels the task → 3. the client starts a new task with the detail → 4. completed

**Answer: B**

**Why it wins:** In A2A, a task moves from submitted to working, pauses in input-required until the client replies on the same task, and then resumes to completed with its artifacts.

**Why the distractors fail:**

- **A:** An input-required task waits for the client's reply; polling never moves it forward.
- **C:** The states are out of order: a task is submitted before it works, and input comes before completion, not after.
- **D:** Cancelling and starting over throws away the partner's progress and duplicates its work.

*Review: A2A task lifecycle and multi-turn tasks (D2.16; course L5.3)*

### Q18 · Choose TWO · D2.13

Firmware rollouts to a robot fleet need a site engineer's approval in Teams. An audit found two problems: an engineer approved a rollout they had requested themselves, and a rollout approved on Friday ran on Monday after the fleet inventory had changed. Which TWO changes fix these?

- **A.** Re-validate the target devices and versions when the rollout executes, and send it back for approval if anything changed after it was approved.
- **B.** Let the agent run each rollout the moment it is approved, skipping the execution queue, so the inventory cannot change in between.
- **C.** Enforce separation of duties in the workflow: the approver's identity must differ from the requester's, checked on the signed-in identities.
- **D.** Expire every approval after one hour, so stale approvals can never run, and ask the requester to resubmit through the same Teams card whenever the window passes.
- **E.** Add a line to the Teams card asking engineers not to approve their own requests, and log every approval for monthly review.

**Answer: A + C**

**Why it wins:** A human-in-the-loop gate needs a second, independent person, enforced by identity, and the action must still match what was approved at the moment it runs.

**Why the distractors fail:**

- **B:** Skipping the queue removes scheduling and still does not stop someone approving their own request.
- **D:** A one-hour window still lets inventory change in between, and it does nothing about self-approval.
- **E:** A request on the card is not a control, and a monthly review finds the self-approval long after it ran.

*Review: Human-in-the-loop approvals, overrides, and edge cases (D2.13; course L5.6)*

### Q19 · Choose TWO · D2.15

A coordinator fans out to twelve specialists concurrently. When a user cancels or the coordinator times out, the specialists keep running and billing, and one slow specialist delays every answer. Which TWO controls fix this?

- **A.** Run the specialists in a task group tied to the coordinator, so cancelling or timing out the coordinator cancels every child.
- **B.** Let each specialist decide for itself when to stop, based on how useful it thinks its work still is.
- **C.** Run the twelve specialists one after another, so only one can be running when a cancellation arrives.
- **D.** Raise every specialist's timeout to five minutes, so the slow specialist always finishes before the coordinator gives up and every answer includes all twelve results.
- **E.** Give each specialist a deadline, and let the fan-in continue with the results that arrived, marking missing specialists as unavailable in the answer.

**Answer: A + E**

**Why it wins:** Structured concurrency ties children to the parent's lifetime, so nothing runs or bills after a cancellation, and deadlines with partial fan-in keep one slow branch from setting the latency for everyone.

**Why the distractors fail:**

- **B:** A specialist cannot see that the user cancelled; only cancellation from the parent stops it reliably.
- **C:** Sequential runs make every answer as slow as the sum of all twelve.
- **D:** A longer timeout makes every answer wait for the slowest specialist.

*Review: Controlling concurrent execution, cancellation, and fan-in (D2.15; course L5.2)*

### Q20 · Scenario · D2.7

Technicians ask compound questions such as: compare the torque spec for the R7 arm in the 2024 and 2025 manuals, and list the tools needed. A single hybrid query keeps missing parts of the answer. What should the knowledge layer use?

- **A.** Agentic retrieval in Azure AI Search, which plans focused subqueries from the question and chat history, runs them in parallel, and returns merged grounding data with references.
- **B.** Keyword-only search with the exact phrase of the question, since manuals use precise terms.
- **C.** The same hybrid query with top raised to 200 results and a larger semantic reranker window, so every part of the compound question is likely to be covered somewhere in the result set.
- **D.** A prompt asking technicians to split every question into separate simple questions before asking.

**Answer: A**

**Why it wins:** Agentic retrieval breaks a complex question into subqueries, runs and reranks each, and combines the best results, so every part of a compound question gets its own targeted search.

**Why the distractors fail:**

- **B:** An exact-phrase keyword search misses paraphrases and still cannot cover three sub-questions at once.
- **C:** Two hundred results flood the context with noise, and one query still ranks for one blended intent.
- **D:** Pushing the decomposition onto users is a poor experience and does not fix the retrieval layer.

*Review: Knowledge integration with agentic retrieval (D2.7; course L3.3, L3.4)*

### Q21 · Code completion · D2.6

You must measure how much recall the HNSW vector index loses. For a labeled test set, you need the exact nearest neighbors as ground truth from the same index. Complete the Azure AI Search query.

```
vq = VectorizedQuery(
    vector=embed(question),
    k_nearest_neighbors=10,
    fields="contentVector",
    <BLANK_1>=True)

exact = search_client.search(search_text=None,
                             vector_queries=[vq], top=10)
```

- **A.** weight
- **B.** semantic_ranker
- **C.** oversampling
- **D.** exhaustive

**Answer: D**

**Why it wins:** exhaustive=True runs an exhaustive k-nearest-neighbor search at query time even on an HNSW field, giving exact neighbors to compare against the approximate results.

**Why the distractors fail:**

- **A:** weight sets how much one vector query counts in a hybrid fusion; it does not change the algorithm.
- **B:** semantic_ranker is not a vector query argument, and reranking does not produce exact neighbors.
- **C:** oversampling widens the candidate set when rescoring compressed vectors; the search is still approximate.

*Review: Measuring retrieval precision in multi-agent RAG (D2.6; course L3.3)*

### Q22 · Scenario · D2.4

A troubleshooting session runs 300 turns over two days. Users refer back to details given hours earlier, such as a serial number. Carrying every turn exceeds the budget, and a rolling summary loses exact values. How should you manage context?

- **A.** Carry all 300 turns and move to a model whose window fits them, enabling prompt caching on the repeated history to keep the cost down.
- **B.** Keep recent turns verbatim, index earlier turns in a session-scoped store with keyword and vector search, and retrieve the relevant turns when a request refers back.
- **C.** Keep only a rolling summary of everything older than the last ten turns, regenerated after every turn, and ask the model to preserve every number when it summarizes.
- **D.** Ask users to repeat any detail from earlier in the session whenever the agent needs it again.

**Answer: B**

**Why it wins:** Retrieval keeps the context small while exact earlier details stay reachable: keyword matching finds serial numbers and IDs, vector search finds paraphrased references.

**Why the distractors fail:**

- **A:** A window big enough for 300 turns makes every call slow and costly, and long contexts still lose details in the middle.
- **C:** Rolling summaries are where the exact values are lost, whatever the instruction says.
- **D:** Making users repeat themselves is a poor experience and still loses anything they forget.

*Review: Context retrieval and injection in long sessions (D2.4; course L2.5)*

### Q23 · Scenario · D2.2

The same support agent runs in a voice channel, a web chat, and Microsoft Teams. Voice replies read tables aloud cell by cell, and Teams users get plain text where cards would help. How should the agent adapt?

- **A.** Let the model guess the channel from the user's wording and adjust its format to match.
- **B.** Use one format everywhere, Markdown with tables, since most channels can show it.
- **C.** Have each host pass the channel and its capabilities as runtime context, and select a channel-specific response profile (length, format, tables or cards) in the instructions.
- **D.** Build a separate agent with duplicated tools and memory for each channel, each with its own prompts, evaluation set, and release process.

**Answer: C**

**Why it wins:** Context-aware behavior comes from facts the host knows for certain, injected at run time, so one agent can shape its output for each channel.

**Why the distractors fail:**

- **A:** Wording does not reveal the channel, so the model will guess wrong.
- **B:** One format is exactly what fails today: tables read aloud and no cards in Teams.
- **D:** Duplicated agents triple the maintenance and drift apart, when only the output profile differs.

*Review: Context-aware behavior from runtime context (D2.2; course L2.1, L2.2)*

### Q24 · Scenario · D2.1

A letter-writing agent sometimes puts the customer name 'Dana Whitfield' and an order number from its few-shot examples into real customer letters. What is the best fix?

- **A.** Remove the instructions section and keep only the examples, so the model has a single, clear, consistent pattern to follow for every customer letter it writes.
- **B.** Add 'do not copy the examples' at the end of each user message, after the customer's request.
- **C.** Raise the temperature so the model copies the examples less literally.
- **D.** Mark the examples as illustrations in their own delimited section, use obvious placeholder values, vary them, and add an evaluation check that fails when example values appear.

**Answer: D**

**Why it wins:** Examples should teach the pattern, not supply data: clearly delimited, placeholder-valued, varied examples stop leakage, and an evaluation check proves it.

**Why the distractors fail:**

- **A:** Without instructions the model leans on the examples even more, making copying worse.
- **B:** A late instruction is weak, and nothing checks that copying actually stopped.
- **C:** More randomness changes wording at random and can still copy names, while hurting consistency.

*Review: Prompt engineering with few-shot examples (D2.1; course L2.2, L2.3)*

### Q25 · Ordered steps · D2.3

You will use supervised fine-tuning in Microsoft Foundry to teach a model your incident-report format. In which order should the work happen?

- **A.** 1. Save the training and validation JSONL files → 2. Deploy the fine-tuned model → 3. Create the fine-tuning job → 4. Monitor training and validation loss
- **B.** 1. Create the fine-tuning job on the base model → 2. Save the training and validation JSONL files → 3. Deploy the fine-tuned model → 4. Monitor training and validation loss
- **C.** 1. Save the training and validation sets as separate JSONL files, one conversation per line → 2. Create the fine-tuning job on a supported base model with both files → 3. Monitor training and validation loss, and compare the checkpoints → 4. Deploy the chosen model or checkpoint, and test it before it takes traffic
- **D.** 1. Deploy the base model → 2. Save one JSONL file that mixes training and validation examples → 3. Create the fine-tuning job → 4. Watch only the training loss

**Answer: C**

**Why it wins:** Supervised fine-tuning starts with separate training and validation JSONL files. The job trains a supported base model, the training and validation metrics show whether it is learning or overfitting, and only then do you deploy the model or checkpoint you chose.

**Why the distractors fail:**

- **A:** There is no fine-tuned model to deploy until the job has run and you have checked its metrics.
- **B:** A job cannot start before its training and validation files exist, and the metrics should decide which model you deploy, not come after the deployment.
- **D:** Mixing the sets removes the separate validation signal, and training loss alone hides overfitting, which shows up as validation loss rising.

*Review: Fine-tuning workflow in Microsoft Foundry: data, job, metrics, deployment (D2.3; course L2.4)*

### Q26 · Scenario · D2.8

The inventory team adds and retires tools on its MCP server every week. Your agent loads the server's tool list once at startup, so new tools stay invisible until a redeploy and retired tools fail when called. The server declares the listChanged capability. What should you change?

- **A.** Copy the server's tool schemas into the agent's code at build time, and schedule a weekly redeploy right after the inventory team publishes its tool changes.
- **B.** Describe the current tools in the system prompt, and let the model send tools/call with any tool name it believes exists, treating unknown-tool errors as normal.
- **C.** Handle the server's tool-list-changed notification by calling tools/list again, and refresh the agent's tool set before its next turn.
- **D.** Restart the agent process every hour so it reloads the tool list, and retry any failed tool call three times before reporting the failure to the user.

**Answer: C**

**Why it wins:** MCP supports dynamic tool use: a server that declares listChanged sends a notification when its tools change, and the client calls tools/list again, so the agent always works from the current tool set.

**Why the distractors fail:**

- **A:** Build-time copies go stale the moment the server changes, and weekly redeploys still leave a gap after every change.
- **B:** Guessed tool names produce failed calls and invented arguments; the model should only see the tools the server lists.
- **D:** Hourly restarts drop sessions and still miss changes between restarts, and retrying a retired tool only fails three times.

*Review: Dynamic tool use: MCP tool-list change notifications (D2.8; course L4.1, L4.2)*

## D3: Evaluate, optimize, and monitor multi-agent solutions

### Q27 · Scenario · D3.4

Match each symptom to its context failure. (1) After 30 turns, the agent forgets a rule set in turn 1. (2) After three summarize-and-hand-off hops, 4.18 bar became about 4 bar. (3) A question about the 2023 policy wording retrieves the 2025 wording. (4) Two agents mean different accounts by 'the account'.

- **A.** (1) summary drift  (2) sliding-window amnesia  (3) entity continuity breakdown  (4) vector-only recall
- **B.** (1) entity continuity breakdown  (2) vector-only recall  (3) summary drift  (4) sliding-window amnesia
- **C.** (1) sliding-window amnesia  (2) entity continuity breakdown  (3) vector-only recall  (4) summary drift
- **D.** (1) sliding-window amnesia  (2) summary drift  (3) vector-only recall  (4) entity continuity breakdown

**Answer: D**

**Why it wins:** Old turns falling out of the window cause amnesia, repeated prose summaries blur exact values, embeddings that look alike miss precise versions and dates, and unresolved references make agents disagree about which entity is meant.

**Why the distractors fail:**

- **A:** A forgotten first-turn rule is a window problem, not a summary problem, and an ambiguous reference is not a retrieval problem.
- **B:** Every pair is shifted: none of the four matches its symptom.
- **C:** Summary drift changes values across hops; it does not explain two agents meaning different accounts.

*Review: The four context-window failure modes (D3.4; course L6.3)*

### Q28 · Scenario · D3.4

A three-hop handoff chain re-summarizes the case in prose at each hop. By hop three, exact readings and IDs have changed. What fixes this failure?

- **A.** Shorten every summary to fifty words so there is less to change.
- **B.** Pass anchored structured state: exact values and IDs as typed fields copied unchanged at each hop, plus an immutable pointer to the source record; prose is only an extra.
- **C.** Use the largest available model for every summarization hop and lower its temperature to zero, so each re-summary is as precise and repeatable as the platform allows.
- **D.** Add an instruction at every hop to summarize carefully, keep all numbers and IDs exactly as written, and end each summary with a checklist of every value that was carried forward.

**Answer: B**

**Why it wins:** Summary drift comes from rewriting facts in prose at each hop; typed fields that are copied, never rewritten, plus a source pointer keep exact values intact however many hops follow.

**Why the distractors fail:**

- **A:** Shorter prose loses even more exact detail at each hop.
- **C:** Any prose rewrite can still change a value, whatever the model size or temperature.
- **D:** A careful instruction still rewrites the facts at every hop, so drift remains likely.

*Review: Diagnosing and fixing summary drift (D3.4; course L6.3)*

### Q29 · Choose TWO · D3.4

You want automated checks that catch summary drift and vector-only recall in a multi-agent system before users notice. Which TWO checks should you add?

- **A.** The groundedness evaluator on every final answer, since an answer that is grounded in its retrieved context proves retrieval returned the right record.
- **B.** Model latency alerts per agent, since a context failure shows up as slower responses.
- **C.** A retrieval evaluation with exact-identifier queries (IDs, versions, dates) that measures whether the exact record appears in the top results.
- **D.** An exact-value retention check that compares typed facts (IDs, numbers, dates) after each handoff with the source record and alerts on any mismatch.
- **E.** A dashboard of average response length per agent, since drift makes answers longer.

**Answer: C + D**

**Why it wins:** Drift is visible only by comparing carried values with the source, and vector-only recall only by queries that need an exact match, so each failure gets a check built for it.

**Why the distractors fail:**

- **A:** An answer can be fully grounded in the wrong retrieved record, so groundedness alone cannot see recall failures.
- **B:** Context failures usually have normal latency; speed says nothing about which facts were kept.
- **E:** Response length has no reliable link to drift or recall.

*Review: Detecting context window failures (D3.4; course L6.3, L6.1)*

### Q30 · Code completion · D3.10

Foundry tracing views and your token-cost workbook read the OpenTelemetry generative AI semantic conventions. Complete the span attribute for the prompt token count.

```
with tracer.start_as_current_span("chat ticket-triage") as span:
    resp = client.chat.completions.create(model=deployment,
                                          messages=msgs)
    span.set_attribute("gen_ai.operation.name", "chat")
    span.set_attribute("gen_ai.request.model", deployment)
    span.set_attribute("<BLANK_1>", resp.usage.prompt_tokens)
    span.set_attribute("gen_ai.usage.output_tokens",
                       resp.usage.completion_tokens)
```

- **A.** gen_ai.usage.input_tokens
- **B.** llm.token_count.prompt
- **C.** http.request.body.size
- **D.** gen_ai.usage.prompt_tokens

**Answer: A**

**Why it wins:** The current OpenTelemetry generative AI conventions name prompt tokens gen_ai.usage.input_tokens, paired with gen_ai.usage.output_tokens, which is what tracing views and token queries expect.

**Why the distractors fail:**

- **B:** llm.token_count.prompt belongs to a different convention, so views built on the OpenTelemetry names would not find it.
- **C:** Request body size counts bytes on the wire, not model tokens.
- **D:** gen_ai.usage.prompt_tokens is the older name, deprecated and replaced by gen_ai.usage.input_tokens.

*Review: Tracing tokens with OpenTelemetry generative AI conventions (D3.10; course L6.5)*

### Q31 · Choose TWO · D3.10

Every afternoon, traces stop appearing in Application Insights, and engineers cannot investigate evening incidents. The Log Analytics workspace reaches its daily cap around 15:00. Which TWO changes fix this without losing the traces you need?

- **A.** Stop recording full prompt and completion content on spans in production, and keep only the attributes you query.
- **B.** Remove the daily cap entirely and record everything at full detail, so no trace is ever dropped.
- **C.** Sample high-volume successful traces, and set the daily cap above normal volume with an alert near it, so the cap is a safety net, not a daily cutoff.
- **D.** Log only failed requests at full detail and drop successful traces, since successful traces are never needed when engineers investigate an incident.
- **E.** Disable tracing for the three busiest agents, which produce most of the volume.

**Answer: A + C**

**Why it wins:** Once the daily cap is reached, ingestion stops for the rest of the day. Cutting bulky content and sampling routine traces keeps volume under the cap, and an alert near it warns before data is lost.

**Why the distractors fail:**

- **B:** No cap at all leaves ingestion cost unbounded; a runaway agent could produce a huge bill.
- **D:** Successful traces give the baseline for latency, cost, and before-and-after comparisons.
- **E:** The busiest agents are usually the ones you most need to investigate.

*Review: Tracing volume, sampling, and execution tracking (D3.10; course L6.5, L6.7)*

### Q32 · Scenario · D3.6

A tool's final success rate is 99.9%, yet p95 latency has doubled and token cost is up 20%. Investigation shows most calls now succeed only on the second or third attempt. What should reliability monitoring add?

- **A.** Raise the retry limit from three to five, so even more calls end in success.
- **B.** Add CPU and memory alerts to the tool's host, since resource pressure causes most retries.
- **C.** Record the attempt number and outcome on every tool span, and alert on first-attempt failure rate and retries per call, not only on final success.
- **D.** Keep alerting on the final tool success rate, but tighten the threshold from 99.5% to 99.95% and evaluate it every minute, so the alert fires as soon as success dips even slightly.

**Answer: C**

**Why it wins:** Retries turn a failing dependency into slow, expensive success, so reliability monitoring must watch first-attempt health and retry volume to see the degradation before it becomes an outage.

**Why the distractors fail:**

- **A:** More retries add latency and cost and hide the degradation even better.
- **B:** Host metrics may look normal while a dependency behind the tool degrades.
- **D:** Final success hides the retries completely; any threshold on it stays green while users wait.

*Review: Monitoring reliability: tool health beyond final success (D3.6; course L6.6, L4.4)*

### Q33 · Scenario · D3.3

A deep-research agent on a reasoning model takes 6 to 12 minutes per request, and requests fail when the gateway times out at 230 seconds. Quality must not drop. What should you change?

- **A.** Lower the reasoning effort until each request finishes in under 230 seconds.
- **B.** Raise every timeout on the path (client, gateway, and load balancer) to 15 minutes, so the synchronous request can finish.
- **C.** Run the request in background mode with the Responses API, return the response ID at once, and poll or stream its status until it completes.
- **D.** Split the research into many small synchronous calls of under 230 seconds each, chained by the client, with each call re-sending all earlier results.

**Answer: C**

**Why it wins:** Background mode runs a long reasoning task asynchronously: the caller gets an ID right away and checks back, so no connection has to stay open for minutes.

**Why the distractors fail:**

- **A:** Cutting reasoning effort to fit a timeout lowers quality, which the requirement forbids.
- **B:** Long synchronous requests tie up connections and still fail on any hop with a shorter limit.
- **D:** Chained calls re-send growing context every time and turn one task into a fragile client-side workflow.

*Review: Optimizing task duration for long-running agent work (D3.3; course L6.4)*

### Q34 · Scenario · D3.8

A planner on a reasoning model writes short visible answers, yet completion tokens are ten times the visible text and costs keep rising. Most steps are routine lookups. What should you do?

- **A.** Raise the temperature so the model reaches an answer faster.
- **B.** Reasoning tokens are billed as output: use low reasoning effort for routine steps, cap max_completion_tokens, and route plain lookups to a non-reasoning model.
- **C.** Add an instruction to the planner's system prompt to think briefly, answer in at most three sentences, and skip any internal deliberation for questions that look like simple lookups.
- **D.** Lower max_tokens on every planner call to the length of a typical visible answer, so the model stops generating as soon as the visible text is complete and no extra output is billed.

**Answer: B**

**Why it wins:** Reasoning models spend reasoning tokens that never appear in the reply but count as output; effort controls how much they think, max_completion_tokens caps the total, and simple steps do not need a reasoning model.

**Why the distractors fail:**

- **A:** Reasoning models generally reject a temperature setting, and randomness does not reduce reasoning.
- **C:** A prompt request is not a budget; effort and token limits are.
- **D:** Reasoning models generally reject max_tokens; their limit is max_completion_tokens, which counts the reasoning too.

*Review: Optimizing token usage with reasoning models (D3.8; course L6.4)*

### Q35 · Scenario · D3.2

A support agent answers fluently and cites the right documents, yet it often misreads what the user actually wants and sometimes ignores rules in its system instructions. Which evaluators target these two problems?

- **A.** Fluency and coherence evaluators, which score how well each answer reads.
- **B.** Intent resolution and task adherence evaluators, run on the agent's conversations with its system instructions included.
- **C.** BLEU scores against a set of reference answers written by the support team.
- **D.** Groundedness and relevance evaluators, run on every answer together with the documents it cited, with a stricter passing threshold than the one the team uses today.

**Answer: B**

**Why it wins:** Intent resolution checks whether the agent understood what the user wanted, and task adherence checks whether its actions followed its assigned instructions and rules, which are exactly the two failures described.

**Why the distractors fail:**

- **A:** The answers are already fluent; reading quality is not the problem.
- **C:** Word overlap with reference answers cannot tell whether the intent or the rules were followed.
- **D:** The answers already cite the right documents; groundedness and relevance do not measure intent or rule-following.

*Review: Evaluating agents: intent resolution and task adherence (D3.2; course L6.1)*

### Q36 · Choose TWO · D3.5

Only 2% of users ever click thumbs-down on a support assistant, so the improvement loop sees very little signal. Which TWO practices should the continuous-improvement loop add?

- **A.** Capture implicit signals linked to trace IDs, such as a user rephrasing the same question, abandoning the chat, or asking for a human.
- **B.** Show a feedback survey after every single answer until users respond, so explicit feedback reaches 50%.
- **C.** Let the LLM judge rewrite the system prompt each week and deploy it automatically whenever the judge's own score improves.
- **D.** Cluster the negative signals by meaning to find the largest failure themes, and prioritize fixes by how many users each theme affects.
- **E.** Fine-tune the model every night on all of that day's conversations that did not get a thumbs-down, treating silence as approval.

**Answer: A + D**

**Why it wins:** Behavior says more than buttons: rephrasing, abandonment, and escalation reveal failures users never rate, and grouping them by meaning shows which fixes help the most people.

**Why the distractors fail:**

- **B:** Constant surveys annoy users and produce low-quality, careless ratings.
- **C:** A judge grading its own rewrite has no independent check before production.
- **E:** Silence is not approval, and unreviewed training data teaches the model its own mistakes.

*Review: Continuous improvement with implicit and explicit feedback (D3.5; course L6.2)*

### Q37 · Scenario · D3.7

The status page shows the service API as healthy while users in Asia cannot finish a request. The health endpoint returns 200 without checking any dependency. What should availability monitoring add?

- **A.** Count HTTP 200 responses from the existing health endpoint per hour per region, and alert when the hourly count falls below the count for the same hour last week.
- **B.** A deep health endpoint that checks the model deployment, Cosmos DB, and search, probed by availability tests from several regions, with alerts on failed locations and a synthetic user journey.
- **C.** Lower the health check interval on the existing endpoint from five minutes to thirty seconds, and alert when three checks in a row fail, so outages are caught much faster.
- **D.** Add CPU, memory, and replica-count alerts on the API's container instances in every region, so any instance that becomes overloaded is flagged before users begin to notice slow or failed requests.

**Answer: B**

**Why it wins:** Availability must be measured the way users experience it: a check that exercises the dependencies, from the regions where users are, along a real journey.

**Why the distractors fail:**

- **A:** Counting 200s from an endpoint that always returns 200 measures nothing.
- **C:** Checking a shallow endpoint more often still checks nothing that matters.
- **D:** CPU usage can look normal while a dependency fails for one region.

*Review: Monitoring availability, performance, and SLA adherence (D3.7; course L6.6)*

### Q38 · Ordered steps · D3.4

An agent gave a wrong answer that looks like a context failure. Which diagnostic sequence is correct?

- **A.** 1. Pull the trace for the failing turn and read the exact prompt → 2. Compare what was in the window with what was dropped or retrieved → 3. Classify the mode → 4. Apply the fix and add a regression test
- **B.** 1. Switch to a larger model → 2. Pull the trace → 3. Classify → 4. Close the ticket
- **C.** 1. Classify the failure mode from the user's complaint → 2. Apply the matching fix to the prompt → 3. Pull the trace for the failing turn → 4. Compare the context window with the expected one
- **D.** 1. Rewrite the system prompt → 2. Raise the context limit → 3. Classify → 4. Pull the trace if it recurs

**Answer: A**

**Why it wins:** Diagnosis starts from evidence: the exact prompt shows what the model actually saw, the comparison shows what went missing or changed, the mode follows from that, and the regression test keeps it fixed.

**Why the distractors fail:**

- **B:** Changing the model before reading the trace guesses at a cause and may hide it.
- **C:** Classifying from a complaint and fixing before looking at the trace skips the evidence entirely.
- **D:** Prompt and limit changes made blind can mask the real failure mode.

*Review: Diagnosing context window issues from traces (D3.4; course L6.3, L6.5)*

## D4: Secure, govern, and deploy multi-agent solutions

### Q39 · Scenario · D4.1

A CI service principal must create and run agents and evaluations in one Foundry project. It must not change networking, manage deployments' capacity, or assign roles. Which role assignment fits?

- **A.** Foundry Project Manager on the Foundry resource, so the principal can also manage the project and assign roles to other principals when needed.
- **B.** Foundry User (formerly Azure AI User), scoped to that Foundry project.
- **C.** Contributor on the resource group that holds the Foundry resource.
- **D.** Owner on the Foundry resource.

**Answer: B**

**Why it wins:** Foundry User is the least-privilege role for building and testing agents in a project, and scoping it to the one project keeps the principal out of everything else.

**Why the distractors fail:**

- **A:** Project Manager can also manage the project and assign the Foundry User role to others.
- **C:** Contributor is a broad management role: it can change networking and other resource settings across the group.
- **D:** Owner adds full management and the right to assign roles.

*Review: RBAC for Foundry projects (D4.1; course L7.1)*

### Q40 · Code completion · D4.2

A partner's agent calls your parts API through Azure API Management with a key from its product subscription. The API keeps the default settings. Complete the request header.

```
resp = httpx.post(
    "https://tools-gateway.azure-api.net/parts/v1/availability",
    headers={"<BLANK_1>": partner_subscription_key},
    json={"part_number": "RX-2210", "site": "north"},
    timeout=10)
```

- **A.** api-key
- **B.** Ocp-Apim-Subscription-Key
- **C.** Authorization
- **D.** x-functions-key

**Answer: B**

**Why it wins:** API Management reads the subscription key from the Ocp-Apim-Subscription-Key header, or from the subscription-key query parameter when the header is missing. Both are default names that each API can change.

**Why the distractors fail:**

- **A:** api-key is the header for Azure OpenAI key authentication, not for API Management subscriptions.
- **C:** Authorization carries an OAuth 2.0 bearer token; a raw subscription key placed there is not checked as a subscription.
- **D:** x-functions-key sends an Azure Functions access key straight to a function app, not a gateway subscription key.

*Review: API keys at the gateway: API Management subscription keys (D4.2; course L7.2, L4.3)*

### Q41 · Case study · D4.1

*Case study: Aerovale Airlines*

Private endpoints with public network access disabled already keep CrewDesk's Foundry, Cosmos DB, and search services off the internet. What else does requirement 1 need?

- **A.** The Foundry managed virtual network in allow-only-approved-outbound mode, with outbound rules for each approved destination.
- **B.** Nothing more: private endpoints already block outbound traffic from agent tools as well as inbound traffic.
- **C.** The managed virtual network in allow-internet-outbound mode, with a network security group that blocks a list of known malicious addresses and domains.
- **D.** A web application firewall in front of the agents' public endpoint, with rules that inspect every inbound request.

**Answer: A**

**Why it wins:** Requirement 1 has an inbound half and an outbound half. Private endpoints cover inbound, and the allow-only-approved-outbound mode blocks every outbound destination that has no explicit rule.

**Why the distractors fail:**

- **B:** Private endpoints control how clients reach a service; they do not restrict where the agents' tools can call out.
- **C:** Internet outbound mode lets tools reach any destination; a block list cannot express 'approved destinations only'.
- **D:** A web application firewall filters inbound requests and does nothing about outbound calls.

*Review: Network boundaries for agents: managed network outbound rules (D4.1; course L7.1)*

### Q42 · Case study · D4.1

*Case study: Aerovale Airlines*

A scheduler is moved from base A to base B at 10:00. At 10:20 the agent, still holding that scheduler's delegated token, returns base A crew records. Which control meets requirement 2?

- **A.** Wait for the token to expire, since a delegated token is valid by design until its expiry time.
- **B.** Tell the agent in its instructions to re-check the scheduler's base before answering, and to refuse when the base in the request looks different.
- **C.** Shorten access tokens to the minimum lifetime the platform allows, and force the agent to request a fresh delegated token from Microsoft Entra ID for every single call it makes.
- **D.** Authorize every data request against the scheduler's current base assignment, looked up at request time, rather than trusting base claims cached in the token.

**Answer: D**

**Why it wins:** Zero Trust means verifying explicitly on every request: checking current assignments at the data API removes access the moment it changes, whatever an older token says.

**Why the distractors fail:**

- **A:** Waiting for expiry is exactly how the scheduler saw base A records at 10:20.
- **B:** The model cannot enforce access; authorization belongs in the data service.
- **C:** A shorter lifetime narrows the window but still leaves one, and a fresh token can still carry the old claims.

*Review: Access control policies and per-request authorization (D4.1; course L7.1, L7.2)*

### Q43 · Case study · D4.4

*Case study: Aerovale Airlines*

CrewDesk's first adversarial scan for requirement 3 targeted the model deployment and passed, yet a later test made the agent call a tool it must never use. How should the scan be set up?

- **A.** Point the AI Red Teaming Agent at a callback that sends each attack through the deployed agent in test, with its prompts, tools, and guardrails, including agentic risk categories.
- **B.** Replace the automated scan with a yearly manual penetration test of the agent.
- **C.** Rely on the deployment's content filters, which block harmful output at run time.
- **D.** Keep scanning the model deployment, but enable every attack strategy, raise the number of attack objectives per risk category, and run the scan twice as often.

**Answer: A**

**Why it wins:** The risk lives in the whole agent: prompts, tools, and guardrails. Scanning through the agent itself, with agentic risk categories such as prohibited actions, measures what an attacker can actually make it do.

**Why the distractors fail:**

- **B:** A yearly test cannot gate releases that ship far more often.
- **C:** Content filters judge text; they do not stop the agent from calling a forbidden tool.
- **D:** The model alone has no tools, so no number of attacks on it can reveal a forbidden tool call.

*Review: Shift-left red teaming of the deployed agent (D4.4; course L7.4)*

### Q44 · Case study · D4.8

*Case study: Aerovale Airlines*

A defect shows schedulers a wrong duty-time limit, and the fix must reach production today. Under requirement 3, how should the fix be released?

- **A.** Apply the fix directly in production through the portal, since the defect is urgent, then back-port the same change into dev, test, and acceptance during the next regular release.
- **B.** Wait for the next scheduled release window, so the fix follows the normal timeline with full bake times at every stage, and ask schedulers to double-check duty limits until then.
- **C.** Use the emergency protocol agreed in advance: the same pipeline and stages, with faster approval by named approvers, accelerated tests, shorter bake times, and the adversarial scan still run.
- **D.** Send the fix through all four stages, but skip the adversarial safety scan this one time, because the change only touches how a duty-time limit is shown to schedulers.

**Answer: C**

**Why it wins:** Safe deployment practice plans for hotfixes: an emergency protocol speeds up approval, testing, and bake time, but the change still flows through the same pipeline and its gates, and who may approve the acceleration is defined in advance.

**Why the distractors fail:**

- **A:** A manual change in production skips every gate, and the earlier stages drift from production until someone back-ports it.
- **B:** Leaving a known safety defect live for days ignores the risk; an emergency path exists to ship urgent fixes safely.
- **D:** Requirement 3 says every release passes the scan; an emergency can speed the gates up, but they still run.

*Review: Emergency hotfix path through DTAP (D4.8; course L7.8)*

### Q45 · Case study · D4.9

*Case study: Aerovale Airlines*

Which rollout strategy meets requirement 4?

- **A.** An in-place update of the single running revision.
- **B.** A canary to a small share of conversations, assigned by conversation ID so every turn stays on one version, with gates and automatic return to the stable label.
- **C.** A complete deployment of the new release during the night maintenance window, with a database and configuration backup taken first so the previous state can be restored if needed.
- **D.** A canary that sends a random 10% of requests to the new revision, chosen independently for each request, with error-rate gates and an automatic shift back to the stable revision.

**Answer: B**

**Why it wins:** Assigning by conversation keeps each multi-turn conversation on one version, and a gated canary limits the impact while letting traffic return to the stable label in minutes.

**Why the distractors fail:**

- **A:** An in-place update leaves no stable revision to send traffic back to.
- **C:** Restoring from backup takes hours, not minutes, and every user is affected until then.
- **D:** Per-request splitting bounces a conversation between versions with different prompts and state.

*Review: Multi-environment rollout and rollback (D4.9; course L7.8)*

### Q46 · Choose TWO · D4.3

An agent must sign webhook payloads for partners. Security requires that the private signing key never leaves Azure Key Vault and never appears in the agent's memory. Which TWO steps meet this?

- **A.** Create a certificate in Key Vault, and grant Key Vault Certificate User so the agent can download the PFX and sign each payload locally.
- **B.** Grant Key Vault Contributor so the agent can manage the key whenever it needs to.
- **C.** Create the signing key as a Key Vault key (RSA or EC), and have the agent call the vault's sign operation on the payload digest.
- **D.** Store the private key PEM as a Key Vault secret, and grant Key Vault Secrets User so the agent can load it and sign in process.
- **E.** Grant the agent's managed identity the Key Vault Crypto User role on that key only.

**Answer: C + E**

**Why it wins:** With a Key Vault key, signing happens inside the vault and only the signature comes back, and Crypto User on that single key is the least-privilege role for performing that operation.

**Why the distractors fail:**

- **A:** Downloading the PFX exports the private key out of the vault.
- **B:** Contributor manages the vault itself and grants no data access to keys; it is also far broader than needed.
- **D:** Reading a PEM secret puts the private key in the agent's memory.

*Review: Keys, cryptographic operations, and Key Vault RBAC (D4.3; course L7.3)*

### Q47 · Scenario · D4.5

A crew-rules agent answers from retrieved union agreements, and it must never state a duty-time limit that its sources do not support. Which guardrail fits this rule at the right intervention point?

- **A.** An input-stage prompt-attack shield that scans every scheduler question and every retrieved agreement for jailbreak and injection attempts before the model is called, and blocks the request whenever an attack is detected.
- **B.** A blocklist that contains every number from 1 to 24, applied to all completions.
- **C.** An output-stage groundedness check that compares each answer with the retrieved source documents and blocks or corrects ungrounded statements before the scheduler sees them.
- **D.** A system prompt rule telling the model to use only its sources and to say so when it is unsure.

**Answer: C**

**Why it wins:** Unsupported claims appear in the output, so the guard belongs at the output stage: groundedness detection compares the answer with its sources and can block or correct what they do not support.

**Why the distractors fail:**

- **A:** An input shield stops attacks in the question; the risk here is an unsupported statement in the answer.
- **B:** Blocking every number blocks the correct limits too and still lets unsupported wording through.
- **D:** An instruction lowers the risk but enforces nothing, and no check confirms the answer matches the sources.

*Review: Multi-intervention guardrails: output-stage groundedness (D4.5; course L7.5)*

### Q48 · Choose TWO · D4.10

You are adding tests for a new A2A integration with a partner's agent that another company owns and changes on its own schedule. Which TWO testing practices should the strategy include?

- **A.** Contract tests against the partner's Agent Card and message schemas that fail the build when a new partner version breaks the fields you use.
- **B.** A manual test of the happy path by a tester before each quarterly release.
- **C.** Fault-injection tests in which a partner stub times out, fails tasks, or returns malformed artifacts, checking that your workflow escalates or degrades as designed.
- **D.** Only end-to-end tests against the partner's production agent, run before each release, so the tests always reflect exactly what users will see.
- **E.** No tests for the partner path, since the partner is responsible for its own agent.

**Answer: A + C**

**Why it wins:** Contract tests catch partner changes that break you as soon as they appear, and fault injection proves your own failure handling, the part of the integration you own.

**Why the distractors fail:**

- **B:** A quarterly manual check misses changes the partner makes in between and never tests failures.
- **D:** Production-only tests depend on the partner's availability, can trigger real side effects, and miss failure paths.
- **E:** Your workflow's handling of partner failures is your responsibility, and untested paths fail in production.

*Review: Integration and contract testing for multi-agent systems (D4.10; course L7.7)*

### Q49 · Code completion · D4.11

Resources deployed by the pipeline must not be changed or deleted by hand, while the pipeline's own identity can still update them. Complete the deployment stack command.

```
az stack group create \
  --name crewdesk-infra \
  --resource-group rg-crewdesk-prod \
  --template-file infra/main.bicep \
  --action-on-unmanage detachAll \
  --deny-settings-mode <BLANK_1> \
  --deny-settings-excluded-principals $PIPELINE_PRINCIPAL_ID
```

- **A.** readOnly
- **B.** none
- **C.** denyDelete
- **D.** denyWriteAndDelete

**Answer: D**

**Why it wins:** denyWriteAndDelete puts a deny assignment on the stack's resources that blocks both updates and deletes, and the excluded principal lets the pipeline keep managing them.

**Why the distractors fail:**

- **A:** readOnly is not a deny settings mode; the values are none, denyDelete, and denyWriteAndDelete.
- **B:** none applies no deny assignment, so anyone with access can change or delete the resources.
- **C:** denyDelete blocks deletion but still allows manual changes, so drift remains possible.

*Review: CI/CD for infrastructure as code with deployment stacks (D4.11; course L7.8)*

### Q50 · Code completion · D4.8

The new revision is labeled green and has passed its tests on the green label's URL. Switch all production traffic from blue to green so you can switch back the same way. Complete the command.

```
az containerapp ingress traffic set \
  --name crewdesk-api \
  --resource-group rg-crewdesk-prod \
  <BLANK_1> blue=0 green=100
```

- **A.** --min-replicas
- **B.** --label-weight
- **C.** --revision-weight
- **D.** --traffic-weight

**Answer: B**

**Why it wins:** --label-weight sets traffic by revision label, so blue=0 green=100 moves all traffic to green, and blue=100 green=0 switches it back.

**Why the distractors fail:**

- **A:** --min-replicas sets scaling, not traffic routing.
- **C:** --revision-weight expects revision names, and blue and green here are labels.
- **D:** --traffic-weight is not a parameter of this command.

*Review: Blue/green release with revision labels (D4.8; course L7.8)*

## Answer key

Q01: D · Q02: C · Q03: A · Q04: B · Q05: B · Q06: B · Q07: D+E · Q08: C · Q09: B · Q10: C

Q11: D · Q12: A · Q13: A · Q14: D · Q15: A · Q16: D · Q17: B · Q18: A+C · Q19: A+E · Q20: A

Q21: D · Q22: B · Q23: C · Q24: D · Q25: C · Q26: C · Q27: D · Q28: B · Q29: C+D · Q30: A

Q31: A+C · Q32: C · Q33: C · Q34: B · Q35: B · Q36: A+D · Q37: B · Q38: A · Q39: B · Q40: B

Q41: A · Q42: D · Q43: A · Q44: C · Q45: B · Q46: C+E · Q47: C · Q48: A+C · Q49: D · Q50: B

