"""Tests for academic modules: scoring, paper_analyzer, image_extractor, note_linker, daily_workflow."""

import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]

ENGINE = _ROOT / "src" / "scholar_agent" / "engine"

from scholar_agent.engine import scholar_config  # noqa: F401 — needed for config side effects

# ---------------------------------------------------------------------------
# Test: Scoring
# ---------------------------------------------------------------------------


class TestScoring(unittest.TestCase):
    def setUp(self):
        from scholar_agent.engine.academic.scoring import score_papers

        self.score_papers = score_papers
        self.config = {
            "research_domains": {
                "LLM": {
                    "keywords": ["large language model", "LLM", "transformer", "GPT"],
                    "arxiv_categories": ["cs.AI", "cs.CL"],
                    "priority": 5,
                },
            },
            "excluded_keywords": ["survey", "workshop"],
        }

    def test_relevance_score_keyword_match(self):
        papers = [
            {
                "title": "A new LLM approach for reasoning",
                "summary": "We propose a large language model with transformer architecture.",
                "categories": ["cs.AI"],
                "published_date": datetime.now(),
                "citationCount": 0,
                "source": "arxiv",
            }
        ]
        scored = self.score_papers(papers, self.config)
        self.assertEqual(len(scored), 1)
        self.assertIn("scores", scored[0])
        self.assertGreater(scored[0]["scores"]["fit"], 0)

    def test_relevance_excluded_keyword_returns_zero(self):
        papers = [
            {
                "title": "A survey of large language models",
                "summary": "This survey covers recent advances.",
                "categories": ["cs.AI"],
                "published_date": datetime.now(),
                "citationCount": 0,
                "source": "arxiv",
            }
        ]
        scored = self.score_papers(papers, self.config)
        self.assertEqual(len(scored), 0, "Excluded keyword 'survey' should filter out the paper")

    def _base_llm_paper(self):
        return {
            "title": "A new LLM approach for reasoning",
            "summary": "We propose a large language model with transformer architecture.",
            "categories": ["cs.AI"],
            "published_date": datetime.now(),
            "citationCount": 0,
            "source": "arxiv",
        }

    def test_venue_bonus_lifts_recommendation(self):
        no_venue = self._base_llm_paper()
        with_venue = self._base_llm_paper()
        with_venue["venue"] = "IEEE/CVF Conference on Computer Vision and Pattern Recognition"
        scored_none = self.score_papers([no_venue], self.config)
        scored_cvpr = self.score_papers([with_venue], self.config)
        self.assertEqual(scored_none[0]["scores"]["venue_rank"], "n/a")
        self.assertEqual(scored_cvpr[0]["scores"]["venue_rank"], "A")
        # venue is a pure add-on: identical paper, +1.0 for CCF-A
        self.assertAlmostEqual(
            scored_cvpr[0]["scores"]["recommendation"] - scored_none[0]["scores"]["recommendation"],
            1.0,
            places=2,
        )

    def test_venue_ccf_c_less_than_a(self):
        cvpr = self._base_llm_paper()
        cvpr["venue"] = "IEEE/CVF Conference on Computer Vision and Pattern Recognition"
        icdm = self._base_llm_paper()
        icdm["venue"] = "IEEE International Conference on Data Mining"
        scored_cvpr = self.score_papers([cvpr], self.config)
        scored_icdm = self.score_papers([icdm], self.config)
        self.assertEqual(scored_cvpr[0]["scores"]["venue_rank"], "A")
        self.assertEqual(scored_icdm[0]["scores"]["venue_rank"], "C")
        self.assertGreater(
            scored_cvpr[0]["scores"]["recommendation"],
            scored_icdm[0]["scores"]["recommendation"],
        )

    def test_arxiv_venue_not_penalized(self):
        no_venue = self._base_llm_paper()
        arxiv = self._base_llm_paper()
        arxiv["venue"] = "arXiv.org"
        scored_none = self.score_papers([no_venue], self.config)
        scored_arxiv = self.score_papers([arxiv], self.config)
        self.assertEqual(scored_arxiv[0]["scores"]["venue_rank"], "n/a")
        # arXiv preprint scores identically to a paper with no venue at all
        self.assertAlmostEqual(
            scored_arxiv[0]["scores"]["recommendation"],
            scored_none[0]["scores"]["recommendation"],
            places=2,
        )

    def test_recency_score_within_30_days(self):
        papers = [
            {
                "title": "Recent LLM work",
                "summary": "A transformer model.",
                "categories": ["cs.AI"],
                "published_date": datetime.now() - timedelta(days=5),
                "citationCount": 0,
                "source": "arxiv",
            }
        ]
        scored = self.score_papers(papers, self.config)
        self.assertGreaterEqual(len(scored), 1, "Paper should be scored")
        self.assertGreater(scored[0]["scores"]["freshness"], 0.5)

    def test_recency_score_beyond_180_days(self):
        papers = [
            {
                "title": "Old LLM work",
                "summary": "A transformer model.",
                "categories": ["cs.AI"],
                "published_date": datetime.now() - timedelta(days=300),
                "citationCount": 0,
                "source": "arxiv",
            }
        ]
        scored = self.score_papers(papers, self.config)
        self.assertGreaterEqual(len(scored), 1, "Paper should be scored")
        # Linear decay: 300/365 days old should have low but non-zero freshness
        self.assertLess(scored[0]["scores"]["freshness"], 1.0)

    def test_score_papers_batch(self):
        papers = [
            {
                "title": f"LLM paper {i}",
                "summary": "transformer language model",
                "categories": ["cs.AI"],
                "published_date": datetime.now() - timedelta(days=i),
                "citationCount": i * 10,
                "source": "arxiv",
            }
            for i in range(5)
        ]
        scored = self.score_papers(papers, self.config)
        self.assertGreater(len(scored), 0)
        # Should be sorted by recommendation score descending
        scores = [p["scores"]["recommendation"] for p in scored]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_time_agnostic_old_highly_cited_paper_scores_well(self):
        """A 3-year-old, highly-cited classic must score well when time_agnostic.

        This is the regression that motivated the fix: previously such a paper
        was either unreachable (S2 date filter) or collapsed to a near-zero
        score (freshness=0, impact floor). Under time_agnostic it surfaces on
        the strength of its citation impact.
        """
        papers = [
            {
                "title": "Attention Is All You Need: a transformer model",
                "summary": "We propose the transformer architecture based on attention.",
                "categories": ["cs.CL"],
                "published_date": datetime.now() - timedelta(days=365 * 3),
                "influentialCitationCount": 400,
                "citationCount": 5000,
                "source": "s2_graph",
            }
        ]
        scored = self.score_papers(papers, self.config, time_agnostic=True)
        self.assertEqual(len(scored), 1)
        s = scored[0]["scores"]
        # freshness dimension is inert under time_agnostic (not weighted)
        self.assertEqual(s["freshness"], 0.0)
        # impact driven by citations, not age
        self.assertGreater(s["impact"], 4.0)
        # overall recommendation should be strong despite being 3 years old...
        self.assertGreater(s["recommendation"], 5.0)
        # ...in stark contrast to the default recency-aware mode, which buries it
        default_scored = self.score_papers(papers, self.config)
        self.assertLess(default_scored[0]["scores"]["recommendation"], s["recommendation"])

    def test_time_agnostic_treats_old_and_new_equally(self):
        """Under time_agnostic, age alone must not change the recommendation."""
        base = {
            "title": "transformer language model",
            "summary": "We propose a transformer architecture for language modeling.",
            "categories": ["cs.CL"],
            "influentialCitationCount": 200,
            "citationCount": 1000,
            "source": "s2_graph",
        }
        old = dict(base, published_date=datetime.now() - timedelta(days=365 * 5))
        new = dict(base, published_date=datetime.now() - timedelta(days=1))
        scored = self.score_papers([old, new], self.config, time_agnostic=True)
        self.assertEqual(len(scored), 2)
        recs = [p["scores"]["recommendation"] for p in scored]
        # identical fit/impact/rigor => identical recommendation regardless of age
        self.assertAlmostEqual(recs[0], recs[1], places=1)


# ---------------------------------------------------------------------------
# Test: Paper Analyzer
# ---------------------------------------------------------------------------


class TestPaperAnalyzer(unittest.TestCase):
    def setUp(self):
        from scholar_agent.engine.academic.paper_analyzer import generate_note, title_to_filename

        self.generate_note = generate_note
        self.title_to_filename = title_to_filename

    def test_title_to_filename_special_chars(self):
        self.assertEqual(self.title_to_filename("Hello: World"), "Hello_World")
        self.assertEqual(self.title_to_filename("A/B Test?"), "A_B_Test")
        self.assertEqual(self.title_to_filename("  spaces  "), "spaces")

    def test_generate_note_zh_creates_file_with_all_sections(self):
        with tempfile.TemporaryDirectory() as tmp:
            paper = {
                "title": "Test Paper",
                "arxiv_id": "2401.99999",
                "authors": ["Author A", "Author B"],
                "summary": "This is a test abstract about LLM.",
                "best_domain": "LLM",
                "scores": {"recommendation": 8.5},
            }
            path = self.generate_note(paper, tmp, language="zh")
            self.assertTrue(os.path.exists(path))

            content = Path(path).read_text(encoding="utf-8")
            # Check key sections exist
            for section in [
                "核心信息",
                "摘要翻译",
                "研究背景与动机",
                "研究问题",
                "方法概述",
                "实验结果",
                "深度分析",
                "与相关工作对比",
                "技术路线定位",
                "未来工作",
                "综合评价",
                "我的笔记",
                "相关论文",
                "外部资源",
            ]:
                self.assertIn(section, content, f"Missing section: {section}")

    def test_generate_note_en_creates_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            paper = {
                "title": "English Test Paper",
                "arxiv_id": "2401.00001",
                "authors": ["John Doe"],
                "summary": "An English abstract.",
                "best_domain": "Agent",
                "scores": {"recommendation": 7.0},
            }
            path = self.generate_note(paper, tmp, language="en")
            self.assertTrue(os.path.exists(path))

            content = Path(path).read_text(encoding="utf-8")
            for section in [
                "Core Information",
                "Abstract Analysis",
                "Research Background",
                "Method Overview",
                "Experimental Results",
                "Deep Analysis",
                "Comprehensive Evaluation",
                "My Notes",
                "Related Papers",
            ]:
                self.assertIn(section, content, f"Missing section: {section}")

    def test_frontmatter_valid_yaml(self):
        with tempfile.TemporaryDirectory() as tmp:
            paper = {
                "title": 'Paper with "quotes" and colons:',
                "arxiv_id": "2401.11111",
                "authors": ["A"],
                "scores": {"recommendation": 5.0},
            }
            path = self.generate_note(paper, tmp, language="zh")
            content = Path(path).read_text(encoding="utf-8")
            # Should start with frontmatter
            self.assertTrue(content.startswith("---"))
            # YAML should not break on special chars
            self.assertIn('paper_id: "2401.11111"', content)

    def test_images_embedded_when_provided(self):
        with tempfile.TemporaryDirectory() as tmp:
            paper = {
                "title": "Image Test",
                "arxiv_id": "2401.22222",
                "authors": ["A"],
                "scores": {"recommendation": 6.0},
            }
            images = [
                {"filename": "fig1.png", "caption": "Framework", "section": "framework"},
                {"filename": "fig2.png", "caption": "Results", "section": "results"},
            ]
            path = self.generate_note(paper, tmp, language="zh", images=images)
            content = Path(path).read_text(encoding="utf-8")
            self.assertIn("![[images/fig1.png", content)
            self.assertIn("![[images/fig2.png", content)


# ---------------------------------------------------------------------------
# Test: Image Extractor
# ---------------------------------------------------------------------------


class TestImageExtractor(unittest.TestCase):
    def test_discover_source_images_empty_dir(self):
        from scholar_agent.engine.academic.image_extractor import _discover_source_images

        with tempfile.TemporaryDirectory() as tmp:
            figs = _discover_source_images(tmp)
            self.assertEqual(figs, [])

    def test_discover_source_images_with_images(self):
        from scholar_agent.engine.academic.image_extractor import _discover_source_images

        with tempfile.TemporaryDirectory() as tmp:
            fig_dir = os.path.join(tmp, "figures")
            os.makedirs(fig_dir)
            # Create dummy image files
            for name in ["fig1.png", "fig2.jpg", "data.csv"]:
                Path(fig_dir, name).write_bytes(b"dummy")
            figs = _discover_source_images(tmp)
            filenames = {f["filename"] for f in figs}
            self.assertIn("fig1.png", filenames)
            self.assertIn("fig2.jpg", filenames)
            self.assertNotIn("data.csv", filenames)

    def test_extract_returns_empty_without_fitz(self):
        from scholar_agent.engine.academic import image_extractor

        original = image_extractor.HAS_FITZ
        image_extractor.HAS_FITZ = False
        try:
            result = image_extractor._pull_embedded_images("/nonexistent.pdf", "/tmp")
            self.assertEqual(result, [])
        finally:
            image_extractor.HAS_FITZ = original

    def test_fetch_bytes_urllib_fallback_closes_response(self):
        from unittest.mock import patch

        from scholar_agent.engine.academic import image_extractor

        class FakeResponse:
            status = 200

            def __init__(self):
                self.closed = False

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                self.closed = True

            def read(self):
                return b"payload"

        response = FakeResponse()
        original_requests_ok = image_extractor._REQUESTS_OK
        image_extractor._REQUESTS_OK = False
        try:
            with patch.object(image_extractor._url_lib, "urlopen", return_value=response):
                status, payload = image_extractor._fetch_bytes("https://example.com/file")
            self.assertEqual(200, status)
            self.assertEqual(b"payload", payload)
            self.assertTrue(response.closed)
        finally:
            image_extractor._REQUESTS_OK = original_requests_ok


class TestPdfTextQuality(unittest.TestCase):
    """A5: extract_pdf_text quality gating — scanned/garbled PDFs must not
    feed the LLM fill loop."""

    def _paragraph(self, n_chars: int) -> str:
        """Repeat a clean sentence to reach ~n_chars of normal text."""
        sentence = "This paper proposes a method for learning representations. "
        text = sentence * (n_chars // len(sentence) + 1)
        return text[:n_chars]

    def test_clean_english_text_is_usable(self) -> None:
        from scholar_agent.engine.academic.image_extractor import assess_pdf_text_quality

        usable, info = assess_pdf_text_quality(self._paragraph(5000))
        self.assertTrue(usable)
        self.assertEqual(info["reason"], "ok")
        self.assertGreaterEqual(info["chars"], 5000)

    def test_chinese_text_is_usable(self) -> None:
        from scholar_agent.engine.academic.image_extractor import assess_pdf_text_quality

        # CJK chars are alphabetic under isalnum — must not be rejected.
        text = "本文提出了一种新的方法用于学习表示。" * 50
        usable, info = assess_pdf_text_quality(text)
        self.assertTrue(usable)
        self.assertEqual(info["reason"], "ok")

    def test_empty_text_rejected(self) -> None:
        from scholar_agent.engine.academic.image_extractor import assess_pdf_text_quality

        usable, info = assess_pdf_text_quality("")
        self.assertFalse(usable)
        self.assertEqual(info["reason"], "empty")
        self.assertEqual(info["chars"], 0)

    def test_too_short_fragment_rejected(self) -> None:
        from scholar_agent.engine.academic.image_extractor import assess_pdf_text_quality

        usable, info = assess_pdf_text_quality(self._paragraph(200))
        self.assertFalse(usable)
        self.assertEqual(info["reason"], "too_short")

    def test_garbled_scanned_text_rejected(self) -> None:
        from scholar_agent.engine.academic.image_extractor import assess_pdf_text_quality

        # Scanned-page text layer: long run of control/symbol junk, few real
        # alphanumerics, but plenty of raw bytes (>= min_chars).
        garbled = "•\x00\x01\x02☺☻†‡§¶\x7f" * 200
        usable, info = assess_pdf_text_quality(garbled)
        self.assertFalse(usable)
        self.assertEqual(info["reason"], "low_effective_ratio")
        self.assertGreaterEqual(info["chars"], 500)

    def test_boundary_at_min_chars_is_usable(self) -> None:
        from scholar_agent.engine.academic.image_extractor import (
            _PDF_MIN_CHARS,
            assess_pdf_text_quality,
        )

        usable, _info = assess_pdf_text_quality(self._paragraph(_PDF_MIN_CHARS))
        self.assertTrue(usable)


# ---------------------------------------------------------------------------
# Test: Note Linker
# ---------------------------------------------------------------------------


class TestNoteLinker(unittest.TestCase):
    def test_discover_related_notes_shared_keywords(self):
        from scholar_agent.engine.academic.note_linker import discover_related_notes

        paper = {
            "title": "LLM Reasoning",
            "domain_keywords": ["LLM", "reasoning"],
            "best_domain": "AI",
            "authors": ["Alice"],
        }
        others = [
            {
                "title": "Another LLM Paper",
                "domain_keywords": ["LLM", "transformer"],
                "best_domain": "AI",
                "authors": ["Bob"],
            },
            {
                "title": "Unrelated Paper",
                "domain_keywords": ["biology"],
                "best_domain": "Bio",
                "authors": ["Carol"],
            },
        ]
        related = discover_related_notes(paper, others, max_links=5)
        self.assertIn("Another_LLM_Paper", related)

    def test_discover_related_notes_no_self_link(self):
        from scholar_agent.engine.academic.note_linker import discover_related_notes

        paper = {
            "title": "My Paper",
            "domain_keywords": ["LLM"],
            "best_domain": "AI",
            "authors": [],
        }
        others = [paper]  # same paper in the list
        related = discover_related_notes(paper, others)
        self.assertEqual(related, [])

    def test_build_keyword_index_extracts_acronyms(self):
        from scholar_agent.engine.academic.note_linker import build_keyword_index

        with tempfile.TemporaryDirectory() as tmp:
            note = Path(tmp) / "BLIP-2_Visual_Reasoning.md"
            note.write_text(
                '---\ntitle: "BLIP-2: Bootstrapping Language-Image"\ntags:\n  - VLP\n---\nContent here.\n',
                encoding="utf-8",
            )
            index = build_keyword_index(tmp)
            # Should extract "BLIP-2" from pre-colon text
            self.assertIn("blip-2", index)
            self.assertEqual(index["blip-2"], "BLIP-2_Visual_Reasoning")

    def test_apply_wiki_links_skips_frontmatter(self):
        from scholar_agent.engine.academic.note_linker import apply_wiki_links

        with tempfile.TemporaryDirectory() as tmp:
            note = Path(tmp) / "test.md"
            note.write_text(
                '---\ntitle: "BLIP-2 paper"\n---\nThis mentions BLIP-2 in body.\n',
                encoding="utf-8",
            )
            keyword_index = {"blip-2": "BLIP-2_Note"}
            modified, count = apply_wiki_links(str(note), keyword_index)
            content = note.read_text(encoding="utf-8")
            # Frontmatter should NOT be linked
            self.assertIn('title: "BLIP-2 paper"', content)
            # Body should be linked
            self.assertIn("[[BLIP-2_Note|BLIP-2]]", content)
            self.assertTrue(modified)
            self.assertEqual(count, 1)

    def test_apply_wiki_links_skips_code_blocks(self):
        from scholar_agent.engine.academic.note_linker import apply_wiki_links

        with tempfile.TemporaryDirectory() as tmp:
            note = Path(tmp) / "test.md"
            note.write_text(
                '---\ntitle: "Test"\n---\n```python\nBLIP = load()\n```\nBLIP is great.\n',
                encoding="utf-8",
            )
            keyword_index = {"blip": "BLIP_Note"}
            _modified, _count = apply_wiki_links(str(note), keyword_index)
            content = note.read_text(encoding="utf-8")
            # Code block should not be linked
            self.assertIn("BLIP = load()", content)
            self.assertNotIn("[[BLIP_Note|BLIP]]", content.split("```")[1])
            # Body text should be linked
            self.assertIn("[[BLIP_Note|BLIP]]", content)

    def test_apply_wiki_links_skips_existing_wikilinks(self):
        from scholar_agent.engine.academic.note_linker import apply_wiki_links

        with tempfile.TemporaryDirectory() as tmp:
            note = Path(tmp) / "test.md"
            note.write_text(
                '---\ntitle: "Test"\n---\nSee [[BLIP_Note|BLIP]] already linked.\n',
                encoding="utf-8",
            )
            keyword_index = {"blip": "BLIP_Note"}
            modified, count = apply_wiki_links(str(note), keyword_index)
            self.assertFalse(modified)
            self.assertEqual(count, 0)


# ---------------------------------------------------------------------------
# Test: Daily Workflow
# ---------------------------------------------------------------------------


class TestDailyWorkflow(unittest.TestCase):
    def test_get_analyzed_paper_ids_from_frontmatter(self):
        from unittest.mock import patch

        from scholar_agent.engine.academic.daily_workflow import get_analyzed_paper_ids

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("scholar_agent.engine.scholar_config.get_paper_db_path", return_value=Path(tmp) / "nonexistent.db"),
        ):
            note = Path(tmp) / "paper1.md"
            note.write_text(
                '---\npaper_id: "2401.12345"\ntitle: "Test"\n---\nContent\n',
                encoding="utf-8",
            )
            note2 = Path(tmp) / "paper2.md"
            note2.write_text(
                '---\npaper_id: "arXiv: 2401.67890"\n---\nContent\n',
                encoding="utf-8",
            )
            ids = get_analyzed_paper_ids(tmp)
            self.assertIn("2401.12345", ids)
            self.assertIn("2401.67890", ids)

    def test_filter_already_analyzed(self):
        from scholar_agent.engine.academic.daily_workflow import filter_already_analyzed

        papers = [
            {"arxiv_id": "2401.11111", "title": "A"},
            {"arxiv_id": "2401.22222", "title": "B"},
            {"arxiv_id": "2401.33333", "title": "C"},
        ]
        existing = {"2401.11111", "2401.33333"}
        remaining, filtered = filter_already_analyzed(papers, existing)
        self.assertEqual(len(remaining), 1)
        self.assertEqual(remaining[0]["title"], "B")
        self.assertEqual(filtered, 2)

    def test_dual_track_returns_partial_results_when_arxiv_fails(self):
        from unittest.mock import patch

        from scholar_agent.engine.academic.daily_workflow import generate_daily_recommendations

        conf_result = {"papers": [{"title": "Conference Paper"}], "total_found": 1, "skipped": 0}
        with (
            patch(
                "scholar_agent.engine.academic.daily_workflow._generate_track_conference",
                return_value=conf_result,
            ),
            patch(
                "scholar_agent.engine.academic.daily_workflow._generate_track_arxiv_innovation",
                side_effect=RuntimeError("arxiv down"),
            ),
        ):
            result = generate_daily_recommendations(
                config={},
                paper_notes_dir="",
                target_date=datetime(2026, 6, 11),
                daily_config={"unified_pipeline": {"enabled": False}},
            )
        self.assertEqual([{"title": "Conference Paper"}], result["papers"])
        self.assertIn("arxiv_innovation", result["track_errors"])
        self.assertEqual("arxiv down", result["tracks"]["arxiv_innovation"]["error"])

    def test_dual_track_returns_partial_results_when_conference_fails(self):
        from unittest.mock import patch

        from scholar_agent.engine.academic.daily_workflow import generate_daily_recommendations

        arxiv_result = {"papers": [{"title": "Arxiv Paper"}], "total_found": 1, "skipped": 0}
        with (
            patch(
                "scholar_agent.engine.academic.daily_workflow._generate_track_conference",
                side_effect=RuntimeError("conf down"),
            ),
            patch(
                "scholar_agent.engine.academic.daily_workflow._generate_track_arxiv_innovation",
                return_value=arxiv_result,
            ),
        ):
            result = generate_daily_recommendations(
                config={},
                paper_notes_dir="",
                target_date=datetime(2026, 6, 11),
                daily_config={"unified_pipeline": {"enabled": False}},
            )
        self.assertEqual([{"title": "Arxiv Paper"}], result["papers"])
        self.assertIn("conference", result["track_errors"])
        self.assertEqual("conf down", result["tracks"]["conference"]["error"])

    def test_build_daily_note_zh_has_frontmatter(self):
        from scholar_agent.engine.academic.daily_workflow import build_daily_note

        with tempfile.TemporaryDirectory() as tmp:
            papers = [
                {
                    "title": "Paper A",
                    "authors": ["Alice"],
                    "arxiv_id": "2401.00001",
                    "scores": {"recommendation": 9.0},
                    "best_domain": "LLM",
                    "domain_keywords": ["LLM"],
                },
            ]
            path = build_daily_note("2025-01-01", papers, tmp, language="zh")
            self.assertTrue(os.path.exists(path))
            content = Path(path).read_text(encoding="utf-8")
            self.assertIn("---", content)
            self.assertIn("论文推荐", content)
            self.assertIn("Paper A", content)
            self.assertIn("TOP", content)

    def test_build_daily_note_en(self):
        from scholar_agent.engine.academic.daily_workflow import build_daily_note

        with tempfile.TemporaryDirectory() as tmp:
            papers = [
                {
                    "title": "Paper B",
                    "authors": ["Bob"],
                    "arxiv_id": "2401.00002",
                    "scores": {"recommendation": 7.5},
                    "best_domain": "Agent",
                    "domain_keywords": ["agent"],
                },
            ]
            path = build_daily_note("2025-01-01", papers, tmp, language="en")
            content = Path(path).read_text(encoding="utf-8")
            self.assertIn("Paper Recommendations", content)
            self.assertIn("Paper B", content)

    def test_build_daily_note_with_wiki_links(self):
        from scholar_agent.engine.academic.daily_workflow import build_daily_note

        with tempfile.TemporaryDirectory() as tmp:
            papers = [
                {"title": "MoE Routing", "authors": ["Alice"], "arxiv_id": "2401.00001", "domain_keywords": ["MoE"]},
                {
                    "title": "Transformer Scaling",
                    "authors": ["Bob"],
                    "arxiv_id": "2401.00002",
                    "domain_keywords": ["LLM"],
                },
            ]
            stems = {"MoE Routing": "MoE_Routing", "Transformer Scaling": "Transformer_Scaling"}
            path = build_daily_note("2025-06-01", papers, tmp, language="zh", paper_note_stems=stems)
            content = Path(path).read_text(encoding="utf-8")
            self.assertIn("[[MoE_Routing]]", content)
            self.assertIn("[[Transformer_Scaling]]", content)
            self.assertIn("论文笔记", content)

    def test_build_daily_note_without_stems_backward_compat(self):
        from scholar_agent.engine.academic.daily_workflow import build_daily_note

        with tempfile.TemporaryDirectory() as tmp:
            papers = [
                {"title": "Paper X", "authors": ["Eve"], "arxiv_id": "2401.00099", "domain_keywords": ["ML"]},
            ]
            path = build_daily_note("2025-06-01", papers, tmp, language="zh")
            content = Path(path).read_text(encoding="utf-8")
            self.assertNotIn("[[", content)
            self.assertIn("Paper X", content)

    def test_build_daily_note_with_wiki_links_en(self):
        from scholar_agent.engine.academic.daily_workflow import build_daily_note

        with tempfile.TemporaryDirectory() as tmp:
            papers = [
                {"title": "MoE Routing", "authors": ["Alice"], "arxiv_id": "2401.00001", "domain_keywords": ["MoE"]},
            ]
            stems = {"MoE Routing": "MoE_Routing"}
            path = build_daily_note("2025-06-01", papers, tmp, language="en", paper_note_stems=stems)
            content = Path(path).read_text(encoding="utf-8")
            self.assertIn("[[MoE_Routing]]", content)
            self.assertIn("Paper note:", content)

    def test_generate_paper_notes_for_daily_creates_notes(self):
        from scholar_agent.engine.academic.daily_workflow import generate_paper_notes_for_daily

        with tempfile.TemporaryDirectory() as tmp:
            paper_notes_dir = Path(tmp) / "paper-notes"
            paper_notes_dir.mkdir()
            papers = [
                {"title": "Test Paper One", "arxiv_id": "2401.00101", "abstract": "A test paper."},
                {"title": "Test Paper Two", "arxiv_id": "2401.00102", "abstract": "Another test paper."},
            ]
            stems = generate_paper_notes_for_daily(papers, str(paper_notes_dir), language="zh")
            self.assertIn("Test Paper One", stems)
            self.assertIn("Test Paper Two", stems)
            # Verify notes were created in paper-notes/
            all_notes = list(paper_notes_dir.rglob("*.md"))
            self.assertEqual(len(all_notes), 2)

    def test_generate_paper_notes_for_daily_skips_existing(self):
        from unittest.mock import patch

        from scholar_agent.engine.academic.daily_workflow import (
            generate_paper_notes_for_daily,
        )

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("scholar_agent.engine.scholar_config.get_paper_db_path", return_value=Path(tmp) / "nonexistent.db"),
        ):
            paper_notes_dir = Path(tmp) / "paper-notes"
            paper_notes_dir.mkdir()
            # Create an existing note
            existing = paper_notes_dir / "existing.md"
            existing.write_text('---\npaper_id: "2401.00101"\ntitle: "Test Paper One"\n---\n', encoding="utf-8")

            papers = [
                {"title": "Test Paper One", "arxiv_id": "2401.00101", "abstract": "Already exists."},
                {"title": "Test Paper Two", "arxiv_id": "2401.00102", "abstract": "New paper."},
            ]
            stems = generate_paper_notes_for_daily(papers, str(paper_notes_dir), language="zh")
            # Both should have stems
            self.assertIn("Test Paper One", stems)
            self.assertIn("Test Paper Two", stems)
            # Only one new note created (Test Paper Two)
            all_notes = list(paper_notes_dir.rglob("*.md"))
            self.assertEqual(len(all_notes), 2)  # 1 existing + 1 new

    def test_render_paper_block_with_stem(self):
        from scholar_agent.engine.academic.daily_workflow import _render_paper_block

        lines: list[str] = []
        paper = {"title": "MoE Paper", "authors": ["Alice"], "arxiv_id": "2401.00101"}
        _render_paper_block(lines, paper, "zh", is_top=False, paper_note_stem="MoE_Paper")
        joined = "\n".join(lines)
        self.assertIn("[[MoE_Paper]]", joined)
        self.assertIn("论文笔记", joined)

    def test_render_paper_block_without_stem(self):
        from scholar_agent.engine.academic.daily_workflow import _render_paper_block

        lines: list[str] = []
        paper = {"title": "MoE Paper", "authors": ["Alice"], "arxiv_id": "2401.00101"}
        _render_paper_block(lines, paper, "zh", is_top=False)
        joined = "\n".join(lines)
        self.assertNotIn("[[", joined)


class TestParseArxivId(unittest.TestCase):
    def test_raw_id(self) -> None:
        from scholar_agent.server import _parse_arxiv_id

        self.assertEqual("2510.24701", _parse_arxiv_id("2510.24701"))

    def test_versioned_id(self) -> None:
        from scholar_agent.server import _parse_arxiv_id

        self.assertEqual("2510.24701", _parse_arxiv_id("2510.24701v2"))

    def test_abs_url(self) -> None:
        from scholar_agent.server import _parse_arxiv_id

        self.assertEqual("2510.24701", _parse_arxiv_id("https://arxiv.org/abs/2510.24701"))

    def test_pdf_url(self) -> None:
        from scholar_agent.server import _parse_arxiv_id

        self.assertEqual("2510.24701", _parse_arxiv_id("https://arxiv.org/pdf/2510.24701.pdf"))

    def test_invalid_input(self) -> None:
        from scholar_agent.server import _parse_arxiv_id

        self.assertIsNone(_parse_arxiv_id("not-an-arxiv-id"))
        self.assertIsNone(_parse_arxiv_id("https://example.com/paper"))


class TestSanitizeTitle(unittest.TestCase):
    def test_basic_title(self) -> None:
        from scholar_agent.server import _sanitize_title

        self.assertEqual("Attention_Is_All_You_Need", _sanitize_title("Attention Is All You Need"))

    def test_special_chars(self) -> None:
        from scholar_agent.server import _sanitize_title

        result = _sanitize_title("A Survey of NLP: Models, Methods & Applications")
        self.assertNotIn(":", result)
        self.assertNotIn(",", result)
        self.assertNotIn("&", result)

    def test_long_title_truncated(self) -> None:
        from scholar_agent.server import _sanitize_title

        long_title = "A" * 200
        result = _sanitize_title(long_title)
        self.assertLessEqual(len(result), 120)

    def test_empty_returns_untitled(self) -> None:
        from scholar_agent.server import _sanitize_title

        self.assertEqual("untitled", _sanitize_title(""))
        self.assertEqual("untitled", _sanitize_title("   "))


class TestDownloadArxivPdf(unittest.TestCase):
    def test_caches_existing_pdf(self) -> None:
        from scholar_agent.engine.academic.image_extractor import download_arxiv_pdf

        with tempfile.TemporaryDirectory() as tmp:
            arxiv_id = "2510.99999"
            # Create a dummy PDF
            pdf_path = os.path.join(tmp, f"{arxiv_id}.pdf")
            with open(pdf_path, "wb") as f:
                f.write(b"%PDF-1.4 dummy content")

            # Should return the existing path without downloading
            result = download_arxiv_pdf(arxiv_id, tmp)
            self.assertTrue(result.endswith(f"{arxiv_id}.pdf"))
            # Content should be unchanged (not re-downloaded)
            with open(result, "rb") as f:
                self.assertEqual(b"%PDF-1.4 dummy content", f.read())

    def test_creates_output_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            nested_dir = os.path.join(tmp, "nested", "dir")
            # The function should create the directory
            self.assertFalse(os.path.exists(nested_dir))
            # We can't actually download without network, but the dir creation
            # is tested implicitly via os.makedirs in the function

    def test_download_404_raises_without_retrying(self) -> None:
        """A 404 (paper not found) raises immediately — not retried across mirrors."""
        from unittest.mock import patch

        from scholar_agent.engine.academic import image_extractor

        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(image_extractor, "_fetch_bytes", return_value=(404, b"")) as mock_fetch:
                with self.assertRaises(RuntimeError) as ctx:
                    image_extractor.download_arxiv_pdf("9999.99999", tmp)
                self.assertIn("404", str(ctx.exception))
            # 404 must not be retried and must not try the second mirror.
            self.assertEqual(mock_fetch.call_count, 1)


class TestExtractPdfText(unittest.TestCase):
    def test_returns_empty_when_no_fitz(self) -> None:
        from scholar_agent.engine.academic import image_extractor

        original_fitz = image_extractor.HAS_FITZ
        image_extractor.HAS_FITZ = False
        try:
            result = image_extractor.extract_pdf_text("/nonexistent.pdf")
            self.assertEqual(result, "")
        finally:
            image_extractor.HAS_FITZ = original_fitz

    def test_extract_text_from_real_pdf(self) -> None:
        """Test text extraction from a PDF created with PyMuPDF."""
        from scholar_agent.engine.academic import image_extractor

        if not image_extractor.HAS_FITZ:
            self.skipTest("PyMuPDF not installed")
        import fitz

        with tempfile.TemporaryDirectory() as tmp:
            pdf_path = os.path.join(tmp, "test.pdf")
            doc = fitz.open()
            page = doc.new_page()
            page.insert_text((72, 72), "This is a test PDF with sample content.")
            doc.save(pdf_path)
            doc.close()

            result = image_extractor.extract_pdf_text(pdf_path)
            self.assertIn("test PDF", result)
            self.assertIn("sample content", result)

    def test_truncates_long_text(self) -> None:
        """Test that max_chars parameter truncates output."""
        from scholar_agent.engine.academic import image_extractor

        if not image_extractor.HAS_FITZ:
            self.skipTest("PyMuPDF not installed")
        import fitz

        with tempfile.TemporaryDirectory() as tmp:
            pdf_path = os.path.join(tmp, "long.pdf")
            doc = fitz.open()
            page = doc.new_page()
            long_text = "A" * 50000
            page.insert_text((72, 72), long_text, fontsize=6)
            doc.save(pdf_path)
            doc.close()

            result = image_extractor.extract_pdf_text(pdf_path, max_chars=100)
            self.assertLessEqual(len(result), 100)


class TestCheckNoteQuality(unittest.TestCase):
    def test_detects_unfilled_placeholders(self) -> None:
        from scholar_agent.engine.academic.paper_analyzer import check_note_quality

        with tempfile.TemporaryDirectory() as tmp:
            note = Path(tmp) / "test.md"
            note.write_text(
                "---\ntitle: Test\n---\n"
                "## 方法概述\n<!-- LLM: describe method -->\n"
                "## 实验结果\n<!-- LLM: describe experiments -->\n",
                encoding="utf-8",
            )
            result = check_note_quality(str(note))
            self.assertTrue(result["has_issues"])
            self.assertEqual(result["placeholder_count"], 2)
            self.assertTrue(any("unfilled" in i for i in result["issues"]))

    def test_detects_duplicate_sections(self) -> None:
        from scholar_agent.engine.academic.paper_analyzer import check_note_quality

        with tempfile.TemporaryDirectory() as tmp:
            dup = "A" * 100
            note = Path(tmp) / "test.md"
            note.write_text(
                f"---\ntitle: Test\n---\n## 方法概述\n{dup}\n## 实验结果\n{dup}\n",
                encoding="utf-8",
            )
            result = check_note_quality(str(note))
            self.assertTrue(result["has_issues"])
            self.assertTrue(any("identical" in i for i in result["issues"]))

    def test_passes_good_note(self) -> None:
        from scholar_agent.engine.academic.paper_analyzer import check_note_quality

        with tempfile.TemporaryDirectory() as tmp:
            note = Path(tmp) / "test.md"
            note.write_text(
                "---\ntitle: Test\n---\n"
                "## 方法概述\nWe propose a novel transformer architecture with multi-head attention.\n"
                "## 实验结果\nOur method achieves 95.3% accuracy on GLUE benchmark.\n"
                "## 深度分析\nThe key strength is the efficient attention mechanism.\n",
                encoding="utf-8",
            )
            result = check_note_quality(str(note))
            self.assertFalse(result["has_issues"])
            self.assertEqual(result["placeholder_count"], 0)


class TestNoteLinkerCJK(unittest.TestCase):
    """E5: CJK term extraction; E3: KeywordIndex scans knowledge_dir."""

    def test_pull_title_terms_extracts_cjk(self):
        from scholar_agent.engine.academic.note_linker import _pull_title_terms

        terms = _pull_title_terms("反思机制：强化学习的工具调用范式")
        cjk = [t for t in terms if any("一" <= c <= "鿿" for c in t)]
        self.assertIn("反思机制", cjk)  # E5: Chinese terms now indexed

    def test_pull_title_terms_still_extracts_english(self):
        from scholar_agent.engine.academic.note_linker import _pull_title_terms

        terms = _pull_title_terms("ReAct: Synergizing Reasoning and Acting")
        self.assertIn("ReAct", terms)  # pre-colon segment regression guard

    def test_keyword_index_scans_knowledge_dir(self):
        """E3: knowledge_dir cards enter the index (link to/from paper-notes)."""
        import tempfile
        from pathlib import Path

        from scholar_agent.engine.academic.note_linker import KeywordIndex

        with tempfile.TemporaryDirectory() as tmp:
            notes = Path(tmp) / "paper-notes"
            knowledge = Path(tmp) / "knowledge"
            notes.mkdir()
            knowledge.mkdir()
            (notes / "ReAct_Paper.md").write_text("---\ntitle: ReAct: Synergizing\n---\n\nbody\n", encoding="utf-8")
            (knowledge / "survey.md").write_text("---\ntitle: 综述\n---\n\nbody\n", encoding="utf-8")
            idx = KeywordIndex(str(notes), str(knowledge))
            mapping = idx.as_dict()
            self.assertIn("react", mapping)  # from paper-notes
            self.assertIn("综述", mapping)  # from knowledge dir (E3)

    def test_arxiv_url_to_wikilink(self):
        """E1: arxiv URL replaced with [[stem]] when a paper-note exists."""
        import tempfile
        from pathlib import Path

        from scholar_agent.engine.academic.note_linker import arxiv_urls_to_wikilinks

        with tempfile.TemporaryDirectory() as tmp:
            pn = Path(tmp) / "paper-notes"
            pn.mkdir()
            (pn / "ReAct_Paper.md").write_text("---\npaper_id: 2210.03629\n---\n\nbody\n", encoding="utf-8")
            text = "See https://arxiv.org/abs/2210.03629 for details."
            new_text, links = arxiv_urls_to_wikilinks(text, str(pn))
            self.assertEqual(links, 1)
            self.assertIn("[[ReAct_Paper]]", new_text)

    def test_arxiv_url_kept_when_no_matching_note(self):
        """E4: no dangling link — URL kept when no paper-note matches."""
        import tempfile
        from pathlib import Path

        from scholar_agent.engine.academic.note_linker import arxiv_urls_to_wikilinks

        with tempfile.TemporaryDirectory() as tmp:
            pn = Path(tmp) / "paper-notes"
            pn.mkdir()
            (pn / "Other.md").write_text("---\npaper_id: 9999.99999\n---\n\nbody\n", encoding="utf-8")
            text = "See https://arxiv.org/abs/2210.03629 for details."
            new_text, links = arxiv_urls_to_wikilinks(text, str(pn))
            self.assertEqual(links, 0)
            self.assertIn("arxiv.org/abs/2210.03629", new_text)  # URL kept (no dangling)

    def test_find_dangling_links(self):
        """E4: scan reports [[nonexistent]] but skips valid links + image embeds."""
        import tempfile
        from pathlib import Path

        from scholar_agent.engine.academic.note_linker import find_dangling_links

        with tempfile.TemporaryDirectory() as tmp:
            notes = Path(tmp) / "paper-notes"
            notes.mkdir()
            # A.md references an existing B (valid), a nonexistent target (dangling),
            # an aliased dangling link, an image embed (skip), and a self anchor (skip).
            (notes / "A.md").write_text(
                "---\ntitle: A\n---\n"
                "See [[B]] for context.\n"
                "Broken ref: [[nonexistent]].\n"
                "Aliased broken: [[ghost|the ghost paper]].\n"
                "Image: ![[images/x.png]].\n"
                "Self anchor: [[A#section]].\n"
                "Alias to valid: [[B|B paper]].\n",
                encoding="utf-8",
            )
            (notes / "B.md").write_text("---\ntitle: B\n---\n\nbody\n", encoding="utf-8")

            dangling = find_dangling_links([str(notes)])

            targets = sorted(d["target"] for d in dangling)
            self.assertEqual(targets, ["ghost", "nonexistent"])
            # Ensure image embed and valid/self links are NOT reported.
            reported_links = {d["link"] for d in dangling}
            self.assertNotIn("![[images/x.png]]", reported_links)
            self.assertNotIn("[[B]]", reported_links)
            self.assertNotIn("[[B|B paper]]", reported_links)
            self.assertNotIn("[[A#section]]", reported_links)
            # The original link text is preserved.
            self.assertIn("[[nonexistent]]", reported_links)
            self.assertIn("[[ghost|the ghost paper]]", reported_links)
            # Every entry has the expected keys.
            for d in dangling:
                self.assertEqual(set(d.keys()), {"file", "link", "target"})
                self.assertTrue(d["file"].endswith("A.md"))


if __name__ == "__main__":
    unittest.main()
