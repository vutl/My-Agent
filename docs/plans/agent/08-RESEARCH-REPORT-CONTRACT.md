# Deep research — report contract (2026-11-14)

User-approved direction: full-text evidence first, then synthesis and verification, then a
readable exported report with an evidence appendix. This contract supplements
`08-DEEP-RESEARCH.md`; it does not claim the implementation or quality gate is complete.

## Product output

Produce two complementary artifacts:

1. `report.md`: a readable, question-specific research report, not a concatenation of cards.
2. `evidence.md`: a compact audit appendix containing source metadata, retained quotes,
   locators, card-to-claim links, access/provenance limitations, and retained cited figures.

Preserve the question and report language. Choose the outline from the question and actual
evidence; do not hardcode academic-survey sections, UAV/RL terms, filenames or paper names.

The main report normally contains:

- a brief answer / executive summary;
- findings grouped by the user's problems or questions;
- comparisons where the evidence permits them;
- disagreements, uncertainty, and unanswered parts;
- a conclusion that answers the original request;
- optional, explicitly labelled interpretations and future research proposals;
- sources actually cited, with access dates and abstract-only/coverage warnings.

Length and sources (user, 2026-11-14): the report must be long and detailed, in proportion
to the evidence. A deep run with hundreds of cards yields a full survey-style report: every
subquestion answered in its own section with the specific methods, numbers, conditions and
comparisons the cards support, not a short summary. Every cited source is listed with its
title, link (URL or library locator) and access date; the appendix also lists every source
that was read, with its link, and whether it was read in full, abstract-only or unreadable.

Figures and tables belong next to the argument using them. A table compares like-for-like
quantities only, preserving dataset, split, units, time/version and evaluation protocol.
Different benchmarks must not be ranked as though their scores were interchangeable.

## Evidence versus inference

- Every factual paragraph, table cell and quantitative comparison must refer to existing
  source-bound cards. The model returns card IDs; the renderer owns citation labels/URLs.
- Preserve paper/version, measurement owner and condition. A number occurring somewhere
  in a cited document is insufficient evidence for that measurement.
- Author-stated limitations, Aya's synthesis and proposed experiments are different kinds
  of claims. Label inference/proposals; never disguise them as source statements.
- Do not invent sources, links, numerical deltas or rankings. Arithmetic requires explicit
  operands and units from cited cards and a checkable operation; otherwise omit the result.
- A generated visual description is not native text. Preserve that provenance and do not
  turn VLM guesses into authoritative numeric measurements.
- Report coverage honestly, including abstract-only reads, unreadable sources, deliberate
  page/extraction limits and the actual stop reason. A budget stop is not saturation.

## Pipeline and persistence

1. Reserve a bounded synthesis/verification allowance within the run budget before the
   collection phase can spend it. Explicit finish requests still permit synthesis; cancel,
   expired ownership and hard time limits do not permit stale work to publish a report.
2. Build a deduplicated evidence inventory, retaining distinct contradictory measurements.
3. Plan a bounded outline with card assignments; reject invented card IDs.
4. Write sections using only their assigned cards and an untrusted-data boundary.
5. Verify section claims against those cards: deterministic citation/number/context checks
   plus a bounded model support review; repair or remove unsupported claims.
6. Edit across sections for repetition and consistency, then revalidate any rewritten claims.
7. Render and export the main report and appendix atomically; persist the result/verification
   metadata so resume does not repeat completed calls or overwrite an earlier run's report.

No hidden alternate-model fallback. Preserve existing approved answer/router/VISION_MODEL
settings. Quota waits and partial/error outcomes must be visible, not reported as a completed
verified deep-research result. If only an interim report is possible, label it as interim.

## Storage policy (latest user decision wins)

Delete downloaded PDFs, full page text, temporary parser caches/images and indexes after
all actual run writers have stopped. Keep source metadata, evidence quotes/cards, exported
reports and images cited by the report. Never touch the private library or its index.

This supersedes the original plan's automatic permanent full-source collection. Follow-up
answers can use retained evidence; if the needed information is outside it, disclose the gap
and re-read the source when authorised rather than pretending the full source is retained.

Exports use the configured assistant workspace under a reports directory, with a safe
date/slug/task-ID name. Source-provided paths or question text cannot escape that root.
Tests export only to tmp_path; no test uses ~/Aya or production data/.

## Required tests and measurement

- A synthetic non-academic question gets an appropriate outline; an academic comparison
  gets comparable evidence fields without hardcoded topic terms.
- Two sources sharing a number but differing in owner/split/version cannot support a swap.
- Unknown source/card IDs, fabricated URLs, wrong units/conditions and unsupported arithmetic
  are rejected; correct controls survive verification.
- Contradictory evidence remains visible; weak/abstract-only evidence is not promoted.
- Section edits cannot introduce new unsupported claims; inference/proposal labels survive.
- Repeated cards do not produce repeated prose, while independent sources remain attributable.
- Budget, quota, cancellation, process restart and lease loss have durable, explicit outcomes.
- Exported report/appendix links resolve and survive temporary-source cleanup; failed writes
  cannot claim successful export or destroy an earlier report.
- Fake clients + isolated DB/workspace for unit/integration tests. Do not open research-v1.

Before claiming report quality, compare real outputs against the same evidence and use an
independent content review of coverage, attribution, synthesis/usefulness and uncertainty.
Word count, file creation and passing the pipeline's own validator are not quality scores.

## Dependency order

The current full-text packet must first resolve its seven blocking review findings. R3 then
implements this contract on that source/provenance interface. UI and chart packages remain
separate; exporting readable Markdown is not proof those packages are implemented.
