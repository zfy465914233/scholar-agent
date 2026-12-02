---
name: paper-deep-analysis
description: "Produce a rigorous 20-section structured analysis note for any academic paper — arXiv ID, PDF URL, or local file. Covers abstract analysis, method with math notation, experiments and ablations, deep analysis, related-work comparison, technical roadmap, and a scored 5-dimension evaluation. Use when the user asks to deeply read, analyze, critique, or take structured notes on a paper."
---

# Paper Deep Analysis

Turn any paper PDF into a comprehensive structured analysis note — the reading
methodology of the open-source [scholar-agent](https://github.com/zfy465914233/scholar-agent)
research assistant.

**Standalone.** No MCP server, no API keys, no database. Works in Claude Code,
Cursor, Codex CLI, and any agent that can run shell commands and read files.

## Step 1 — Identify the source

One of:
- arXiv ID, e.g. `2510.24701` (bare, abs URL, or pdf URL)
- a direct PDF URL
- a local PDF path

## Step 2 — Get the PDF

- Local path → use as-is.
- arXiv ID → `curl -L -o paper.pdf "https://arxiv.org/pdf/<ID>"`
- URL → `curl -L -o paper.pdf "<URL>"`

## Step 3 — Extract the text

Try in order:

1. **Native PDF reading** (preferred — keeps figures and layout): if your
   agent reads PDFs natively (e.g. Claude Code's Read tool), read `paper.pdf`
   directly. For papers longer than 10 pages, read in chunks with the `pages`
   parameter.
2. **Fallback script**: `python3 scripts/extract_pdf_text.py paper.pdf > paper.txt`
   then read `paper.txt`. The script needs `pymupdf` or `pypdf`
   (`pip install pymupdf` — ask the user before installing anything).

## Step 4 — Generate the note

1. Create `./paper-notes/<arxiv-id-or-short-title>/note.md`.
2. Copy the skeleton from `references/note-template.md` into it.
3. Fill **every section** from the paper text, following the filling rules below.

## Filling rules (the core methodology)

1. Replace every `<!-- LLM: ... -->` placeholder with substantive content
   drawn from the actual paper text. The comment text is the instruction for
   what belongs there.
2. **Be specific, never generic.** Cite exact numbers, dataset names, model
   dimensions, training details, formula descriptions. "Uses a novel
   attention mechanism" is a failure; "replaces softmax attention with a
   linear kernel (Eq. 7), reducing attention cost from $O(n^2)$ to $O(n)$"
   is a pass.
3. Math in LaTeX: inline `$...$`, display `$$...$$$. If the paper is
   math-heavy, fill the Symbol Definitions table.
4. Where the template shows a table, output a table.
5. If a section genuinely does not apply (e.g. no ablation study), write one
   line stating why — do not delete the section silently.
6. Comparison tables need real related work (2–3 papers the paper itself
   cites or competes with), not invented placeholders.

## Step 5 — Verify completeness

Search the finished note for remaining `<!-- LLM:` — there must be **zero**
matches. If any remain, fill them before presenting the note.

## Step 6 — Report to the user

Reply with: the note path, the 5 evaluation scores from the evaluation table,
the star recommendation, and the 1–2 sentence key insight.

## Notes

- Output language: match the user's language (default English).
- Notes are Obsidian-compatible (wiki-links, callouts) but render fine as
  plain Markdown.
- This skill is the standalone extraction of the scholar-agent methodology;
  the full agent (arXiv/Semantic Scholar search, daily digests, knowledge
  graph) is at https://github.com/zfy465914233/scholar-agent
