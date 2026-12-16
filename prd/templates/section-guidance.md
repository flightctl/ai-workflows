# PRD Section Guidance

Instructions for the AI on how to fill each section of the PRD template.
This file is read during the `/draft` phase. It is not included in the final output.

## General Rules

- **Audience.** Product, engineering, and test reviewers who know the product but may not know the code. Focus on user needs and what reviewers can verify.
- **Plain language.** Write for an international team — English may not be every reader's first language. Lead with the main point. Use common words, active voice, one main idea per sentence, and short paragraphs. Avoid idioms and filler. Expand unfamiliar acronyms on first use. Preserve exact technical terms, constraints, and testable conditions. Cut repetition, not detail readers need to make or verify decisions.
- **Favor conciseness.** These documents are read by humans. Write enough to communicate clearly and no more. If a section can be said in three sentences, do not use ten. Long PRDs don't get read.
- Write in third person, present tense.
- Be specific. Vague requirements produce vague implementations.
- Every claim should be traceable to the source requirements or clarification answers. Use standardized source markers for traceability:
  - `[Jira: EDM-2324]` — from the Jira issue description or acceptance criteria
  - `[Jira: EDM-2324, comment by @user]` — from a specific Jira comment
  - `[Clarify: R1.Q3]` — from clarification round 1, question 3 (matches `R1.Q3` headings in `02-clarifications.md`)
  - `[User]` — from direct user instruction during the workflow
  - Place markers at the end of the requirement or statement they support.
- **Consolidate markers.** When most requirements trace to the same Jira issue, tagging every statement with `[Jira: EDM-NNNN]` adds noise without aiding traceability. Instead:
  - Tag each FR/NFR with its specific source(s) only when the source is non-obvious or differs from the primary issue.
  - Rely on the metadata table's Jira link for the overall issue reference.
  - Reserve inline markers for clarification-derived changes (`[Clarify: ...]`) and direct user instructions (`[User]`).
- **Incorporate, don't narrate.** When a clarification changed the scope or corrected an assumption from the source material, write the requirement in its corrected form. Do not describe what the original source said, what was removed, or why a previous position was abandoned. The PRD states current intent; the clarification log preserves the editorial history.
- Do not invent features, constraints, or details not supported by the ingested requirements or clarification responses.
- **Content rules.** Follow `../../_shared/content-rules.md` for generated content.
- If information for a section is genuinely unavailable after clarification, write "To be determined — [what's needed]" rather than fabricating content.
- **Formatting restraint.** Use bold sparingly for genuine emphasis — terms the reader must not miss or that distinguish this requirement from a similar one. When every noun phrase is bold, nothing stands out and the document becomes harder to scan.
- **User-facing focus.** PRDs are written from a Product Manager's perspective. Every requirement should describe something a user can do, see, or experience. Signs that a requirement has strayed into design: it describes specific API fields, it references where in the code something will happen, or it describes something the user wouldn't be able to observe. Those details belong in design documents or enhancement proposals, not the PRD.
- **Cover all user interfaces.** Requirements should mention whichever interfaces actually expose the capability (UI, CLI, API). When the source material only mentions the API, ask during clarification whether a UI or CLI also exists before adding them. When multiple interfaces exist, list UI and CLI first.
- **Diagrams.** When a visual clarifies user flows, interaction sequences, or system boundaries in any section, use Mermaid diagrams. Only include a diagram when it adds clarity that prose alone cannot.
  - Use only `flowchart` or `sequenceDiagram` types (these render reliably on GitHub).
  - Keep diagrams simple: labeled nodes, clear edge labels, no styling directives (`style`, `classDef`, color codes).
  - Always introduce a diagram with a sentence explaining what it shows and why it's relevant.
  - Do not use ASCII art or PlantUML.

## 1. Problem Statement

- Lead with the user's pain, not the solution.
- Quantify impact if the source material supports it (e.g., "affects N users," "adds M minutes per deployment").
- Explain the cost of inaction — what happens if this work is not done.
- Keep to 3-5 sentences. If it takes more, the problem isn't well enough understood.

## 2. Goals and Non-Goals

### 2.1 Goals

- Goals must be **measurable outcomes**, not activities. "Reduce deployment time" is an activity. "Users can deploy a single-container app without writing Compose or Quadlet YAML" is a measurable outcome.
- Limit to 3-5 goals. If there are more, the scope is too broad.

### 2.2 Success Metrics

- This subsection is **optional**. If the source material provides no quantifiable targets and none can be reasonably derived, omit this subsection rather than filling it with "To be determined" rows.
- When included, each metric needs a target value and a baseline (the current state). If the baseline is unknown because this is a new capability, write "N/A (new feature)."
- Only include metrics supported by the source material. Do not invent numbers.
- 3-5 metrics is typical. More suggests you're measuring implementation details, not outcomes.

### 2.3 Non-Goals

- Non-goals are just as important as goals. They prevent scope creep and set expectations. Include anything a reasonable reader might assume is in scope but isn't.

## 3. Requirements

### 3.1 Functional Requirements

- **Assign a stable ID** to each requirement (FR-1, FR-2, ...). These IDs are referenced by acceptance criteria, design documents, and task breakdowns.
- Each requirement should describe a **user-facing capability** — what a user can do, see, or experience. If a requirement describes an API field, internal data structure, or code-level mechanism, elevate it to the user behavior it enables. For example, "the API accepts a `protocol` field" is design; "Users can specify whether a port mapping uses TCP or UDP" is a requirement.
- Each requirement should be **testable**. If you can't describe how to verify it from a user's perspective, it isn't specific enough.
- Use "must" for mandatory requirements, "should" for important but negotiable, "may" for optional.
- Group related requirements under subheadings if the list exceeds 8 items.
- Trace each requirement back to the source (e.g., "From Jira acceptance criteria," "Per clarification Q3").

### 3.2 Non-Functional Requirements

- **Assign a stable ID** to each requirement (NFR-1, NFR-2, ...). These IDs are referenced by design documents and task breakdowns.
- Include only constraints that are stated or clearly implied by the source material.
- Frame NFRs as **user-observable qualities**: responsiveness, reliability, scalability, security, accessibility, compatibility, observability. For example, "Users experience page load times under 2 seconds" not "the system should be fast." When the API is the user's interface, API-level targets like "Users receive API responses within 200ms at p95" are valid user-observable NFRs.
- Be concrete about user impact: "Users can complete a deployment in under 30 seconds" not "the system should be fast."

## 4. Acceptance Criteria

- These define **done**. They drive the testing strategy.
- Write as checkboxes — each should be independently verifiable.
- Acceptance criteria describe what a user can verify. If a requirement says "must support port mappings," the acceptance criterion says "A user can specify port mappings in the format host:container and the system correctly exposes the mapped ports." Do not include criteria that require inspecting internal state or database records. When the API is the user's interface, API responses and status codes are valid user-observable evidence.
- Cover the primary use cases. Edge cases belong in a test plan, not here.

## 5. Assumptions

- This section is **optional**. If the requirements rest on no unverified assumptions, omit this section rather than writing "None."
- An assumption is a statement the PRD treats as true but that has not been confirmed. If it turns out to be false, one or more requirements may need to change.
- Good assumptions surface hidden preconditions. These may be about the environment ("Users have cluster-admin privileges," "The upstream service is stable and versioned") or scope-related ("This feature assumes no UX/UI changes are needed," "Only validation and documentation work is required"). Scope assumptions often represent the reasoning behind release planning — if they turn out to be false, the work may need to be re-scoped or re-prioritized.
- Do not list things that are verifiable right now — verify them and state them as requirements or constraints instead.
- Assumptions are valuable specifically because they invite challenge. Reviewers should be able to look at this list and say "that one isn't true" before implementation begins.
- **Not the same as `[Assumption: ...]` markers.** Inline `[Assumption: ...]` markers flag AI judgment calls during drafting — they are transient artifacts resolved with the user in Step 6 and never appear in the final document. This section captures product-level preconditions that the user has acknowledged but that remain unverified.

## 6. Dependencies

- This section is **optional**. If the source material identifies no external dependencies, omit this section rather than writing "None."
- List teams, services, APIs, or external systems that this work depends on or that depend on this work.
- Include ordering constraints: "API changes must land before agent changes."

## 7. UX Context

- This section is **optional**. If no UX work has been done alongside this PRD, omit this section.
- The section captures **pointers** to UX work, not the UX work itself. A link to a prototype route or merge request with a brief note on scope and agreed decisions is enough. If the source already explains the flow, a link alone is sufficient.
- Include the commit, tag, or document version when available so downstream workflows can pin the revision they used.
- When source material contains UX context (user flows, wireframes, prototype references, interaction decisions), populate this section. When it does not, omit the section per the existing optional-section convention.
- UX work referenced here informs the technical design workflow and seeds the UX design workflow. It does not replace either — it gives them a head start.

## 8. Risks

- Each risk gets its own numbered subsection (8.1, 8.2, ...) with **Owner** and **Mitigation** fields.
- **Owner** is the person or team responsible for mitigating the risk — derive from the source material; do not default to the document's Author(s). If not evident, write "To be determined."
- Risks describe what could go wrong and the mitigation strategy, if known. If no mitigation is known yet, write "To be determined."
- Risks are permanent — they stay in the document even after the PRD is approved, unless the risk no longer applies.
- **Product scope only.** Process-level risks (e.g., "schedule might slip") belong in project management tools, not the PRD.
- This section is **optional**. If no product risks were identified during drafting or clarification, omit it.

## 9. Open Questions

- Each open question gets its own numbered subsection with **Owner** (person or team who should answer) and **Impact** (which section or decision the answer affects). Derive the Owner from the source material — do not default to the document's Author(s). If not evident, write "To be determined."
- **Frame as clear, answerable questions.** Write "Should tenants be able to configure scan sources, or is this fixed at install time?" not "To be determined — how much tenants configure versus fixed at install." The reader should know exactly what they're being asked.
- Open questions are things that could not be resolved during the clarify phase and need broader stakeholder input via PR review.
- Questions resolved during clarification should **not** appear here — they are already incorporated into the PRD body via locked decisions.
- **Transient by design.** When an open question is resolved during PR review (`/prd respond`), the answer is incorporated into the appropriate section of the PRD (e.g., a scope decision becomes a non-goal, a constraint goes into NFRs) and the entry is removed from this section. By the time the PRD is approved, this section should be empty and removed.
- **Product scope only.** Process-level questions (e.g., "when should we update the Jira text?") belong in PR discussion, not in the PRD.
- This section is **optional**. If no open questions remain after clarification, omit it entirely.
