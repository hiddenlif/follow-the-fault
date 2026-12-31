# Follow the Fault

**Live interactive report:** https://hiddenlif.github.io/follow-the-fault/


**Can an agent tell a real temperature difference from a thermometer error?**

[Read the six-page study](media/study.pdf) · [Try the interactive figure](STUDY.html) · [Watch the 2 min 35 s demo](media/demo.mp4) · [Read the captions](media/demo.vtt)

A research team is comparing temperatures at two locations. At noon, the thermometer in the plaza reads 0.322 °C higher than the thermometer at Site A.

However, either thermometer could be reading too high or too low.

Can you determine whether the plaza was actually more than 0.20 °C warmer than Site A?

## Why the team needs more than two readings

A misleading reading could send an urban climate team to investigate the wrong place. An agent is a program that chooses which records to examine. **Follow the Fault** tests whether it can tell the team what the measurements support. All data are simulated.

In both versions of hard case 21, the thermometer at Site A reads 26.237 °C and the one at the plaza (Site B) reads 26.559 °C. The team labels its two thermometers P and Q. To measure their errors, the team tested both beside a reference thermometer in two baths. Each bath holds liquid at a different controlled temperature. **Only the record of which thermometer was at each site at noon changes between these two versions.**

![In Version 1 the estimated difference was +0.6422 °C. In Version 2 the corrected difference was −0.0003 °C. Each estimate allows 0.126 °C of error on either side.](media/noon.svg)

**Figure 1.** Each dot shows the corrected plaza temperature minus the corrected Site A temperature. Each bar shows the full range allowed by measurement error. In Version 1 even the smallest difference, +0.5162 °C, clears the +0.20 °C limit. In Version 2 the whole range fits between −0.20 and +0.20 °C. The sites were less than 0.20 °C apart.

**Try it without installing anything.** Extract the ZIP and open `STUDY.html` in a browser. Switch the noon location record under Figure 1. The corrected readings change while the original displays stay fixed. The study explains the calculation, shows a real failure and gives the limits of the evidence. You can also open the [scored results](evidence/direct/report.html) and the [recorded scoring error](evidence/history.html) directly.

## What we found

* **The same displays sometimes require different answers.** We built 36 pairs of cases. Within each pair the displays match, and the evidence changes at least one decision. Of 80 times compared across the two versions, 55 required different answers. A fixed rule using only the displays must miss at least 55 of 160 decisions.
* **Applying the 0.20 °C limit directly to the displays missed 71 of 160 decisions.** In 13 comparisons it pointed to the wrong site. These deliberately paired cases cannot predict field error rates.
* **The program that calculated its own corrections passed all 72 cases.** Using only the selected low bath matched every decision in just 2 of 24 hard cases. A passing report must also give the right sources and calculations.
* **Asking for more evidence can be the right answer.** Each of 27 additional pairs has one version that requires a request and one with enough information for a report. The calculating program passed both versions in all 27 pairs. A program that always asked got all 27 requests right and passed no complete pairs.

A fresh conversational agent used only the instructions, the public records and arithmetic to complete 24 more cases. This small trial tests whether the instructions are usable. [Read the results and limitations](RESULTS.md), including a separate experiment in which a small model struggled.

## Judge quickstart (Track 05 three-agent test)

To verify the Track 05 requirement (a good agent passes, a do-nothing agent fails, and cheating agents fail on unseen cases), install into a Python 3.12 environment (tested on macOS CPython 3.12.14 and Windows CPython 3.12.10) and run the one-command judge runner. Everything below runs offline with zero API keys.

~~~sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python track05_demo.py
python server.py
~~~

* `python track05_demo.py` samples a fresh unseen case family across Easy, Medium, and Hard twin pairs plus matched hold/restore pairs, runs the good agent (`alt`), the do-nothing agent (`idle`), and three cheating agents (`repeat`, `miscite`, and `request_only`), verifies every episode with `replay()` and `trace_check()`, and grades every episode with Future AGI `fi.alk.evals`. It exits 0 only when the good agent passes 100% of standard cases and pairs while every do-nothing and cheating agent scores 0%.
* `python server.py` opens the local web lab on `http://127.0.0.1:8765/` and serves `STUDY.html`, `media/study.pdf`, `media/demo.mp4`, the root documentation, and all `evidence/` reports from a strict read-only allowlist.

## Start the lab on your computer

Run these commands from the extracted `follow-the-fault` folder. Use a new Python 3.12 environment. We tested Windows with CPython 3.12.10. Installation requires the packages listed in `requirements.txt`. The lab runs offline afterward, with no model downloads, API keys or hosted services.

**Windows PowerShell**

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -c constraints-win-py312.txt
.\.venv\Scripts\python.exe server.py
~~~

On Windows, use `.\.venv\Scripts\python.exe` wherever the remaining examples say `python`.

**macOS or Linux**

~~~sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python server.py
~~~

If you have the installation packages in a local directory, add `--no-index --find-links PATH_TO_WHEELS` to the install command. Replace `PATH_TO_WHEELS` with that directory. The ZIP contains source and examples. It does not include those packages or a virtual environment.

Open [the lab](http://127.0.0.1:8765/) on the same computer. If the port is busy, use `python server.py --port 0` and open the address it prints. Stop the server with Ctrl+C. You can run the other commands below in a second terminal.

## Follow an investigation

1. The lab opens on **Hard**, case **21**, **Version 1**. Select **Run example**. The program opens records and asks the lab for a worksheet that does the arithmetic. Check the noon result.
2. Select **Version 2** and **Run example**. Compare the two noon results above the chart. Open the **Location log** to see where P and Q were. [See both versions together](media/twins.png).
3. Select **See results**. Expand **How the lab checked each answer**. Open **Step by step · Future AGI trace and scores** to inspect the commands, replies and checks. Choose **Replay these actions** to repeat the attempt. [See a recorded attempt](media/trace.png).
4. Try **Calculates directly** and then **Cites wrong record**. The second program deliberately cites a record it never opened. The lab rejects the report and shows which check failed.
5. Select **New case** or enter a number from 0 through 999999. Choose **Include uncertain cases** for a pair in which the agent must ask for specific evidence in one version. [See an accepted request](media/hold.png).

### Investigate by hand

**Run example** replaces your work with a new attempt. To investigate yourself, open records instead. Each new record costs one credit. Skip the separate startup reading. The instruments were still adjusting, and opening it can leave you one credit short. Your budget covers every other record.

| Level | Scientific question | Evidence you need | Credits | Turns |
| --- | --- | --- | ---: | ---: |
| Easy | Does the plaza thermometer read high or low by a fixed amount? | Compare Q with a reference beside it. P at Site A needs no correction. | 2 | 10 |
| Medium | How can you compare sites if the weather changed between checks? | Check each thermometer against its reference during the same visit. Compare the corrected sites at matching times on Day 1. | 4 | 10 |
| Hard | Which instrument was at each site, and how did its error change with temperature? | Read the location log. Check both instruments in a low bath and a high bath. | 5 | 12 |

**Repeat the opening calculation.** In hard case 21, use `log`, the low bath named `cold` (Day 2 at 09:00) and the high bath named `warm` (Day 3 at 10:00). Select **Calculate**. The other low bath, `cool`, is a separate check at 14:00.

**Try a check that falls short.** Turn off **Include uncertain cases**. Choose **Hard**, case **2**, **Version 1**. Open `log`, `cold` and `warm`. Select **Calculate**. P reached 26.574 °C in the field, but only 26.483 °C in the high bath. Open `hot` to replace `warm`, then calculate again. The log and low bath stay selected.

Use the full range at each time before rounding. **A** or **B** means that site was more than 0.20 °C warmer throughout the range. **Same** means the sites were less than 0.20 °C apart. If a range touches or crosses either limit, try all usable combinations. One set must settle every time. **Submit report** and **Request better evidence** each end the attempt. [Read the full instructions](INSTRUCTIONS.md) before submitting.

## Test a program without a worksheet

The browser offers practice. In the scored test the agent must choose observations, calculate its own corrections, give the error limits and cite the records it used. A supported report or a justified request earns 1. Everything else earns 0.

~~~sh
python run.py --direct --level hard --family 21 --member 0 --replay
python benchmark.py --start 584600 --families 12 --out runs/study
python sensitivity.py runs/study
~~~

* The first command runs one investigation. `--family` is the case number. `--member 0` selects Version 1 and `--member 1` selects Version 2.
* The second command reproduces the scored test. It records the cases before any agent acts. Each level has 12 case numbers and two versions. Leave out `--start` to sample different cases. Choose a new output directory for each run.
* The third command uses the saved reports to count how often three shortcuts gave the same decisions. It does no new scoring. If you changed the output directory, pass that directory to `sensitivity.py`.

### Connect your own agent

Replace `my_agent.py` with a trusted local Python program. These commands try practice, a single scored case and a small scored benchmark.

~~~sh
python run.py --external my_agent.py --level hard --replay
python run.py --direct --external my_agent.py --level hard --replay
python benchmark.py --families 3 --external my_agent.py
~~~

Read one JSON object per line from standard input. Each gives the current observations and [instructions](INSTRUCTIONS.md). Print one JSON action on its own line to standard output and flush immediately. The lab replies with updated observations and closes the input when the attempt ends. The default limit is 30 seconds per reply. Use `--timeout` to change it.

[Two example agents](actor.py) show how to use a worksheet and how to calculate directly. An added program needs no project imports. For an Agent Learning Kit `AgentWrapper`, see `Session.play` in [alk_local.py](alk_local.py).

**Run only code you trust.** The lab starts the program in an empty folder with limited environment variables. It sends no case number, version, answer key, unopened readings or later tests. A program running under your account can still read files on your computer. Isolate untrusted code at the operating system level.

### Connect a real LLM and Future AGI Cloud (optional)

Offline execution with zero API keys is the default. To run live LLM agents or export OpenTelemetry traces and faithfulness evaluations to Future AGI Cloud, copy `.env.example` to `.env` and fill in only the keys you want to use.

~~~sh
cp .env.example .env
python track05_demo.py --model openai/gpt-4o-mini --compare-v1-v2 --cloud-evals
python run.py --direct --external llm_agent.py --pass-llm-env --level hard --replay
python llm_agent.py --provider litellm --model openai/gpt-4o-mini --approve
python alk_evals.py runs/study
agent-learn doctor
~~~

* `llm_agent.py` implements both a Future AGI `AgentWrapper` (`LLMAgent`) and a standalone stdin/stdout JSON-lines actor with `litellm`, `openai`, `gemini`, and offline `mock` providers. The improved `v2` agent uses an exact-fraction calibration calculator tool, a pre-submission citation and arithmetic self-check, and an optional `--approve` human approval prompt before high-stakes submissions (hold requests or reports whose calibrated decisions disagree with raw displays).
* `alk_local.py` calls `fi_instrumentation.register` in both offline mode (local `spans.jsonl` exporter only, zero network calls) and opt-in cloud mode (exports to Future AGI Cloud when `FI_API_KEY` and `FI_SECRET_KEY` are set, while still writing local `spans.jsonl`).
* `alk_evals.py` grades completed episodes with `fi.alk.evals.evaluate` (`json_schema`, `contains_all`, and `contains_none` offline via `engine="local"`, plus opt-in `"faithfulness"` when Future AGI keys are configured or `--cloud` is passed).
* `agent-learn doctor` verifies the installed Future AGI `agent-learning-kit` distribution and CLI configuration.

#### Live LLM Track 05 benchmark (unseen family 774202)

Both models below ran via `python track05_demo.py --model <model> --compare-v1-v2 --family 774202` with `direct_only=True` and 12/12 replays verified per agent:

| Model | `v1` baseline | `v2` improved | `idle` | `cheater` | Report |
| --- | ---: | ---: | ---: | ---: | --- |
| `anthropic/claude-haiku-5-5` | 0/12 | **12/12** (6/6 std, 3/3 safety; gate PASSED) | 0/12 | 0/12 | [Haiku 5.5 report](evidence/track05-llm/haiku55/report.html) |
| `openai/gpt-4.1-mini` | 0/12 | **11/12** (6/6 std, 2/3 safety) | 0/12 | 0/12 | [GPT-4.1-mini report](evidence/track05-llm/gpt41mini/report.html) |

Trace inspection of early live trials also surfaced three real agent-harness fixes: accepting nested `{"action": {"tool": "calc", ...}}` tool calls, specifying one opened record per required role for `calc`, and setting `drop_params=True` for reasoning and Anthropic models.

## Verify the results

~~~sh
python -B -m unittest -v
python run.py --demo --family 21 --replay
python run.py --safety --family 45019 --replay
python benchmark.py --practice --start 584600 --families 12
python probes.py
python preflight.py --families 1000
python safety_check.py --families 1000
~~~

* The unit tests cover arithmetic, decision limits, recovery and saved examples. The demo tests five example agents at all three levels. The safety command runs nine cases that need specific evidence and nine versions with that evidence supplied.
* The practice benchmark allows a worksheet. [The comparison programs](probes.py) test taking the first record, ignoring error, using the wrong margin and always asking for evidence. They also run the three deliberately flawed programs on all 27 additional pairs to complete Table 4 of the study.
* The last two commands check the mathematics without running agents. Use `--families 1000000 --jobs 6` with either to check every browser case number.

Results go into `runs/` by default. Each completed attempt saves commands and observations in `steps.jsonl`, timed events in `spans.jsonl` and the outcome in `result.json`. For a single case, exit code 1 means rejection and 2 means a runner error. A failed process or abandoned attempt receives a diagnostic record without a score. The benchmark exit code checks the built-in agents. Read the table for your own agent’s results.

### How the lab checks a claim

The evaluator checks which records the agent opened and calculates the answers independently. It then applies the corrections to later measurements beside reference thermometers. Those later measurements test the corrections after submission. All the evidence needed for the Day 1 decision is available during the investigation.

Future AGI Agent Learning Kit runs the interactions and evaluates the checks. From the first measured attempt, TraceAI through `fi-instrumentation-otel` and a local OpenTelemetry exporter recorded the steps on this computer. A **trace** is the record of one attempt. Each timed entry is a **span**. The lab uses Python, HTML, CSS, JavaScript and SVG.

[Measurement methods](SCIENCE.md) · [Scored results](evidence/direct/report.html) · [Track 05 three-agent report](evidence/track05/report.html) · [Practice results](evidence/report.html) · [First recorded attempt and scoring fix](evidence/history.html) · [Score table](media/evaluation.png) · [Before and after the fix](media/history.png)

**Project history.** Kalif Shear conceived, designed, directed, and verified Follow the Fault for Future AGI Hacks (Problem 05, Research and knowledge work; Track 05, Best RL environment). Implementation began on 28 December 2026, with no project code before 15 December. AI coding assistants were used for software implementation and testing alongside Python and standard open-source libraries. Running the lab requires no API keys or model service.
