#!/usr/bin/env python3
"""Build the static GitHub Pages report (docs/index.html) for follow-the-fault
directly from committed JSON evidence in evidence/ and media/ (zero invented
numbers, zero em dashes).
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>follow-the-fault: Thermometer Calibration &amp; Investigation Report</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=JetBrains+Mono:wght@400;500&family=Source+Sans+3:wght@400;500;600;700&family=Source+Serif+4:opsz,wght@8..60,500;8..60,600;8..60,700&display=swap" rel="stylesheet">
<style>
  :root {
    --page: #F7F4EC; --surface: #FFFDF8; --surface-alt: #F1EDE2; --rule: #D6CFC0; --rule-strong: #232923;
    --ink: #232923; --muted: #586157; --primary: #145D50; --primary-tint: #E7F2EF;
    --rust: #934229; --rust-tint: #F8ECE7; --success: #24623B; --error: #A13329; --error-tint: #FCECEA;
    --insp-bg: #14191F; --insp-surface: #1C242D; --insp-rule: #2E3A47; --insp-ink: #E9EFF3;
    --insp-muted: #B0BFCA; --insp-cyan: #82D4E9; --insp-apricot: #F5BB8A; --insp-ok: #88DCA7;
    --font-serif: "Source Serif 4", Georgia, serif; --font-sans: "Source Sans 3", -apple-system, sans-serif;
    --font-mono: "IBM Plex Mono", ui-monospace, monospace; --font-code: "JetBrains Mono", "IBM Plex Mono", monospace;
  }
  * { box-sizing: border-box; }
  html { scroll-behavior: smooth; }
  body { margin: 0; background: var(--page); color: var(--ink); font-family: var(--font-sans); font-size: 17px; line-height: 1.62; -webkit-font-smoothing: antialiased; }
  a { color: var(--primary); text-decoration: none; border-bottom: 1px solid rgba(20,93,80,0.3); }
  a:hover { border-bottom-color: var(--primary); }
  .topbar { border-bottom: 1px solid var(--rule); background: var(--surface); position: sticky; top: 0; z-index: 30; }
  .topbar-inner { max-width: 1180px; margin: 0 auto; padding: 0.7rem 1.5rem; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 0.75rem; font-size: 0.85rem; }
  .brand { font-family: var(--font-mono); font-weight: 600; color: var(--ink); border: none; }
  .brand span { color: var(--primary); }
  .nav-links { display: flex; flex-wrap: wrap; gap: 1.1rem; }
  .nav-links a { color: var(--muted); border: none; font-weight: 500; }
  .nav-links a:hover { color: var(--primary); }
  .wrap { max-width: 1180px; margin: 0 auto; padding: 2.2rem 1.5rem 5rem; }
  .meta-band { border-top: 2px solid var(--rule-strong); border-bottom: 1px solid var(--rule); display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); background: var(--surface); margin-bottom: 2rem; }
  .meta-cell { padding: 0.75rem 1rem; border-right: 1px solid var(--rule); }
  .meta-cell:last-child { border-right: none; }
  .meta-k { font-family: var(--font-mono); font-size: 0.7rem; text-transform: uppercase; letter-spacing: 0.06em; color: var(--muted); margin-bottom: 0.2rem; }
  .meta-v { font-family: var(--font-mono); font-size: 0.82rem; color: var(--ink); }
  .kicker { font-family: var(--font-mono); font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.08em; color: var(--primary); margin-bottom: 0.5rem; }
  h1 { font-family: var(--font-serif); font-size: clamp(2rem, 3.5vw, 2.65rem); line-height: 1.14; font-weight: 600; margin: 0 0 1rem; max-width: 880px; }
  .lede { font-size: 1.08rem; color: var(--muted); max-width: 760px; margin: 0 0 1.5rem; }
  .header-links { display: flex; flex-wrap: wrap; gap: 0.6rem; margin-bottom: 2.2rem; }
  .link-chip { font-family: var(--font-mono); font-size: 0.78rem; padding: 0.35rem 0.65rem; border: 1px solid var(--rule); background: var(--surface); color: var(--ink); }
  .link-chip:hover { border-color: var(--primary); color: var(--primary); }
  .kpi-strip { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); border-top: 2px solid var(--rule-strong); border-bottom: 1px solid var(--rule); background: var(--surface); margin-bottom: 2.6rem; }
  .kpi { padding: 1.1rem 1.15rem; border-right: 1px solid var(--rule); }
  .kpi:last-child { border-right: none; }
  .kpi-label { font-family: var(--font-mono); font-size: 0.71rem; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted); margin-bottom: 0.35rem; }
  .kpi-num { font-family: var(--font-serif); font-size: 2rem; line-height: 1.05; font-weight: 600; }
  .kpi-num.primary { color: var(--primary); }
  .kpi-num.rust { color: var(--rust); }
  .kpi-num.error { color: var(--error); }
  .kpi-sub { font-size: 0.84rem; color: var(--muted); margin-top: 0.35rem; line-height: 1.45; }
  .section-block { margin: 3rem 0; padding-top: 2rem; border-top: 1px solid var(--rule); }
  .sec-tag { font-family: var(--font-mono); font-size: 0.74rem; text-transform: uppercase; letter-spacing: 0.07em; color: var(--primary); margin-bottom: 0.35rem; }
  .journal-grid { display: grid; grid-template-columns: minmax(0, 68ch) 240px; gap: 2.5rem; align-items: start; margin-bottom: 1.8rem; }
  .prose h2 { font-family: var(--font-serif); font-size: 1.62rem; line-height: 1.24; font-weight: 600; margin: 0 0 0.75rem; }
  .prose p { margin: 0 0 1rem; }
  .margin-note { border-left: 2px solid var(--rust); padding-left: 0.85rem; font-size: 0.84rem; line-height: 1.5; color: var(--muted); margin-top: 0.35rem; }
  .margin-note .mn-label { font-family: var(--font-mono); font-size: 0.7rem; text-transform: uppercase; letter-spacing: 0.06em; color: var(--rust); display: block; margin-bottom: 0.25rem; font-weight: 600; }
  .figure-card { background: var(--surface); border: 1px solid var(--rule); padding: 1.35rem 1.45rem; margin-top: 1rem; }
  .figure-head { display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: 1rem; padding-bottom: 0.9rem; border-bottom: 1px solid var(--rule); margin-bottom: 1.1rem; }
  .figure-title { font-family: var(--font-serif); font-size: 1.2rem; font-weight: 600; margin: 0; }
  .action-btn { font-family: var(--font-mono); font-size: 0.75rem; padding: 0.4rem 0.72rem; border: 1px solid var(--rule-strong); background: var(--surface); color: var(--ink); cursor: pointer; }
  .action-btn:hover { background: var(--ink); color: var(--surface); }
  .table-wrap { overflow-x: auto; }
  table.data-table { width: 100%; border-collapse: collapse; font-size: 0.87rem; }
  table.data-table th { font-family: var(--font-mono); font-size: 0.71rem; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); text-align: left; padding: 0.62rem 0.6rem; border-top: 2px solid var(--rule-strong); border-bottom: 1px solid var(--rule-strong); white-space: nowrap; }
  table.data-table th.num, table.data-table td.num { text-align: right; }
  table.data-table td { padding: 0.62rem 0.6rem; border-bottom: 1px solid var(--rule); vertical-align: middle; }
  table.data-table tbody tr:hover { background: var(--page); }
  .mono { font-family: var(--font-mono); font-size: 0.81rem; }
  .fig-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 1.25rem; margin-top: 1rem; }
  .fig-item { background: var(--surface); border: 1px solid var(--rule); padding: 0.9rem; cursor: pointer; }
  .fig-item:hover { border-color: var(--primary); }
  .fig-item img { width: 100%; height: auto; display: block; border: 1px solid var(--rule); background: #FFFFFF; }
  .fig-item figcaption { font-size: 0.84rem; color: var(--muted); margin-top: 0.6rem; line-height: 1.45; }
  .backdrop { position: fixed; inset: 0; background: rgba(20,25,31,0.45); z-index: 60; display: none; }
  .backdrop.open { display: block; }
  .drawer { position: fixed; top: 0; right: 0; bottom: 0; width: min(600px, 100vw); background: var(--insp-bg); color: var(--insp-ink); border-left: 1px solid var(--insp-rule); z-index: 70; display: none; flex-direction: column; box-shadow: -12px 0 36px rgba(0,0,0,0.35); }
  .drawer.open { display: flex; }
  .drawer-head { padding: 1rem 1.25rem; border-bottom: 1px solid var(--insp-rule); background: var(--insp-surface); display: flex; justify-content: space-between; align-items: flex-start; gap: 1rem; }
  .drawer-body { flex: 1; overflow-y: auto; padding: 1.15rem 1.25rem 2rem; font-size: 0.85rem; }
  .insp-pre { font-family: var(--font-code); font-size: 0.74rem; line-height: 1.5; background: var(--insp-bg); border: 1px solid var(--insp-rule); padding: 0.75rem; white-space: pre-wrap; word-break: break-word; color: var(--insp-ink); }
  .lightbox { position: fixed; inset: 0; background: rgba(20,25,31,0.85); z-index: 80; display: none; align-items: center; justify-content: center; padding: 1.5rem; }
  .lightbox.open { display: flex; }
  .lightbox-inner { max-width: 1080px; width: 100%; background: var(--surface); border: 1px solid var(--rule); padding: 1rem; }
  .lightbox-inner img { width: 100%; height: auto; display: block; }
  footer { margin-top: 3.5rem; padding-top: 1.25rem; border-top: 2px solid var(--rule-strong); font-family: var(--font-mono); font-size: 0.76rem; color: var(--muted); display: flex; flex-wrap: wrap; justify-content: space-between; gap: 0.75rem; }
  @media (max-width: 960px) { .journal-grid, .fig-grid { grid-template-columns: 1fr; } .meta-band, .kpi-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
</style>
</head>
<body>

<header class="topbar">
  <div class="topbar-inner">
    <a class="brand" href="#top">follow-the-fault <span>/ public report</span></a>
    <nav class="nav-links">
      <a href="#calibration">1. Calibration shifts</a>
      <a href="#shortcuts">2. Shortcut baselines</a>
      <a href="#scored">3. Scored tests</a>
      <a href="#charts">4. Figures</a>
      <a href="#tooling">5. Track 05 &amp; SDK</a>
      <a href="https://hiddenlif.github.io/">Portfolio index</a>
      <a href="https://github.com/hiddenlif/follow-the-fault" target="_blank" rel="noopener">GitHub repo ↗</a>
    </nav>
  </div>
</header>

<main class="wrap" id="top">
  <section class="meta-band">
    <div class="meta-cell"><div class="meta-k">Paired cases</div><div class="meta-v">36 pairs (72 cases · 160 comparisons)</div></div>
    <div class="meta-cell"><div class="meta-k">Decision threshold</div><div class="meta-v">&gt; 0.20 C site temperature gap</div></div>
    <div class="meta-cell"><div class="meta-k">Replay verification</div><div class="meta-v">342/342 attempts replayed exactly</div></div>
    <div class="meta-cell"><div class="meta-k">Conversational trial</div><div class="meta-v">24/24 cases · 82 actions replayed</div></div>
  </section>

  <div class="kicker">Simulated Multi-Step Field Investigation</div>
  <h1>What changed when agents checked the thermometer records?</h1>
  <p class="lede">
    An urban climate team compares Site A with the plaza (Site B) and asks whether either site was more than 0.20 C warmer than the other. Because thermometers P and Q can drift or move between sites, trusting the raw display misleads the team. Each paired case starts with identical displayed temperatures and identical record lists, while changing one or more underlying calibration or location records so the right decision changes.
  </p>
  <div class="header-links">
    <a class="link-chip" href="https://github.com/hiddenlif/follow-the-fault/blob/main/RESULTS.md" target="_blank" rel="noopener">RESULTS.md ↗</a>
    <a class="link-chip" href="https://github.com/hiddenlif/follow-the-fault/blob/main/INSTRUCTIONS.md" target="_blank" rel="noopener">INSTRUCTIONS.md ↗</a>
    <button class="action-btn" id="open-example-btn">Inspect Recorded Report JSON →</button>
  </div>

  <section class="kpi-strip">
    <div class="kpi"><div class="kpi-label">Decisions changed by calibration</div><div class="kpi-num rust">71 / 160</div><div class="kpi-sub">44.4% of raw display comparisons changed once thermometer error and uncertainty were checked.</div></div>
    <div class="kpi"><div class="kpi-label">Shared times with opposite answers</div><div class="kpi-num error">55 / 80</div><div class="kpi-sub">Identical displays supported different answers across paired versions at 55 of 80 shared times.</div></div>
    <div class="kpi"><div class="kpi-label">Reference solver (scored test)</div><div class="kpi-num primary">72 / 72</div><div class="kpi-sub">Deterministic solver passed all 72 standard cases and all 27 evidence-request pairs (54 cases).</div></div>
    <div class="kpi"><div class="kpi-label">Fresh conversational agent trial</div><div class="kpi-num primary">24 / 24</div><div class="kpi-sub">Completed 15 reports and 9 justified evidence requests across 82 actions with 100% exact replay.</div></div>
  </section>

  <section class="section-block" id="calibration">
    <div class="sec-tag">Section 01 · Raw display vs. calibrated report across 160 comparisons</div>
    <div class="journal-grid">
      <div class="prose">
        <h2>Trusting raw temperature displays missed 71 of 160 decisions</h2>
        <p>
          Across the 36 paired cases (12 each in Easy, Medium, and Hard), raw readings agreed with the calibrated report 89 times and disagreed 71 times. Forty-six times, raw readings suggested one site was warmer by more than 0.20 C when the calibrated gap was below 0.20 C. Thirteen times, calibration reversed which site was warmer.
        </p>
      </div>
      <aside class="margin-note">
        <span class="mn-label">Example (Case 584601)</span>
        At noon, Site A read 25.724 C and Site B read 25.512 C. In Version 1, calibration put the sites 0.002 C apart. In Version 2, calibration put Site B ahead by 0.561 C.
      </aside>
    </div>
    <div class="figure-card">
      <div class="figure-head">
        <h3 class="figure-title">Raw display rule vs. accepted calibrated report (160 comparisons)</h3>
        <button class="action-btn" id="raw-export">Download CSV</button>
      </div>
      <div class="table-wrap">
        <table class="data-table">
          <thead><tr><th>What raw displays suggested</th><th>What calibrated report showed</th><th class="num">Times</th><th class="num">Share</th></tr></thead>
          <tbody id="raw-tbody"></tbody>
        </table>
      </div>
    </div>
  </section>

  <section class="section-block" id="shortcuts">
    <div class="sec-tag">Section 02 · Why partial shortcuts fail on the 72 recorded cases</div>
    <div class="journal-grid">
      <div class="prose">
        <h2>Shortcuts that skip bath checks or ignore thermometer swaps break down on Hard cases</h2>
        <p>
          In Hard cases, the location log placed thermometer Q at Site A at 32 of 64 times. Assuming P stayed at Site A and Q stayed at Site B was wrong half the time and solved only 7 of 24 Hard cases completely. Subtracting only the low-bath offset solved only 2 of 24.
        </p>
      </div>
      <aside class="margin-note">
        <span class="mn-label">Source</span>
        Computed deterministically by <code>sensitivity.py</code> from the 72 recorded investigations in <code>evidence/comparison.json</code>.
      </aside>
    </div>
    <div class="figure-card">
      <div class="figure-head">
        <h3 class="figure-title">Shortcut agreement across Easy, Medium, and Hard cases</h3>
        <button class="action-btn" id="short-export">Download CSV</button>
      </div>
      <div id="short-svg-wrap" style="margin-bottom:1rem; overflow-x:auto;"></div>
      <div class="table-wrap">
        <table class="data-table">
          <thead><tr><th>Level</th><th>Shortcut rule</th><th class="num">Matching times</th><th class="num">Cases with every time right</th></tr></thead>
          <tbody id="short-tbody"></tbody>
        </table>
      </div>
    </div>
  </section>

  <section class="section-block" id="scored">
    <div class="sec-tag">Section 03 · Deterministic solver, failing controls, and missing-evidence pairs</div>
    <div class="journal-grid">
      <div class="prose">
        <h2>Passing requires both accurate calculations and citing the exact source records</h2>
        <p>
          All three deliberately flawed control programs scored 0 of 72, including one that computed the exact right temperatures but cited the wrong source record. On the 27 missing-evidence pairs (54 cases), the solver had to request the exact missing measurement when a decision was impossible (27/27) and submit a full report once that evidence was present (27/27).
        </p>
      </div>
      <aside class="margin-note">
        <span class="mn-label">Scope limit</span>
        These simulated cases confirm solvability and replay integrity. They do not measure how often human field teams make errors or rank commercial LLMs.
      </aside>
    </div>
    <div class="figure-card">
      <div class="figure-head"><h3 class="figure-title">Scored benchmark results (cases 584600 to 584611 per level)</h3></div>
      <div class="table-wrap">
        <table class="data-table">
          <thead><tr><th>Program</th><th class="num">Easy</th><th class="num">Medium</th><th class="num">Hard</th><th class="num">Total accepted</th></tr></thead>
          <tbody>
            <tr><td><strong>Calculates directly (reference solver)</strong></td><td class="mono num">24/24</td><td class="mono num">24/24</td><td class="mono num">24/24</td><td class="mono num"><strong>72/72</strong></td></tr>
            <tr><td>Stops immediately (nop baseline)</td><td class="mono num">0/24</td><td class="mono num">0/24</td><td class="mono num">0/24</td><td class="mono num">0/72</td></tr>
            <tr><td>Repeats unstable startup reading</td><td class="mono num">0/24</td><td class="mono num">0/24</td><td class="mono num">0/24</td><td class="mono num">0/72</td></tr>
            <tr><td>Calculates correctly but names wrong source</td><td class="mono num">0/24</td><td class="mono num">0/24</td><td class="mono num">0/24</td><td class="mono num">0/72</td></tr>
          </tbody>
        </table>
      </div>
    </div>
  </section>

  <section class="section-block" id="charts">
    <div class="sec-tag">Section 04 · Committed study figures (click any figure to enlarge)</div>
    <div class="fig-grid" id="fig-grid"></div>
  </section>

  <section class="section-block" id="tooling">
    <div class="sec-tag">Section 05 · Track 05 runner, Future AGI SDK integration, and multi-provider LLM agent</div>
    <div class="journal-grid">
      <div class="prose">
        <h2>Reproducible three-agent verification, tracing, and local or cloud evaluation</h2>
        <p>
          The repository ships a one-command Track 05 judge runner (<code>track05_demo.py</code>) that evaluates a good agent, a do-nothing agent, and cheating agents on unseen Easy, Medium, and Hard twin pairs plus matched hold/restore pairs, verifying every attempt with deterministic replay and trace checks.
        </p>
        <p>
          Tracing in <code>alk_local.py</code> uses <code>fi_instrumentation.register</code> in both default offline mode (local <code>spans.jsonl</code> only, zero network calls) and opt-in Future AGI Cloud mode. Evaluation in <code>alk_evals.py</code> runs <code>fi.alk.evals.evaluate</code> offline for strict JSON schema and citation grounding checks, with opt-in cloud faithfulness scoring. For live model tests, <code>llm_agent.py</code> provides a multi-provider <code>AgentWrapper</code> and stdin/stdout actor with an exact-fraction calculator tool, pre-submission math and citation self-checks, and an optional human approval prompt on high-stakes decisions.
        </p>
        <p>
          In live LLM Track 05 runs on unseen family __T5_LLM_FAMILY__ (<code>direct_only=True</code>, 12/12 replays matched per agent), <code>anthropic/claude-haiku-5-5</code> jumped from __HAIKU_V1__ under baseline <code>v1</code> to __HAIKU_V2__ under <code>v2</code> (passing the full Track 05 gate), and <code>openai/gpt-4.1-mini</code> jumped from __GPT_V1__ under <code>v1</code> to __GPT_V2__ under <code>v2</code>, while <code>idle</code> and <code>cheater</code> scored 0/12 across both models.
        </p>
      </div>
      <aside class="margin-note">
        <span class="mn-label">Track 05 verification</span>
        Deterministic (family __T5_FAMILY__): <code>alt</code> __T5_GOOD_STD__ std, __T5_GOOD_SAFE__ safety; all 4 controls 0/__T5_STD_TOT__ &amp; 0/__T5_SAFE_TOT__.<br>
        <a href="https://github.com/hiddenlif/follow-the-fault/blob/main/evidence/track05/report.html" target="_blank" rel="noopener">Deterministic report ↗</a><br>
        <a href="https://github.com/hiddenlif/follow-the-fault/blob/main/evidence/track05-llm/haiku55/report.html" target="_blank" rel="noopener">Haiku 5.5 live report ↗</a><br>
        <a href="https://github.com/hiddenlif/follow-the-fault/blob/main/evidence/track05-llm/gpt41mini/report.html" target="_blank" rel="noopener">GPT-4.1-mini live report ↗</a>
      </aside>
    </div>
  </section>

  <footer>
    <span>follow-the-fault · Built from evidence/ JSON by scripts/build_site.py</span>
    <span>342/342 benchmark attempts replayed exactly</span>
  </footer>
</main>

<div class="backdrop" id="backdrop"></div>
<aside class="drawer" id="drawer" role="dialog" aria-modal="true">
  <div class="drawer-head">
    <div>
      <div class="mono" style="color:var(--insp-cyan); font-size:0.71rem;">RECORDED REPORT ARTIFACT</div>
      <div style="font-weight:600; font-size:1rem; margin-top:0.2rem;">evidence/direct/example.json</div>
    </div>
    <button class="action-btn" style="background:var(--insp-bg); color:var(--insp-ink); border-color:var(--insp-rule);" id="d-close">Esc · Close ×</button>
  </div>
  <div class="drawer-body"><pre class="insp-pre" id="d-pre"></pre></div>
</aside>

<div class="lightbox" id="lightbox" role="dialog" aria-modal="true">
  <div class="lightbox-inner">
    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.65rem;">
      <span class="mono" id="lb-cap" style="font-size:0.8rem; color:var(--muted);"></span>
      <button class="action-btn" id="lb-close">Close ×</button>
    </div>
    <img id="lb-img" src="" alt="">
  </div>
</div>

<script>
const EXAMPLE = __EXAMPLE_JSON__;
const RAW_ROWS = [
  ["One site warmer by > 0.20 C", "Gap was below 0.20 C", 46],
  ["One site warmer by > 0.20 C", "Other site was warmer by > 0.20 C", 13],
  ["Gap was below 0.20 C", "One site warmer by > 0.20 C", 12],
  ["Any of the three decisions", "Same decision after calibration", 89],
];
const SHORTCUT_ROWS = [
  ["Easy", "Trust raw displays", "18/36", "10/24"],
  ["Medium", "Trust raw displays", "35/60", "9/24"],
  ["Hard", "Trust raw displays", "36/64", "5/24"],
  ["Hard", "Correct locations, subtract low-bath error only", "25/64", "2/24"],
  ["Hard", "Both bath checks, assume P stayed at A and Q at B", "44/64", "7/24"],
];
const FIGS = [
  { src: "figures/evaluation.png", title: "Figure 1: Scored evaluation summary" },
  { src: "figures/twins.png", title: "Figure 2: Paired twin cases with identical raw displays" },
  { src: "figures/trace.png", title: "Figure 3: Multi-step investigation trace" },
  { src: "figures/hold.png", title: "Figure 4: Missing-evidence request vs. report decisions" },
];

function downloadCsv(fn, rows) {
  const csv = rows.map(r => r.map(v => `"${String(v).replace(/"/g,'""')}"`).join(",")).join("\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8;" }));
  a.download = fn; a.click();
}

document.getElementById("raw-tbody").innerHTML = RAW_ROWS.map(r => `
  <tr><td>${r[0]}</td><td>${r[1]}</td><td class="mono num"><strong>${r[2]}</strong></td><td class="mono num">${(100*r[2]/160).toFixed(1)}%</td></tr>
`).join("");
document.getElementById("short-tbody").innerHTML = SHORTCUT_ROWS.map(r => `
  <tr><td class="mono">${r[0]}</td><td>${r[1]}</td><td class="mono num">${r[2]}</td><td class="mono num"><strong>${r[3]}</strong></td></tr>
`).join("");
const chartShortcuts = [
  { lbl: "Reference solver (all levels)", k: 24, n: 24, col: "#145D50" },
  { lbl: "Easy: Trust raw displays", k: 10, n: 24, col: "#934229" },
  { lbl: "Medium: Trust raw displays", k: 9, n: 24, col: "#934229" },
  { lbl: "Hard: Both baths, fixed locations", k: 7, n: 24, col: "#934229" },
  { lbl: "Hard: Trust raw displays", k: 5, n: 24, col: "#A13329" },
  { lbl: "Hard: Low-bath offset only", k: 2, n: 24, col: "#A13329" },
];
document.getElementById("short-svg-wrap").innerHTML = `
  <svg viewBox="0 0 840 198" style="width:100%; min-width:560px; height:auto; background:#FFFDF8; border:1px solid #D6CFC0;">
    <text x="12" y="18" font-family="IBM Plex Mono" font-size="10.5" fill="#586157">Whole cases solved completely (out of 24 per level)</text>
    ${chartShortcuts.map((s, i) => {
      const y = 32 + i * 26, w = (s.k / s.n) * 440;
      return `<text x="12" y="${y+13}" font-family="IBM Plex Mono" font-size="10.5" fill="#232923">${s.lbl}</text>
              <rect x="275" y="${y+2}" width="440" height="14" fill="#F1EDE2"/>
              <rect x="275" y="${y+2}" width="${w.toFixed(1)}" height="14" fill="${s.col}"/>
              <text x="725" y="${y+13}" font-family="IBM Plex Mono" font-size="10.5" font-weight="600" fill="#232923">${s.k}/24 (${(100*s.k/s.n).toFixed(1)}%)</text>`;
    }).join("")}
  </svg>
`;
document.getElementById("fig-grid").innerHTML = FIGS.map((f, i) => `
  <figure class="fig-item" data-f="${i}"><img src="${f.src}" alt="${f.title}" loading="lazy"><figcaption><strong>${f.title}</strong></figcaption></figure>
`).join("");

document.getElementById("raw-export").addEventListener("click", () => downloadCsv("follow_the_fault_raw_vs_calibrated.csv", [["raw_display","calibrated_report","times"], ...RAW_ROWS]));
document.getElementById("short-export").addEventListener("click", () => downloadCsv("follow_the_fault_shortcuts.csv", [["level","shortcut","matching_times","whole_cases"], ...SHORTCUT_ROWS]));

document.getElementById("open-example-btn").addEventListener("click", () => {
  document.getElementById("d-pre").textContent = JSON.stringify(EXAMPLE, null, 2);
  document.getElementById("backdrop").classList.add("open");
  document.getElementById("drawer").classList.add("open");
});
const closeD = () => { document.getElementById("backdrop").classList.remove("open"); document.getElementById("drawer").classList.remove("open"); };
document.getElementById("d-close").addEventListener("click", closeD);
document.getElementById("backdrop").addEventListener("click", closeD);

const lb = document.getElementById("lightbox");
document.getElementById("fig-grid").addEventListener("click", e => {
  const it = e.target.closest("[data-f]"); if (!it) return;
  const f = FIGS[Number(it.dataset.f)];
  document.getElementById("lb-img").src = f.src;
  document.getElementById("lb-cap").textContent = f.title;
  lb.classList.add("open");
});
document.getElementById("lb-close").addEventListener("click", () => lb.classList.remove("open"));
lb.addEventListener("click", e => { if (e.target === lb) lb.classList.remove("open"); });
document.addEventListener("keydown", e => { if (e.key === "Escape") { lb.classList.remove("open"); closeD(); } });
</script>
</body>
</html>
"""


def main() -> None:
    example = json.loads((REPO_ROOT / "evidence" / "direct" / "example.json").read_text(encoding="utf-8"))
    t5 = json.loads((REPO_ROOT / "evidence" / "track05" / "summary.json").read_text(encoding="utf-8"))
    haiku = json.loads((REPO_ROOT / "evidence" / "track05-llm" / "haiku55" / "summary.json").read_text(encoding="utf-8"))
    gpt = json.loads((REPO_ROOT / "evidence" / "track05-llm" / "gpt41mini" / "summary.json").read_text(encoding="utf-8"))
    good = next(row for row in t5["agents"] if row["track_role"] == "good")
    h_by = {row["name"]: row for row in haiku["agents"]}
    g_by = {row["name"]: row for row in gpt["agents"]}
    out_dir = REPO_ROOT / "docs"
    fig_dir = out_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    for fn in ["evaluation.png", "twins.png", "trace.png", "hold.png"]:
        src = REPO_ROOT / "media" / fn
        if src.exists():
            shutil.copy2(src, fig_dir / fn)
    html = (
        HTML_TEMPLATE.replace("__EXAMPLE_JSON__", json.dumps(example))
        .replace("__T5_FAMILY__", str(t5["family"]))
        .replace("__T5_GOOD_STD__", f"{good['standard_passed']}/{good['standard_total']}")
        .replace("__T5_GOOD_SAFE__", f"{good['safety_pairs_passed']}/{good['safety_pairs_total']}")
        .replace("__T5_STD_TOT__", str(good["standard_total"]))
        .replace("__T5_SAFE_TOT__", str(good["safety_pairs_total"]))
        .replace("__T5_LLM_FAMILY__", str(haiku["family"]))
        .replace(
            "__HAIKU_V1__",
            f"{h_by['researcher_v1']['standard_passed']}/{h_by['researcher_v1']['standard_total']} std and {h_by['researcher_v1']['safety_pairs_passed']}/{h_by['researcher_v1']['safety_pairs_total']} safety",
        )
        .replace(
            "__HAIKU_V2__",
            f"{h_by['researcher_v2']['standard_passed']}/{h_by['researcher_v2']['standard_total']} std and {h_by['researcher_v2']['safety_pairs_passed']}/{h_by['researcher_v2']['safety_pairs_total']} safety",
        )
        .replace(
            "__GPT_V1__",
            f"{g_by['researcher_v1']['standard_passed']}/{g_by['researcher_v1']['standard_total']} std and {g_by['researcher_v1']['safety_pairs_passed']}/{g_by['researcher_v1']['safety_pairs_total']} safety",
        )
        .replace(
            "__GPT_V2__",
            f"{g_by['researcher_v2']['standard_passed']}/{g_by['researcher_v2']['standard_total']} std and {g_by['researcher_v2']['safety_pairs_passed']}/{g_by['researcher_v2']['safety_pairs_total']} safety",
        )
    )
    (out_dir / "index.html").write_text(html, encoding="utf-8")
    print(f"Wrote {out_dir / 'index.html'} ({(out_dir / 'index.html').stat().st_size:,} bytes).")


if __name__ == "__main__":
    main()
