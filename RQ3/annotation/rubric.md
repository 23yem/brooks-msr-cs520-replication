# How-to-build detail rubric (0–3)

This rubric rates **how much of the implementation the spec decides**. It does not
rate requirement quality. The same text is in `prompts/score_how_detail.md`; keep the two in sync.

```mermaid
flowchart TD
    Q1{"Does the spec name ANY implementation choice?<br/>component, library, framework, layer, pattern"} -->|no| L0[0 · Goal only]
    Q1 -->|yes| Q2{"Does it say how the code is organized?<br/>modules/files, data models, endpoints, interfaces"}
    Q2 -->|no| L1[1 · Approach]
    Q2 -->|yes| Q3{"Does it specify the code itself?<br/>signatures, typed schemas, code blocks,<br/>step-by-step tasks tied to files"}
    Q3 -->|no| L2[2 · Design]
    Q3 -->|yes| L3[3 · Prescriptive]
```

| Level | Spec says… | Anchor example (replace these with real SpecMine excerpts in calibration, issue B1) |
|---|---|---|
| 0 | goal, user story, behavior | "Users can reset their password by email." |
| 1 | general approach | "Use Redis to store reset tokens with a TTL." |
| 2 | structure | "Add `auth/reset.py` with a `ResetToken` model (user_id, token, expires_at) and `POST /auth/reset`." |
| 3 | the code | "`def issue_token(user_id: int) -> str` … Task 3: in `auth/reset.py`, call `redis.setex(key, 900, token)`." |

**Rules**
- Rate the highest level reached **for the main change**, not a side remark.
- Headings, templates, and placeholders (`[NEEDS CLARIFICATION]`, `TODO`) count for nothing.
- Requirements, acceptance criteria, Gherkin, and edge cases are *what to build*. They don't raise the score.
- A `tasks.md` list tied to files ("T012 Create src/models/user.py") is level 3.
- When torn between two levels, pick the lower one and write a note.
