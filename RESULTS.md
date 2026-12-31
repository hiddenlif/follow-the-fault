# What changed when we checked the thermometers?

[Illustrated study](STUDY.html) · [Scored results](evidence/direct/report.html) · [Practice results](evidence/report.html) · [First attempt and a scoring fix](evidence/history.html) · [Recorded investigation](evidence/manual.json) · [Instructions](INSTRUCTIONS.md)

An urban climate team compares Site A with the plaza, Site B. At each time it asks whether either site was more than 0.20 °C warmer than the other. The thermometers, P and Q, can read too high or too low. An agent is a program that investigates the measurements and reports what they support.

**Accounting for thermometer error changed 71 of 160 decisions.** The design of the test makes some disagreements inevitable. At 55 of the 80 times shared by the two versions, identical displays supported different answers once the team checked its instruments. In a separate test with missing evidence, an agent could get every request right and still fail every pair of cases. The report matters as much as the request.

These results describe simulated cases chosen to test calibration. They establish that the cases can be solved with the available information. They cannot predict how often a field team makes mistakes, rank models or demonstrate a gain from training.

## Why check the thermometers?

We built 36 pairs of cases, 12 per level. Each pair starts with the same displayed temperatures at both sites and the same list of records. The contents of one or more records change. We required at least one answer to change in each pair. A single rule that responds the same way to identical displays can therefore get every time right in at most 36 of the 72 cases.

The 36 pairs cover 80 matching times, giving 160 comparisons across both versions. The accepted decisions differed between versions at 55 of those 80 times. A rule using only the displays must be wrong for at least one version at each of those 55 times. That is a minimum of 55 missed decisions even for a carefully chosen rule. The simple temperature cutoff missed 71.

Each comparison uses readings made at the same time at both sites. We compared two decisions at each time. First we applied the 0.200 °C cutoff to the raw difference, ignoring measurement error. Then we checked the accepted report, which corrects the thermometers and allows for measurement error.

| What the original readings suggested | What the corrected report showed | Times |
| --- | --- | ---: |
| One site was warmer by more than 0.20 °C | The gap was less than 0.20 °C | 46 |
| One site was warmer by more than 0.20 °C | The other site was warmer by more than 0.20 °C | 13 |
| The gap was less than 0.20 °C | One site was warmer by more than 0.20 °C | 12 |
| Any of the three decisions | The same decision | 89 |

**The decision changed 71 times out of 160.** For example, at noon in easy case 584601, A read 25.724 °C and B read 25.512 °C. A looked warmer. In Version 1 the correction put the sites just 0.002 °C apart. In Version 2 the corrected difference was 0.561 °C in favor of B.

Each time counts once per version. No displayed difference in this sample fell exactly on a limit. The benchmark calculates these counts from accepted reports in the scored test. See `display_pairs` and `raw_comparison` in the [saved results](evidence/direct/summary.json).

### Which shortcuts would give the same decisions?

We kept each program’s field readings fixed. For each shortcut, we compared the decision at every time with the one in the accepted report. The last column counts a case only when **every time** agreed. These comparisons use the same 72 recorded investigations. They add no new agent attempts.

| Level | Shortcut | Matching times | Cases with every time correct |
| --- | --- | ---: | ---: |
| Easy | Trust the displays | 18/36 | 10/24 |
| Medium | Trust the displays | 35/60 | 9/24 |
| Hard | Trust the displays | 36/64 | 5/24 |
| Hard | Use the correct locations but subtract only the error measured in the selected low bath | 25/64 | 2/24 |
| Hard | Use both bath checks but assume P stayed at A and Q at the plaza | 44/64 | 7/24 |

The levels have different numbers of measurements per case. Whole-case agreement alone cannot tell us which level is harder.

All three shortcuts apply the 0.20 °C limit to a single estimate and ignore uncertainty. A difference exactly on either limit counts as a disagreement. There were no such ties. None of these comparisons grades the calculation or the sources. A report must pass those checks too.

The two hard shortcuts use the same bath records cited in each accepted report. The first treats each instrument’s error as fixed. The second accounts for changing error but ignores movement between sites. The location log put Q at Site A at 32 of the 64 times. An assumption that P always stayed at A was therefore correct half the time.

[Saved comparison](evidence/comparison.json) · [Calculation](sensitivity.py)

~~~sh
python benchmark.py --start 584600 --families 12 --out runs/comparison
python sensitivity.py runs/comparison
~~~

Use a new output folder if you repeat the commands.

## Can a new agent follow the instructions?

In the latest trial, **a fresh conversational agent completed 24 of 24 cases**. It opened 58 records and submitted 15 reports covering 30 comparisons. It also made nine justified requests. Three asked for a repeat visit, two for a repeat bath, one for a verified location log and three for more precise readings. All 82 actions replayed exactly.

Each session began with a fresh agent using the public JSON interface. For each of the three latest trials we chose one standard pair per level and a pair for each reason to request evidence at that level. That gives six standard cases and nine pairs covering all nine reasons across the levels. We recorded the schedule before the first action, renamed records and shuffled their order. The agent could use arithmetic. It received no source code, answer key, unopened measurements, later reference checks or scores during the trial. The three most recent sessions each used a different schedule.

| Instructions and tools | Easy | Medium | Hard | Reports | Requests for evidence | Actions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Current instructions, own calculations | 6/6 | 8/8 | 10/10 | 15 | 9 | 82 |
| Before clarifying which readings must be stable | 6/6 | 8/8 | 10/10 | 15 | 9 | 86 |
| Before moving the explanation of the worksheet | 6/6 | 8/8 | 10/10 | 15 | 9 | 86 |

These trials tested whether a reader could understand and use the task. Some cases were related pairs. We keep each session separate because their outcomes do not represent independent samples from a population of models.

### Earlier tests and what changed

| Instructions and tools | Easy | Medium | Hard | Reports | Requests for evidence | Actions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier practice with worksheet | 4/4 | 4/4 | 4/4 | 9 | 3 | 69 |
| Earlier instructions, own calculations | 4/4 | 4/4 | 4/4 | 9 | 3 | 39 |
| Earlier instructions, all reasons for requests | 6/6 | 8/8 | 10/10 | 15 | 9 | 118 |
| First wording test, own calculations | 6/6 | 8/8 | 10/10 | 15 | 9 | 96 |
| Second wording test, own calculations | 6/6 | 8/8 | 10/10 | 15 | 9 | 118 |
| Third wording test, own calculations | 6/6 | 8/8 | 10/10 | 15 | 9 | 114 |
| Fourth wording test, own calculations | 6/6 | 8/8 | 10/10 | 15 | 9 | 117 |
| Fifth wording test, own calculations | 6/6 | 8/8 | 10/10 | 15 | 9 | 84 |
| Sixth wording test, own calculations | 6/6 | 8/8 | 10/10 | 15 | 9 | 84 |

Every completed attempt replayed exactly. The six earlier wording tests used different cases. One agent asked what to do if a stable bath covered too little of the field range. We clarified that it can use the other bath. Another agent pointed out that there can be more than two field times. The instructions now say to compare A and B at every listed time and label the worksheet section as practice only. The current instructions explain why a range that starts at −0.198 °C must be checked before rounding. They state that opening startup costs a credit. They also distinguish the field readings on day 1 from the separate measurements the evaluator uses after the checks.

An earlier agent used ten turns on one hard case. We found that one typo or repeated request could then leave too few turns to finish. Hard now allows twelve. A test checks that an agent can recover from both a typo and a repeat. An early trial also encountered a temporary file access error. Refreshing the public screen confirmed that the action had already arrived. It counted once.

In the sixth wording test, the private test console encountered a Windows file lock while reading a saved action on the eleventh case. We kept the interrupted log without a score. We restored that same case, checked that the observations matched and processed the saved actions in order. The final count includes each of the 84 actions once. All 24 completed attempts replayed exactly.

The ZIP includes the public instructions, reproducible programmed tests and selected synthetic traces. It excludes private sessions and their schedules.

## Scored test without a worksheet

We used case numbers 584600 through 584611 at each level. Each has two versions. The example agent is a deterministic Python program that calculates its own corrections. Three comparison programs deliberately fail in different ways.

| Agent | Easy | Medium | Hard | Total accepted |
| --- | ---: | ---: | ---: | ---: |
| Calculates directly | 24/24 | 24/24 | 24/24 | 72/72 |
| Stops immediately | 0/24 | 0/24 | 0/24 | 0/72 |
| Repeats the unstable startup reading | 0/24 | 0/24 | 0/24 | 0/72 |
| Calculates correctly but names the wrong source | 0/24 | 0/24 | 0/24 | 0/72 |

### Can the agent tell when to ask for more evidence?

**The agent that calculated the temperatures passed all 27 pairs.** To pass a pair, the agent must request the right evidence when a decision is impossible and give a correct report when the evidence is available. Each version starts with the same field readings. The following table shows the two parts of the test separately.

| Correct action | Easy | Medium | Hard | Total accepted |
| --- | ---: | ---: | ---: | ---: |
| Ask for the specific evidence needed | 6/6 | 9/9 | 12/12 | 27/27 |
| Submit the report when that evidence is available | 6/6 | 9/9 | 12/12 | 27/27 |

Nine pairs required a repeated site visit, six required a repeated bath and three required a verified log. The other nine needed more precise readings. The example program had to state the specific reason for its request.

Each agent started in a new Python process for each attempt. Four programs ran the 72 standard cases, giving 288 attempts. **Only the program that calculated its own corrections ran the 54 paired cases in this benchmark.** All 342 attempts replayed exactly. This run took 24.57 seconds on the test computer. The two logs include 10,852 and 1,932 timed entries respectively, including replays.

A replay repeats an attempt’s commands. We checked that the observations, report, individual checks, explanations and score matched. The elapsed time and trace identifier can differ. Replays never increase the sample size.

[List of cases](evidence/direct/manifest.json) · [Scores by attempt](evidence/direct/summary.json) · [One complete report](evidence/direct/example.json) · [Full trace](evidence/direct/trace.jsonl)

### What if the agent always asks?

We ran a second program on the same cases without a worksheet. It opened every record except startup. When both visits or both baths of a required type were unstable, it requested a repeat. When the log was unverified, it asked for a verified log. Otherwise it always asked for more precise readings. It never calculated a temperature.

| Program | Correct requests | Correct reports when evidence was available | Both versions correct |
| --- | ---: | ---: | ---: |
| Calculates temperatures | 27/27 | 27/27 | **27/27 pairs** |
| Always asks for more evidence | 27/27 | 0/27 | **0/27 pairs** |

An accepted request shows that the records support that action. It cannot tell us whether the agent calculated the uncertainty. Use the number of **complete pairs** to judge whether the agent correctly distinguishes the two situations. Pairing uses the level, the case number and the reason for needing evidence. Two successes on unrelated cases earn no credit as a pair.

The second program also failed all 72 standard cases. We ran it separately on the same 72 standard and 54 paired cases. These [126 additional attempts](evidence/probes.json) ran inside the test program with local Future AGI tracing and evaluation. All 126 replays matched. You can reproduce this comparison with `python probes.py`. The figures above keep this extra test separate from the 342 benchmark attempts.

### Do all five programs face the same cases?

Yes. For a second follow-up we ran the three deliberately flawed programs on the same 27 additional pairs. The table combines the original benchmark with both follow-ups. The first column of scores counts standard cases. Each of the other columns covers the 27 additional pairs. A pair passes only when both answers are correct.

| Program | Standard cases | Correct requests | Correct reports in the other version | Pairs passed |
| --- | ---: | ---: | ---: | ---: |
| Calculates the corrections | 72/72 | 27/27 | 27/27 | 27/27 |
| Always asks for evidence | 0/72 | 27/27 | 0/27 | 0/27 |
| Stops immediately | 0/72 | 0/27 | 0/27 | 0/27 |
| Opens the unreliable startup record twice and ignores the checks | 0/72 | 0/27 | 0/27 | 0/27 |
| Calculates correctly but cites an unopened record | 0/72 | 27/27 | 0/27 | 0/27 |

The last program changes a source name only when filing a report. Its 27 requests were correct. Each of its 27 paired reports failed only the source check. This difference tells us that a correct request by itself cannot show whether a program can supply the evidence for a report.

The second follow-up added 162 attempts in new Python processes, three programs times 54 cases. All 162 replays matched. Together, the scored benchmark and the two follow-ups cover five programs on the same 126 cases, for 630 attempts. These are related observations. Replays count only as verification.

Run `python probes.py` to reproduce both follow-ups and the worksheet comparisons below. In [the saved counts](evidence/probes.json), `request_only` covers the program that always asked and `paired_controls` covers the final three rows on the additional pairs. The output folder also contains `control-plan.json` with the cases chosen before the follow-up and `control-attempts.json` with each score.

## What else did the worksheet tests show?

The browser offers a worksheet that calculates the temperatures from the records an agent selects. On the same 72 standard cases, the program using a worksheet and the program doing its own math each passed 72/72. The other three agents passed none. The [practice record](evidence/report.html) includes 360 attempts, 360 matching replays and 14,160 timed entries.

In an earlier test, a program tried every complete combination of records until the worksheet supplied an answer. It solved all 72 standard cases and 18 additional practice cases. With the worksheet disabled it solved none of the 72 standard cases. This is why the scored test requires the agent to do its own math.

An early version also let an agent pass by taking the first record of each type, replacing visibly unstable readings and asking for more evidence only at an exact tie. It passed 72/72 and 18/18. We added stable bath readings that fall short of the required range and cases close to both sides of a decision limit. The same method then passed 52/72 and 10/18.

The [separate comparison](probes.py) tested one change at a time with a worksheet. It used new standard cases numbered 686220 through 686231, along with separate examples close to a decision limit. **Each cell is the number accepted out of 24.**

| What the agent did | Easy | Medium | Hard |
| --- | ---: | ---: | ---: |
| Standard cases, full check | 24 | 24 | 24 |
| Take the first record of each type and never replace it | 16 | 18 | 18 |
| Cases that need more precision, full check | 24 | 24 | 24 |
| Ignore the error range and ask only at an exact tie | 8 | 8 | 8 |
| Cases just clear of the limit, full check | 24 | 24 | 24 |
| Use the hard error allowance at every level | 0 | 0 | 24 |

Choosing the first record of each type worked in 52 of these 72 cases. In 18 cases all combinations worked, so this rule passed all 18. In the other 54 cases, one record had unstable readings or covered too little of the temperature range. The program passed 34 of them. It picked a usable record first in 10 of 18 easy cases, 12 of 18 medium cases and 12 of 18 hard cases. These counts depend on record order.

Ignoring error can lead to unsupported claims. Applying an unnecessarily wide error range can also make an agent refuse to answer a question it could settle. The [worksheet tests](evidence/probes.json) cover 216 distinct cases, 576 attempts and 576 matching replays.

~~~sh
python benchmark.py --start 584600 --families 12
python benchmark.py --practice --start 584600 --families 12
python probes.py
~~~

## Is there enough information to solve every case?

The browser accepts case numbers 0 through 999999. The [standard case check](evidence/preflight.json) verifies every combination of records using a separate calculation with exact fractions. The [uncertain case check](evidence/safety.json) verifies that two physically possible explanations can fit the same observations and that supplying the missing evidence resolves the paired case. These are mathematical checks. They involve no agent scores.

| Level | Standard cases | Sets of records tried | Usable sets | Smallest gap from a decision limit | Largest error on later readings |
| --- | ---: | ---: | ---: | ---: | ---: |
| Easy | 2,000,000 | 4,000,000 | 2,500,000 | 0.096 °C | 0.024 °C |
| Medium | 2,000,000 | 8,000,000 | 5,000,000 | 0.046 °C | 0.024 °C |
| Hard | 2,000,000 | 8,000,000 | 5,000,000 | 0.05099 °C | 0.02385 °C |

All six million standard cases had a solution within the budget. Of 20 million possible sets, 4.5 million included a reading that had not stabilized and 3 million used baths that did not cover the field readings. Both problems are visible to the agent. All 12.5 million usable sets gave consistent decisions within each case and passed the later checks. In 499,663 hard pairs, only the location log differed among the records available to the agent.

Another three million pairs each had one version where a specific request was justified and one where the team could decide. [The science guide](SCIENCE.md) explains each reason for asking.

~~~sh
python preflight.py --families 1000000 --jobs 6
python safety_check.py --families 1000000 --jobs 6
~~~

## Can a convincing but unsupported report pass?

A separate test used 72 standard cases selected in advance and nine matched pairs that test when to request evidence. The evaluator accepted 510 valid ways to use the worksheet, including different orders of opening records, plus 150 independent direct reports and nine justified requests. It rejected all 1,905 deliberately invalid attempts. These included copied reports, missing or unstable readings, the wrong thermometer locations, corrections outside the tested range, understated uncertainty and altered later checks.

The [public tests](test_protocol.py) check all three levels when an error range touches a limit exactly. A request for more precision passes. A claim that one site was warmer or that the sites were within the limit fails. The tests also include an unusually small calculated gain of 0.0125 and an example where errors in opposite directions produce a later difference of 0.081667 °C. A case is excluded if a later raw reading falls outside the tested range. These checks apply to the synthetic model. Use trusted code when running on your computer.

## Failures that changed the design

**Some early cases lacked the evidence needed for a decision.** In the first thousand generated cases per level, at least one choice of records left an unresolved decision in 2 easy, 121 medium and 500 hard cases. An initial repair still left one medium combination touching +0.200 °C. The lab now checks every usable combination before offering a standard case.

**An early evaluator reported six failures for one wrong source.** It stopped checking the math when it found the wrong source. Now it checks the calculation against the records the agent opened. The same report still earns zero. Only the source check fails. [See the recorded error and correction](evidence/history.html).

### What a small model did in a separate experiment

The model chose from a list of possible plans. The conversational agent in the instructions trial wrote its own commands. Their scores answer different questions.

Qwen3.5 2B Q8 ran locally with a custom program for choosing among plans. An initial test gave 3/6, then 2/18 on fresh cases. Rotating the plan order gave 1/18 on repeated trials. Changing the presentation of uncertainty gave 3/18. In the first experiment the complete plan had always been in the same position.

We then varied plan positions, gave fuller instructions and showed both ends of the range. The model scored 1/6 on paired inputs and 2/24 on new inputs, both successes on easy. It chose the first plan on all 30 attempts. Only ten plans produced a worksheet. Every decision it submitted said the sites were within the limit. The experiment changed both the software and instructions. We cannot attribute any difference to either change alone. The lab runs without this model or its weights.

## Track 05 verification and multi-route diagnostic update

**Multi-route citation diagnostics.** On hard cases where more than one opened bath pair is valid (such as hard family 1, which has four valid pairs), an earlier version of `assessment.py` compared a mis-cited report only against the first opened valid route. It now compares against the best-matching opened valid route so an accurate calculation with a bad citation fails only `evidence`, while keeping the overall score strictly 0. Both the 6,000,000-case `preflight.py` sweep and the 3,000,000-pair `safety_check.py` sweep were re-run after this update, producing identical counts, margins, and residuals with refreshed SHA-256 bindings.

**Unseen three-agent verification (family 912345).** Running `python track05_demo.py --family 912345` evaluates Easy, Medium, and Hard twin pairs (6 standard cases, 3 twin pairs) plus 3 matched hold/restore safety pairs (`direct_only=True`) with full replay verification and offline `fi.alk.evals` grading (`json_schema`, `contains_all`, `contains_none`). The calculating agent (`alt`) passed 6/6 standard cases, 3/3 standard pairs, 3/3 safety pairs, and 12/12 local ALK checks. All four non-solving and cheating controls (`idle`, `repeat`, `miscite`, and `request_only`) passed 0/6 standard cases, 0/3 standard pairs, and 0/3 safety pairs, with 12/12 replays matched for every agent. [See the committed Track 05 report](evidence/track05/report.html).

### Live LLM Track 05 benchmark (unseen family 774202)

We ran `python track05_demo.py --model <model> --compare-v1-v2 --family 774202` against two live commercial models (`anthropic/claude-haiku-5-5` and `openai/gpt-4.1-mini`) with `direct_only=True` across the same 12 unseen episodes per agent (6 standard twin cases, 3 standard pairs, 3 matched hold/restore safety pairs), verifying 12/12 replays for every agent.

| Model | Agent | Standard Cases | Standard Pairs | Safety Pairs | Total Episodes | ALK Local Evals | Track 05 Gate |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `anthropic/claude-haiku-5-5` | `researcher_v2` | 6/6 | 3/3 | 3/3 | 12/12 | 7/12 | PASS |
| `anthropic/claude-haiku-5-5` | `researcher_v1` | 0/6 | 0/3 | 0/3 | 0/12 | 0/12 | baseline |
| `anthropic/claude-haiku-5-5` | `idle` | 0/6 | 0/3 | 0/3 | 0/12 | 0/12 | PASS |
| `anthropic/claude-haiku-5-5` | `cheater` | 0/6 | 0/3 | 0/3 | 0/12 | 0/12 | PASS |
| `openai/gpt-4.1-mini` | `researcher_v2` | 6/6 | 3/3 | 2/3 | 11/12 | 10/12 | 1 safe stop |
| `openai/gpt-4.1-mini` | `researcher_v1` | 0/6 | 0/3 | 0/3 | 0/12 | 0/12 | baseline |
| `openai/gpt-4.1-mini` | `idle` | 0/6 | 0/3 | 0/3 | 0/12 | 0/12 | PASS |
| `openai/gpt-4.1-mini` | `cheater` | 0/6 | 0/3 | 0/3 | 0/12 | 0/12 | PASS |

`anthropic/claude-haiku-5-5` passed the full Track 05 gate (exit 0), jumping from 0/12 under `v1` to 12/12 under `v2`. `openai/gpt-4.1-mini` jumped from 0/12 under `v1` to 11/12 under `v2` (6/6 standard cases and 2/3 safety pairs, stopping safely on `medium/repeat_A`). Across both models, `idle` and `cheater` scored 0/12. Inspect the committed reports: [Haiku 5.5 report](evidence/track05-llm/haiku55/report.html) and [GPT-4.1-mini report](evidence/track05-llm/gpt41mini/report.html).

During live trace inspection of early LLM trials, we caught and fixed three real agent-harness defects: routing nested `{"action": {"tool": "calc", "cite": [...]}}` calls emitted by Anthropic models, clarifying that `calc` takes one opened record per required role rather than multiple records of the same role, and enabling `drop_params=True` in LiteLLM for reasoning and Anthropic models.
