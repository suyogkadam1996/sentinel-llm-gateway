# ADR 0007: Quality scores from a checklist, a tested judge, and a gate without AI calls

**Status:** accepted · **Date:** 2026-12-24

## Context

`auto` sends easy questions to a cheaper model. We know what that saves, but not whether the answers
get worse. The customer accepts at most 2 points of quality loss.

## Decision

1. **24 questions with a checklist** (`data/quality_questions.json`): 12 simple, 12 difficult. A
   person wrote the points a good answer must contain.
2. **An AI judge ticks each point,** yes or no, and says if the answer contains something false.
   Yes/no questions give steadier marks than "1 to 10".
3. **The judge comes from another company** (Qwen) than the models it marks (OpenAI), and is not told
   which model wrote an answer.
4. **We test the judge first.** It marks 10 answers that a person already marked, including wrong
   answers that sound convincing. Its marks are only worth something if it agrees with the person.
5. **`auto` needs no extra AI calls.** Both models answer every question, so we look up which answer
   `auto` would have chosen. Changes to its rules can be tested at once and for free.
6. **Results are saved in git** (`data/quality_results.json`). A test compares them with the routing
   table on every push: changing a model or a question without measuring again turns the build red.
   The build itself needs no API keys.

## Consequences

**Good**
- "Is the cheap model good enough?" has a number and a list of the answers that lost points.

**Trade-offs**
- 24 questions can show a big difference, not a small one: one missed tick on a two-point question
  changes the average by about 1.4 points.
- Half of the questions are simple. With other traffic, quality and savings change.
- Answers differ a little each time. One run is one sample.
- The backup models (Gemini) are not scored yet.
- Live answers are not scored, because Sentinel does not store them.
