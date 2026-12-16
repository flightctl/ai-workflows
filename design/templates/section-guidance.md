# Design Document — Section Guidance

Instructions for the AI on how to fill each section of the design document template.
This file is read during the `/draft` phase. It is not included in the final output.

## General Rules

These apply across all sections:

- **Audience.** Engineers and test reviewers who know the product but may not know this part of the code. Explain the decision first, then give enough detail to implement and test it.
- **Plain language.** Write for an international team — English may not be every reader's first language. Lead with the main point. Use common words, active voice, one main idea per sentence, and short paragraphs. Avoid idioms and filler. Expand unfamiliar acronyms on first use. Preserve exact technical terms, constraints, and testable conditions. Cut repetition, not detail readers need to make or verify decisions.
- **Favor conciseness.** Long design documents don't get read. Every sentence should earn its place.
- Write in third person, present tense.
- **Be specific.** No vague language: "efficient data structure" → name the structure. "Appropriate caching" → specify the cache strategy and invalidation approach. "Standard error handling" → define the error taxonomy.
- Every design decision must be traceable to source material. Use source markers at the end of statements: `[PRD: §4.1]`, `[PRD: FR-3]`, `[PRD: NFR-2]`, `[Locked: D{N}]`, `[UX: source]`, `[User]`, `[Assumption]`, `[Codebase: path/to/file]`.
- **Consolidate markers.** When most design decisions trace to the same PRD, tagging every statement with `[PRD: §X.Y]` adds noise without aiding traceability. Instead:
  - Tag each decision with its specific source(s) only when the source is non-obvious or differs from the primary PRD.
  - Rely on the metadata table's Jira and PRD links for the overall reference.
  - Reserve inline markers for clarification-derived changes (`[Locked: D{N}]`), direct user instructions (`[User]`), codebase-derived decisions (`[Codebase: ...]`), and assumptions (`[Assumption]`).
- **Incorporate, don't narrate.** When a clarification or PRD revision changed the scope or corrected an assumption, write the design decision in its final form. Do not describe what the original PRD said, what was removed, or why a previous position was abandoned. The clarification log preserves the editorial history; the design document states the current position as if it was always the intent.
- Do NOT invent requirements. If the PRD doesn't specify something, either mark it as an assumption or flag it as an open question.
- If information is unavailable, write "To be determined — {what's needed}".
- **No scope reduction.** Never use "simplified version", "v2", "placeholder", or "future enhancement" to silently reduce scope. If something won't fit, say so explicitly and propose a split.
- **Formatting restraint.** Use bold sparingly for genuine emphasis — terms the reader must not miss or that distinguish this design element from a similar one. When every noun phrase is bold, nothing stands out and the document becomes harder to scan.
- **Diagrams:** Use Mermaid diagrams when they add clarity. Any Mermaid diagram type is allowed — choose the one that best communicates the concept (e.g., `sequenceDiagram` for interactions, `flowchart` for control flow, `classDiagram` for data models, `erDiagram` for schema relationships, `stateDiagram-v2` for state machines). Every diagram **must** be accompanied by narrative explaining what it shows and what the reader should take away. A diagram without explanation is worse than no diagram — it forces the reader to reverse-engineer your intent.
  - Keep diagrams simple: labeled nodes, clear edge labels, no styling directives (`style`, `classDef`, color codes).
  - Do not use ASCII art or PlantUML.

## Per-Section Guidance

### Metadata Header

- **Author(s):** The human who owns or requested this feature — never the AI assistant. Derive from `git config user.name` if available; otherwise ask the user before continuing.
- **Jira:** Link to the Feature issue.
- **PRD:** Relative link to the PRD (`prd.md`) — co-located in the same docs repo directory.
- **UX Reference:** Source and pinned version from `01-context.md`'s UX Context section, when available. Omit when no UX reference was used. This lets reviewers identify the exact UX evidence the design was written against and lets downstream workflows detect when the reference has changed.
- **Date:** Date of last significant update.

### 1. Overview

1–2 paragraphs. What this design achieves and the technical approach. Link to the PRD. A reader should understand the scope of this document after reading only this section.

### 2. Goals and Non-Goals

- **Goals** are design-scoped — they constrain the implementation approach, not the product outcome. "Reuse the existing Quadlet management logic" is a design goal. "Users can deploy containers" is a product goal (belongs in the PRD).
- **Non-Goals** prevent scope creep at the implementation level. "Support for multi-container applications via this specification" is a design non-goal.
- 3–5 goals, 2–4 non-goals. Each one sentence.

### 3. Motivation / Background

Restate the problem in implementation terms for technical reviewers. Explain the current system's limitations and why this approach is proposed. Keep to 2–4 paragraphs. Do not duplicate the PRD — bridge from it.

### 4. Design

This is the core section. All subsections (4.1–4.8) are required. If a subsection has no impact, state so explicitly with brief justification — do not omit it.

#### 4.1 Architecture

- Lead with a high-level description of the approach.
- Identify affected components and their responsibilities.
- Describe data flow from user action to system response.
- Use a Mermaid diagram when the flow involves 3+ components or has non-obvious ordering. Explain the diagram.
- Keep component descriptions focused on what changes, not a full system overview.

#### 4.2 Data Model / Schema Changes

- Show new or modified models/schemas with enough detail for a reviewer to assess correctness (field names, types, constraints, relationships).
- For projects using ORMs: show the model-level representation, not raw SQL.
- For projects using OpenAPI: show the schema definition.
- Note migration requirements (additive vs. breaking, data backfill needs).
- If no changes: "No schema changes required."

#### 4.3 API Changes

- Show new or modified endpoints with request/response shapes.
- Specify validation rules for new fields.
- Include a concrete example (request payload → response) when it aids understanding, especially for non-obvious mappings.
- Note whether changes are additive (non-breaking) or breaking.
- If no changes: "No API changes required."

#### 4.4 Scalability and Performance

- Estimate impact on CPU, memory, database load, and storage.
- State assumptions about expected scale.
- If impact is minimal, say so with brief justification (e.g., "Processing occurs only during application install/update and is lightweight for single containers").
- Do not over-engineer this section for features with obviously bounded impact.

#### 4.5 Security Considerations

- Cover input validation, authentication/authorization changes, and data exposure risks.
- If the feature inherits the existing security model without changes, state that and explain why it's sufficient.
- Do not invent security concerns that don't apply — reviewers will waste time evaluating irrelevant risks.

#### 4.6 Failure Handling and Recovery

- Enumerate concrete failure modes (not generic categories).
- For each: what happens, how the system recovers, what the user sees.
- Cover both API-side and agent-side failures where applicable.
- Note retry behavior and idempotency guarantees.

#### 4.7 RBAC / Tenancy

- Describe any new roles, permissions, or tenancy boundaries.
- Note visibility constraints and edge cases.
- If no changes: "No RBAC or tenancy changes required." with brief justification.

#### 4.8 Extensibility / Future-Proofing

- Explain how the design accommodates likely future enhancements.
- Do not over-design for hypothetical requirements. Focus on decisions that would be expensive to change later.
- If the feature is straightforward: one paragraph stating that and why.

### 5. Interface Changes

- Enumerate every concrete system surface that changes: new API endpoints, modified CLI commands, changed UI behaviors, configuration changes, new event types, new or changed data formats.
- Each IC gets its own subsection (`## IC-1: {short description}`) with a **Requirements** line mapping it to the PRD requirements it satisfies (many-to-many — one IC may satisfy multiple requirements, and one requirement may produce multiple ICs).
- The description must be specific enough to derive test cases from. Name the endpoint path, CLI subcommand, config key, or UI element, and summarize its purpose — but point to the relevant §4.x subsection for full detail (e.g., "See §4.3 for the request/response schema"). §5 exists for the enumeration and requirement mapping, not to duplicate the design detail already in §4. Between the IC description and the referenced §4.x content, a test engineer should have enough context to write a test case.
- IC numbers are immutable once assigned and must never be reused. Edits to the design may add new ICs (with the next unused number) but must not renumber existing ones. When an IC is removed during revision, delete it from §5 and retire its number — gaps in numbering are expected and indicate removed ICs. This stability enables stable test case IDs (`TC-FR1-01` exercising `IC-3`) and story references (`Interface Changes: IC-1, IC-2`) across revisions. Any reference to an IC number must be validatable against §5 — if the IC doesn't exist, the reference is stale.
- For requirements that produce no observable interface change (purely internal refactors, performance optimizations with no API surface), note this explicitly in the section with a brief rationale: "FR-5 is satisfied by internal changes to the scheduling algorithm with no new or modified interfaces."
- During initial drafting, order ICs by the requirement they primarily satisfy, not by technical layer. If IC-1 and IC-2 both serve FR-3, place them together. During revisions, preserve existing IC order and append new ICs with the next unused number.

### 6. Alternatives Considered

- At least one alternative for each non-trivial design decision.
- Include "Do nothing" if applicable.
- For each: brief description, specific pros, specific cons, rejection reason.
- Be honest about trade-offs — don't make the chosen approach look artificially superior.

### 7. Observability and Monitoring

- List new metrics, events, alerts, tracing spans, or structured log events.
- If none: "No new observability changes. Existing monitoring mechanisms apply."

### 8. Impact and Compatibility

- State whether changes are backward-compatible.
- Note migration requirements (schema, data, configuration).
- Note version compatibility constraints between components.
- If purely additive: state that clearly.

### 9. Open Questions

- Each open question gets its own numbered subsection with **Owner** (person or team who should answer) and **Impact** (which section or decision the answer affects). Derive the Owner from the source material — do not default to the document's Author(s). If not evident, write "To be determined."
- **Frame as clear, answerable questions.** Write "Should the backup archive include a file manifest, or is a SHA256 checksum sufficient?" not "To be determined — archive validation approach."
- Open questions are things that could not be resolved during drafting and need broader stakeholder input via PR review.
- **Transient by design.** When an open question is resolved during PR review (`/respond`), the answer is incorporated into the appropriate section of the design document (e.g., an architecture decision updates §4.1, a security constraint updates §4.5) and the entry is removed from this section. By the time the design PR is approved, this section should be empty and removed.
- **Design scope only.** This section contains technical design questions and risks. Process-level actions (e.g., "update Jira ticket text," "schedule a meeting to discuss") belong in the PR description or review discussion, not in the design document.
- This section is **optional**. If no open questions remain after drafting, omit it entirely.
