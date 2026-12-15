You are rating a software specification that an AI coding agent was given before it
wrote code. Rate only **how-to-build detail**: how much of the *implementation* the
spec decides for the agent. Do NOT rate what-to-build detail (requirements, acceptance
criteria, user stories, edge cases); a spec can be rich in requirements and still be 0.

Scale:
- **0 — Goal only.** Describes the problem, user story, or desired behavior. Every
  implementation choice (components, libraries, files, data structures) is left open.
- **1 — Approach.** Names the general approach: a component, layer, library,
  framework, or pattern to use, without saying how the code is organized.
- **2 — Design.** Specifies structure: which modules/files to create or change,
  data models, API endpoints, interfaces between parts.
- **3 — Prescriptive.** Specifies the code itself: function signatures, schemas
  with types, code blocks, or a step-by-step task list tied to specific files.

Rules:
- Score the highest level the spec reaches for the *main* change, not an aside.
- Templates, headings, and placeholders count for nothing; only filled-in content counts.
- Quote 1–3 short verbatim snippets from the spec as evidence for your level.

Return only JSON:
{"score": <0|1|2|3>, "evidence": ["<quote>", ...], "rationale": "<one sentence>"}

<spec>
{{SPEC}}
</spec>
