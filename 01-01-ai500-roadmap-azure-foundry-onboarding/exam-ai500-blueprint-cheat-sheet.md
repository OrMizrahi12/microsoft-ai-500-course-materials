# Exam AI-500 Blueprint & Certification Path Cheat Sheet

## Certification Pathway

| Stage | Credential / Exam | Role |
|---|---|---|
| **1. Prerequisite** | `Exam AI-103` -> **Microsoft Certified: Azure AI Apps and Agents Developer Associate** | Single-agent apps, Azure AI foundations |
| **2. Core Exam** | `Exam AI-500` — **Designing and Implementing Multi-Agent AI Solutions** | Production multi-agent architecture, build, eval, governance |
| **3. Credential Earned** | **Microsoft Certified: Multi-Agent AI Solutions Expert** | Expert-level multi-agent AI practitioner on Azure |

## Exam Mechanics

- **Passing Score:** `700` or greater (scaled score out of `1000`)
- **Annual Renewal:** Free online renewal assessment each year on Microsoft Learn
- **Official Learning Paths:** 4 official learning paths spanning 17 modules covering architecture, Foundry development, governance, and operations

## Skills at a Glance (Official 4-Domain Weights)

| Domain | Scope | Exam Weight |
|---|---|---:|
| **Domain 1** | Architect multi-agent solutions | **15–20%** |
| **Domain 2** | Develop multi-agent solutions in Azure | **30–35%** |
| **Domain 3** | Evaluate, optimize, and monitor multi-agent solutions | **20–25%** |
| **Domain 4** | Secure, govern, and deploy multi-agent solutions | **20–25%** |

> **Key Takeaway:** Domain 2 (`Develop multi-agent solutions in Azure`) carries the single largest share at **30–35%**—roughly one-third of the exam tests hands-on engineering across prompts, memory, RAG, MCP tools, and multi-agent orchestration. However, you cannot pass (`700`) on architecture theory alone: Domains 3 and 4 together account for **40–50%** of the score.

## Official Audience Profile & Core Stack

Microsoft expects Exam AI-500 candidates to work hands-on with:

- **Language:** Python
- **Cloud Control Plane:** Microsoft Foundry (projects, model catalog, agents, guardrails, traces, evaluations)
- **Frameworks & Protocols:** Microsoft Agent Framework, Model Context Protocol (MCP), Retrieval-Augmented Generation (RAG), and LangGraph
- **Observability & Governance:** OpenTelemetry distributed tracing, Application Insights, Microsoft Entra ID Managed Identities, RBAC least privilege, and Cost Management guardrails

## Domain 1 Spotlight Covered in Lesson 1.1

- **D1.8 — Match task demands to model family capacities:** Select the right combination of flagship multimodal LLMs, fast low-cost mini models, reasoning models, and dense embedding models instead of routing every agent turn to one oversized frontier model.
