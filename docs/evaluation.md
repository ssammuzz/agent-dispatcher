# Can small multi-agent systems outperform larger single-agent models?

**A controlled evaluation of Python programming tasks**

Samuel Molina Zabala · 22 December 2026 · agent-dispatcher 0.6.0

> This is a technical report from a personal project. It has not been peer reviewed.
> Claude, an AI model made by Anthropic, wrote the code and the text, chose most of
> the method and ran the experiment. The question and the decision to run it on both
> models are mine.

## Abstract

Teams of AI agents with roles are popular, but every role uses tokens that one agent
could spend on trying again. This report compares one agent with a team of a planner, a
coder and a reviewer, and with the parts of that team, on 12 short Python tasks. All had
the same limit of tokens. It used two models: a small one of 4 billion parameters and a
larger one of 35 billion. There were 1,200 runs, and hidden tests decided which ones were
solved.

**The small team did not beat the larger model:** it solved 35.8% of the runs, and one
agent with the larger model solved 78.3%. Adding roles gave no clear improvement in either model.
With the larger one, the team used 2.7 times as many tokens for each solved run as one
agent. The reviews fixed 4 of 493 wrong programs. Part of the waste had an unexpected
cause: when one small agent tried again, 88.3% of the time it copied its own discarded
program. Twelve short tasks are not enough to generalize.

## Research questions

1. Can a team of agents with a small model solve more tasks than one agent with a
   larger model?
2. With the same model and the same limit of tokens, does it help to add a planner, a
   reviewer or both?
3. How many tokens does each way of working use for each task that it solves?

## Methodology

**Tasks.** There are 12 tasks, each one a short Python function, such as splitting a bill
or reading amounts of money from several countries. [The text](../bench/tasks.toml) says
exactly what is wanted, with special cases that are easy to miss. All of them are
synthetic and were written for this. Each has
[one right answer](../bench/solutions.py) that passes all the cases, so all are possible.

**What counts as solved.** The agent sees two examples. If its program fails one, the
program is discarded and the agent tries again, with the failure and the discarded
program in front of it. When the examples pass, the attempts end, and hidden cases decide
if the task is solved. The agent never sees them or their result.

**Five ways of working.** They change one thing at a time, to know which one helps:

| Way | What happens in each attempt | Questions to the model |
| --- | --- | --- |
| One agent | It writes the program | 1 |
| Clean retries | The same, but after a failure it does not see its discarded program, only the error | 1 |
| Self-review | It writes the program, and then reads it again against the task | 2 or 3 |
| Plan first | A planner says what to do, and a coder writes the program | 2 |
| Team | The same, then a reviewer looks for mistakes, and the coder can fix them | 3 or 4 |

**The same limit for all.** Each run has 20,000 tokens, counting input and output. One
agent can spend on more attempts what a team spends on roles. The limit is checked
between attempts, so the last one can go over it. The results count the tokens that were
really used. Each attempt could take 30 minutes at most, and none did.

**Repeats.** Every task was run 10 times in each way with each model: 600 runs for each
model. So there are 1,200 runs, and only 12 independent tasks. The seed changes in every repeat and in every attempt, and it is the same for all
the ways.

**Intervals.** Repeats of one task look like each other, so they are not independent.
The 95 % intervals come from choosing the 12 tasks at random, with replacement,
10,000 times.

**Rounding.** Every percentage and every difference in points has one decimal. Differences are
calculated before rounding.

**Isolation.** The programs that the models wrote ran in a sandbox without network, with
20 seconds and 1 GB of memory.

## Experimental setup

| | Small model | Larger model |
| --- | --- | --- |
| Model | [Qwen3.5-4B](https://huggingface.co/Qwen/Qwen3.5-4B) | [Swift-Qwen4-35B-A3B](https://huggingface.co/ukisai/Swift-Qwen4-35B-A3B), made by UkisAI from Qwen4-35B-A3B |
| Parameters | 4 billion | 35 billion, about 3 billion of them active for each token. [Its base](https://huggingface.co/Qwen/Qwen4-35B-A3B) also has a table of 20 billion that it only looks up |
| Precision | 4 bits (Q4_K_M) | 4 and 8 bits (NVFP4 and FP8) |
| Server | llama.cpp `7ccfbb8` | vLLM |
| Thinking | Off | Off |
| Temperature, top-p, top-k | 0.7, 0.8, 20 | 0.7, 0.8, 20 |
| Longest answer | 3,000 tokens | 3,000 tokens |

The larger model runs on a shared server, and I have permission to use it. Its identity comes
from what the server says about itself, and its files could not be checked. The small model is
identified by the hash of its file, in
[evaluate.yml](../.github/workflows/evaluate.yml).

## Hardware

| | Small model | Larger model |
| --- | --- | --- |
| Machine | Computers of GitHub Actions, with 4 virtual processors and no GPU | A shared NVIDIA GB10-based inference server with 128 GB of unified memory |
| Memory of the server | Between 6.6 and 9.3 GB at its peak | Not measured, because the machine is not mine |
| Money paid | 0 | 0 |

**The times of the two models cannot be compared.** They ran on different machines, with
different servers, and the larger one also answered through the internet. Even the
computers of GitHub have several kinds of processors. The money does not include the
electricity or the price of the server.

## Results

### The small team against the larger model

**No small configuration came close to the larger model alone.** The best ones solved
35.8% of the runs, and one agent with the larger model solved 78.3%.

| Small model | Against one agent with the larger model |
| --- | --- |
| One agent | −58.3 (−71.7 to −45.0) |
| Clean retries | −49.2 (−62.5 to −35.8) |
| Self-review | −53.3 (−66.7 to −40.0) |
| Plan first | −42.5 (−57.5 to −28.3) |
| Team | −42.5 (−57.5 to −28.3) |

The numbers are points of difference, with their 95 % interval.

![Share of the runs that each way solved](evaluation/solved.svg)

### Qwen3.5-4B, the small model

| Way | Solved | At the first try | Passed only the examples | Attempts | Tokens in / out | Tokens for each solved run | Median time of the model |
| --- | --- | --- | --- | --- | --- | --- | --- |
| One agent | 24 of 120 (**20.0%**) | 20 | 49 | 880 | 616,239 / 402,941 | 42,466 | 126 s |
| Clean retries | 35 of 120 (**29.2%**) | 27 | 78 | 347 | 100,435 / 304,375 | 11,566 | 92 s |
| Self-review | 30 of 120 (**25.0%**) | 29 | 47 | 303 | 794,157 / 455,572 | 41,658 | 312 s |
| Plan first | 43 of 120 (**35.8%**) | 31 | 67 | 234 | 331,225 / 304,662 | 14,788 | 119 s |
| Team | 43 of 120 (**35.8%**) | 31 | 60 | 228 | 593,853 / 334,533 | 21,590 | 180 s |

### Swift-Qwen4-35B, the larger model

| Way | Solved | At the first try | Passed only the examples | Attempts | Tokens in / out | Tokens for each solved run | Median time of the model |
| --- | --- | --- | --- | --- | --- | --- | --- |
| One agent | 94 of 120 (**78.3%**) | 89 | 25 | 146 | 59,704 / 47,229 | 1,138 | 4 s |
| Clean retries | 93 of 120 (**77.5%**) | 90 | 27 | 129 | 36,118 / 39,906 | 817 | 3 s |
| Self-review | 91 of 120 (**75.8%**) | 86 | 26 | 141 | 196,948 / 70,028 | 2,934 | 4 s |
| Plan first | 98 of 120 (**81.7%**) | 93 | 22 | 131 | 133,195 / 89,553 | 2,273 | 9 s |
| Team | 99 of 120 (**82.5%**) | 97 | 21 | 128 | 212,890 / 89,117 | 3,051 | 10 s |

"Passed only the examples" are programs that looked right to the agent and to the
dispatcher, and failed a hidden case.

![Tokens for each solved run](evaluation/tokens.svg)

### Does adding roles help?

| Compared | Qwen3.5-4B | Swift-Qwen4-35B |
| --- | --- | --- |
| Clean retries against one agent | +9.2 (+0.8 to +18.3) | −0.8 (−3.3 to +1.7) |
| Self-review against one agent | +5.0 (−3.3 to +15.0) | −2.5 (−10.8 to +7.5) |
| Plan first against one agent | +15.8 (−0.8 to +33.3) | +3.3 (−4.2 to +14.2) |
| Team against one agent | +15.8 (−0.8 to +33.3) | +4.2 (−3.3 to +14.2) |
| Plan first against clean retries | +6.7 (−5.0 to +17.5) | +4.2 (−5.0 to +15.8) |
| Team against clean retries | +6.7 (−5.0 to +17.5) | +5.0 (−0.8 to +14.2) |
| Team against plan first | +0.0 (+0.0 to +0.0) | +0.8 (−7.5 to +8.3) |

- **With the small model, it is not clear.** Plan first and the team solved 15.8 points
  more than one agent, but the interval includes zero. Against clean retries they solved
  6.7 points more, and the interval includes zero too.
- **Luck is large.** One agent and clean retries do the same in their first attempt, with
  the same seed, and even so they got 20 and 27 right programs of 120. So most of the
  9.2 points between them are chance, although the interval does not include zero. What did
  change is the cost: clean retries used 60.3% fewer tokens in
  total.
- **With the larger model, no way was clearly better.** All of them solved between 75.8%
  and 82.5%. One agent with clean retries used the fewest tokens, and the team 3.7 times as
  many for each solved run.
- **The reviewer added nothing that could be measured.** The team and plan first solved
  exactly as many runs of each task with the small model. They share the seeds, so their
  first program was the same in 91 of 120 runs. That is why the interval has no width: it
  does not mean that the result is certain.

### Did three repeats say the same as ten?

| Way | Qwen3.5-4B, 1 to 3 | Qwen3.5-4B, 4 to 10 | Swift-Qwen4-35B, 1 to 3 | Swift-Qwen4-35B, 4 to 10 |
| --- | --- | --- | --- | --- |
| One agent | 13.9% | 22.6% | 83.3% | 76.2% |
| Clean retries | 25.0% | 31.0% | 80.6% | 76.2% |
| Self-review | 25.0% | 25.0% | 77.8% | 75.0% |
| Plan first | 36.1% | 35.7% | 80.6% | 82.1% |
| Team | 36.1% | 35.7% | 75.0% | 85.7% |

Not with the larger model. In the first three repeats, the team looked like the worst way.
In the other seven, it was the best one. Reporting only the first three would have been a
mistake.

### Separating the effects

- **Model.** With the same way of working, the larger model solved between 45.8 and
  58.3 points more. It is not only the size: it is also a newer generation, adjusted by
  another company, with another precision and another server.
- **Architecture.** Between the best and the worst way there were 15.8 points with
  the small model and 6.7 with the larger one.
- **Hardware.** It changes the time, and here it cannot be separated from the model. The
  small model took 45 to 101 s for each question on processors without a GPU, and the
  larger one 4 to 6 s on its server. That does not mean that the larger model is
  faster.

### Results for each task

Solved, out of 10.

**Qwen3.5-4B**

| Task | One agent | Clean retries | Self-review | Plan first | Team |
| --- | --- | --- | --- | --- | --- |
| `duration` | 0 | 0 | 0 | 0 | 0 |
| `pages` | 5 | 4 | 3 | 4 | 4 |
| `split` | 2 | 4 | 3 | 7 | 7 |
| `money` | 0 | 0 | 0 | 0 | 0 |
| `version` | 0 | 0 | 0 | 0 | 0 |
| `repeats` | 3 | 3 | 2 | 7 | 7 |
| `words` | 0 | 0 | 0 | 0 | 0 |
| `latest` | 6 | 9 | 8 | 9 | 9 |
| `order` | 3 | 6 | 4 | 8 | 8 |
| `template` | 0 | 0 | 0 | 0 | 0 |
| `totals` | 4 | 4 | 4 | 0 | 0 |
| `limit` | 1 | 5 | 6 | 8 | 8 |

**Swift-Qwen4-35B**

| Task | One agent | Clean retries | Self-review | Plan first | Team |
| --- | --- | --- | --- | --- | --- |
| `duration` | 8 | 9 | 6 | 7 | 9 |
| `pages` | 10 | 10 | 10 | 10 | 10 |
| `split` | 10 | 10 | 10 | 10 | 10 |
| `money` | 2 | 1 | 3 | 4 | 1 |
| `version` | 3 | 3 | 7 | 8 | 8 |
| `repeats` | 10 | 10 | 10 | 9 | 10 |
| `words` | 5 | 5 | 4 | 4 | 6 |
| `latest` | 10 | 10 | 8 | 10 | 10 |
| `order` | 10 | 10 | 9 | 9 | 10 |
| `template` | 9 | 9 | 10 | 10 | 10 |
| `totals` | 7 | 6 | 5 | 7 | 5 |
| `limit` | 10 | 10 | 9 | 10 | 10 |

## Failure analysis

**The small model copied its own mistake.** In "one agent", 652 of the 738 programs that
came after a failure (88.3%) were identical to the one before, character by character. The
model had in front of it the program, the error and the task. Without the program, it
never repeated it, in 184 tries. The discarded program had been added after the pilot, as
an improvement. For this model it was the opposite: 47 of the 120 runs ended without
passing the two examples, against 7 with clean retries.

**A plan also breaks that loop.** Every attempt has another plan, and the coder repeated
its program only 6 times of 86. Part of what a planner seems to add can be just that.

**Planning also hurts.** In `totals`, one agent solved 4 of 10 and the ways with a planner
solved none. The whole text has to go to the CSV reader of Python. With a plan, most
programs cut it into lines first, and that loses the line breaks inside quotes.

**The reviews did not find the mistakes.** This counts every program that was reviewed:

| | Self-review, small | Team, small | Self-review, larger | Team, larger |
| --- | --- | --- | --- | --- |
| Wrong programs | 259 | 155 | 50 | 29 |
| Of those, fixed by the review | 2 | 0 | 2 | 0 |
| Of those, approved | 0 | 136 | 36 | 28 |
| Right programs | 28 | 43 | 91 | 99 |
| Of those, broken by the review | 0 | 0 | 2 | 0 |

The reviewers of the teams approved 164 of 184 wrong programs. When the small model
reviewed itself, it never approved anything. It wrote the program again, almost always
with the same mistake.

**Five tasks were out of reach for the small model.** `duration`, `money`, `version`,
`words` and `template` were never solved, in any way. The common causes were:

- Letters outside English: `words` cut "ñandú" at the ñ.
- Order that is not checked: `duration` accepted "30m1h".
- Special cases of the text that are ignored, such as the double braces in `template`.
- Answers that never end. In 136 of the 1,992 attempts, the model kept reasoning inside
  the comments of the code until it reached the 3,000 tokens.

**The larger model failed in fewer places.** Most of its failures were in `money`,
`version`, `words` and `totals`. For example, it read "12.34.567" as a valid amount, and
it raised another kind of error for an amount that is not a number. In `version`, one
agent solved 3 of 10, and the ways with more roles or with a review solved 7 or 8. No
other task changed as much for this model, and one task is not a pattern.

## Method history

These are the mistakes that were found, and what was done with the runs that had them.

1. **Endless answers.** In the pilot, the small model sometimes wrote until it ran out of
   space. Every answer now stops at 3,000 tokens, for both models.
2. **The same seed in every attempt.** The model repeated the same wrong answer, so trying
   again was useless and one agent looked worse than it was. Each attempt now has its own
   seed.
3. **Trying again without seeing the discarded program.** The agent only got the error.
   Now it also gets the program that failed.
4. **Programs without a sandbox.** In the pilot, they ran directly on the computer.
5. **The limit of tokens went from 40,000 to 20,000,** to finish in a reasonable time. It
   was decided with the pilot and before the full runs.

The pilot is not in the results, because these problems changed what was being measured.
It favored the team, which solved three tasks that one agent did not.

**A first full run was cancelled when the second mistake was found.** Only one task of it
had been seen, and there one agent did better: 3 of 3, against 2 of 3 for the team. Two
other runs were started again for technical reasons: in one the server did not start, and
the other used too many computers at once.

**Some decisions came after seeing results.** They are explorations, not tests of
something that was written down before:

- The first plan was one agent against a team, with three repeats. Self-review and plan
  first were added after seeing those, to know which role helped.
- Then seven repeats were added, because three were too few. No more were added later.
- Clean retries was added at the end, after finding that the small model copied its
  discarded program, to check if that explained the difference.

No run was removed for its result. The tasks and the hidden cases did not change after
the first run.

## Limitations

- **Twelve short tasks are not enough to generalize.** Each one is a single Python file. In
  a big project, dividing the work could help or hurt much more.
- **An AI wrote the tasks, the hidden cases and the right answers.** They were checked by
  running them, but another person could have understood some sentence differently.
- **Only two models, and one of each size.** The larger one could be better for reasons that
  are not its size.
- **The identity of the larger model is what its server says.** Its files could not be
  checked.
- **Thinking was off** in both models, to compare them with the same limits. Both could do
  better with it.
- **One set of prompts.** Another reviewer, with better instructions or able to run the
  program, could help.
- **The roles use the same model.** A team that mixes models was not measured.
- **Seeds are shared between ways,** so with the small model their results are related. They
  are not independent samples.
- **The intervals only cover the choice of tasks.** Many comparisons are shown, and with so
  many, one can look important by chance.

## Reproducibility

- The code, the tasks and the right answers are in [bench/](../bench/README.md).
- The [results](../bench/results) have one line for each run. The compressed files have
  everything that the models wrote, in every attempt.
- These commands make the tables, the charts and the count of reviews again:

  ```bash
  python bench/report.py bench/results/*/results.jsonl
  python bench/chart.py docs/evaluation bench/results/*/results.jsonl
  python bench/reviews.py bench/results/qwen3.5-4b/attempts.jsonl.gz
  ```

- [evaluate.yml](../.github/workflows/evaluate.yml) repeats the small model for free, in a
  copy of this repository. The exact version of llama.cpp and the hash of the model are
  there.
- The runs used versions 0.3.0 to 0.5.0, and clean retries the code of 0.6.0. Between
  them, the agents could only notice one change: a program that goes over the limit of
  time or memory now gets a message that says it.
- For the larger model, `bench/compare.py` works with any server that has the chat API of
  OpenAI. My server is private.
- Do not expect the same answers. The seeds are fixed, but the kind of processor changes
  them: with the small model, one agent and clean retries gave the same first program in
  39 of 120 runs. With the server of the larger model, in 5 of 120.

## Changes to this report

**22 December 2026, after it was published.** Only how it is shown. The runs, the method and the
conclusions are the same.

- Percentages and points now have one decimal. With whole numbers, 98 and 99 solved runs of 120
  both said 82%, and 93 and 94 both said 78%.
- "Tokens for each solved task" is now "for each solved run", which is what it always measured.
- The text says that 1,200 runs are not 1,200 independent tasks.
- The server of the larger model is described by its hardware, and not by who owns it. The same
  description replaced the old one in the first line of its file of results.

## Conclusions

1. **A small team did not beat a larger model alone.** Here, changing the model mattered
   much more than changing the way of working.
2. **Adding roles did not clearly help.** With the small model the result is inconclusive.
   With the larger one, the roles used more tokens for a difference that can be chance.
3. **What the agent sees when it tries again matters.** The small model copied its discarded
   program instead of fixing it. Hiding it used 60.3% fewer tokens and did not solve less.
   Agent dispatcher now does that by default with local models.
4. **A model that reviews by reading is not a check.** The reviewers of the teams approved
   89.1% of the wrong programs. Running the programs is what found the mistakes.

These are the results of 12 synthetic tasks and two models, not a general rule about
agents.

## Future work

- Tasks that need changes in several files, where dividing the work could matter more.
- A team that mixes models: a larger one that plans and a small one that writes.
- A reviewer that runs the program with its own cases, instead of only reading it.
- Both models on the same machine, to compare their times and their energy.
