# ADR 0007: Quality scores from a checklist, a tested judge, and a gate without AI calls

**Status:** accepted · **Date:** 2026-12-24

## Context

`auto` sends easy questions to a cheaper model. We know what that saves, but not whether the answers
get worse. The customer accepts at most 2 points of quality loss.

## Decision

1. **36 questions with a checklist** (`data/quality_questions.json`): 12 simple, 12 difficult, 12 very
   difficult. Each has a list of points a good answer must contain.
2. **An AI judge ticks each point,** yes or no, and says if the answer contains something false.
   Yes/no questions give steadier marks than "1 to 10".
3. **The judge comes from another company** (Qwen) than the models it marks (OpenAI), and is not told
   which model wrote an answer.
4. **We test the judge first.** It marks 10 answers that a person already marked, including wrong
   answers that sound convincing. Its marks are only worth something if it agrees with the person.
5. **Unsteady marks are checked again.** When the two models get different marks for a question, the
   judge marks both answers two more times and the majority counts. Text with only one right form
   is checked by code instead.
6. **`auto` needs no extra AI calls.** Both models answer every question, so we look up which answer
   `auto` would have chosen. Changes to its rules can be tested at once and for free.
7. **Results are saved in git** (`data/quality_results.json`). A test compares them with the routing
   table on every push: changing a model or a question without measuring again turns the build red,
   and so does losing more than 2 points of quality.
   The build itself needs no API keys.

## First exam (24 December 2026, 24 questions)

| | Quality | Cost |
|---|---|---|
| Always the strong model | 98.6% | $0.003966 |
| Always the cheap model | 95.5%, corrected: 97.6% | $0.002572 |
| `auto` | 95.5%, corrected: 97.6% | $0.003547 (11% saved) |

- The judge agreed with a person on 32 of 33 marks. Still, it marked two **identical** answers
  differently ("I received the wrong address."). That was a judge mistake; the corrected numbers
  leave it out, and it is why point 5 exists.
- On the 14 questions `auto` sent to the strong model, both models scored the same (97.6%).
- The strong model was close to 100%, so the exam was too easy to show a difference. We added 12
  harder questions.

**Decided before the second exam:** if the strong model is at most 2 points better on the questions
`auto` sends to it, the strong model is not worth its price there, and the cheap model becomes the
default. If it is more than 2 points better, `auto` stays as it is.

## Second exam (24 December 2026, 36 questions)

| | Quality | Cost |
|---|---|---|
| Always the strong model | 97.2% | $0.007762 |
| **Always the cheap model** | **97.5%** | **$0.005230 (33% saved)** |
| `auto`, split by our rules | 96.5% | $0.007343 (5% saved) |
| Only the 26 questions that look hard | strong 96.2%, cheap 97.4% | |

The strong model was not better, so by the rule above **the cheap model is now the default**: `auto`
sends every question to `fast`. Both goals from the customer brief are reached without the cache: no
quality lost (goal: at most 2 points) and 33% saved (goal: at least 30%).

The cheap model is not proven to be *better*; 0.3 points is one tick. The result only says that this
exam finds no reason to pay more. Apps can still ask for `smart`, and the rules stay in the code for
the day a new pair of models gives another result.

## Consequences

**Good**
- "Is the cheap model good enough?" has a number and a list of the answers that lost points.

**Trade-offs**
- 36 questions can show a big difference, not a small one: one missed tick on a two-point question
  changes the average by about 0.9 points.
- A third of the questions are simple. With other traffic, quality and savings change.
- Answers differ a little each time. One run is one sample.
- The backup models (Gemini) are not scored yet.
- Live answers are not scored, because Sentinel does not store them.
