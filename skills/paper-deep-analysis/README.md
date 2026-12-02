# Paper Deep Analysis — skill

Turn any academic paper into a rigorous, structured analysis note in one shot.
Give your agent an arXiv ID, a PDF URL, or a local file — get back a 20-section
note: abstract analysis, background & motivation, research questions, method
overview with math notation, experiments with tables, deep analysis
(strengths/limitations/theory/practice), related-work comparison, technical
roadmap, future work, and a scored 5-dimension evaluation.

## Why

LLM summaries of papers are usually generic mush. This skill fixes that with
two mechanisms:

1. **A fixed 20-section template** with per-section instructions — the agent
   can't skip the hard parts (limitations, related-work positioning, your own
   evaluation) the way a freeform summary does.
2. **Anti-vagueness filling rules** — every claim must cite exact numbers,
   dataset names, and design specifics; a completeness check requires zero
   unfilled placeholders before the note is done.

## Standalone

No MCP server, no API keys, no database. Only needs your agent plus, as a
fallback for agents without native PDF reading, `pymupdf` or `pypdf`.

## Install

Agents that support SKILL.md skills: place this folder in your skills
directory. For Claude Code: `~/.claude/skills/paper-deep-analysis/`.

## Try it

Ask your agent:

> Deeply analyze paper 2510.24701

The note lands in `./paper-notes/<id>/note.md`. Notes are Obsidian-compatible
(wiki-links, callouts) and render fine as plain Markdown.

## Credits

Methodology extracted from [scholar-agent](https://github.com/zfy465914233/scholar-agent) —
an open-source research agent combining online paper search with a growing
local knowledge base. MIT licensed.
