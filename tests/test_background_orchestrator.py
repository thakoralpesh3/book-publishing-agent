"""Unit tests for Background Publishing Orchestrator, multi-agent status tracking,
and sequential coordination with Aradhya, YouTube Shorts, and Social Media agents.
"""

import os
import sys
import json
import shutil
import tempfile
import datetime
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient

import config
from core.background_orchestrator import BackgroundPublishingOrchestrator
from ui.app import app


class TestBackgroundOrchestrator(unittest.TestCase):

    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp())
        self.tracker_file = self.temp_dir / "test_tracker.json"
        self.orchestrator = BackgroundPublishingOrchestrator(tracker_file=self.tracker_file)
        self.client = TestClient(app)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_01_tracker_initialization(self):
        """Verifies tracker file is initialized with proper default schema."""
        self.assertTrue(self.tracker_file.exists())
        data = self.orchestrator.get_tracker_data()
        self.assertEqual(data.get("runs_today_count"), 0)
        self.assertEqual(data.get("daily_limit"), 1)
        self.assertEqual(data.get("last_run_date"), "")
        self.assertTrue(self.orchestrator.is_daily_run_due())

    def test_02_daily_limit_quota_enforcement(self):
        """Verifies daily limit stops execution unless force is applied."""
        today_str = datetime.date.today().strftime("%Y-%m-%d")
        
        # Simulate completed run today
        data = self.orchestrator.get_tracker_data()
        data["last_run_date"] = today_str
        data["runs_today_count"] = 1
        data["daily_limit"] = 1
        self.tracker_file.write_text(json.dumps(data), encoding="utf-8")

        self.assertFalse(self.orchestrator.is_daily_run_due())

        # Attempt pipeline without force -> should be skipped cleanly (without triggering live queue)
        with patch("uploader.pending_queue.pending_queue.process_pending_queue", return_value={"dispatched_count": 0}):
            res = self.orchestrator.run_daily_publishing_pipeline(force=False)
        self.assertEqual(res.get("status"), "skipped")
        self.assertIn("Daily book limit reached", res.get("message", ""))

    def test_03_prerequisite_agents_detection(self):
        """Tests detection of external agent status."""
        status = self.orchestrator.check_prerequisite_agents_status()
        self.assertIn("youtube", status)
        self.assertIn("social", status)
        self.assertIn("aradhya", status)
        self.assertIn("prerequisites_finished", status)
        self.assertIn("publisher_daily_due", status)
        self.assertIsInstance(status["youtube"]["running"], bool)
        self.assertIsInstance(status["social"]["running"], bool)

    def test_04_select_daily_trend(self):
        """Tests autonomous selection of top daily trending book niches."""
        trend = self.orchestrator._select_daily_trend()
        self.assertIsNotNone(trend)
        self.assertTrue("title" in trend or "topic" in trend)
        self.assertIn("book_type", trend)

        # Test selecting specific category
        kids_trend = self.orchestrator._select_daily_trend(preferred_category="kids")
        self.assertEqual(kids_trend.get("category"), "kids")

    def test_04b_select_daily_trend_skips_generated_and_avoids_slug_collisions(self):
        """Verifies _select_daily_trend skips previously generated books (even when folder slug has underscores) and avoids disk overwrites."""
        temp_out = self.temp_dir / "out"
        (temp_out / "kids_drawing_book__step-by-step_cute_animals__dood").mkdir(parents=True, exist_ok=True)
        with patch("config.OUTPUT_DIR", temp_out):
            selected = self.orchestrator._select_daily_trend()
            self.assertNotEqual(selected.get("id"), "kids-drawing-animals-masterclass")

            # Also verify BookWriter never overwrites an existing slug folder
            from core.book_writer import BookWriter
            mock_engine = MagicMock()
            mock_engine.generate_book_outline.return_value = {
                "title": "Kids Drawing Book: Step-by-Step Cute Animals, Doodles, Simple Shapes and Practice Canvases",
                "subtitle": "Sub",
                "chapters": [{"chapter_number": 1, "title": "Ch1", "key_takeaways": ["k"]}]
            }
            mock_engine.generate_front_and_back_matter.return_value = {"dedication": "d", "preface": "p", "author_bio": "b", "review_cta": "r"}
            mock_engine.generate_chapter_content.return_value = "# Chapter 1\nBody"
            writer = BookWriter(mock_engine)
            res = writer.create_book(topic="Cute animals drawing", target_chapters=1, book_type="activity_drawing", trend_id="kids-drawing-animals-masterclass")
            self.assertNotEqual(res["slug"], "kids_drawing_book__step-by-step_cute_animals__dood")
            self.assertTrue(res["slug"].endswith("_2"))
            self.assertEqual(res.get("trend_id"), "kids-drawing-animals-masterclass")

    def test_04c_select_daily_trend_scouts_fresh_trends_when_exhausted(self):
        """Verifies live scouting with exclude_topics is triggered when local/default trends are exhausted."""
        temp_out = self.temp_dir / "out_empty"
        temp_out.mkdir(parents=True, exist_ok=True)
        today_utc = __import__("datetime").datetime.now(__import__("datetime").timezone.utc).strftime("%Y-%m-%d")
        fresh_trend = {
            "id": f"space-doodles-{today_utc}",
            "title": "Outer Space Doodles for Creative Kids",
            "topic": "Space drawing book",
            "category": "kids",
            "book_type": "activity_drawing",
            "suggested_trim_size": "8.5x11",
            "suggested_chapters": 5,
            "scouted_date": today_utc,
            "demand_score": 99
        }
        with patch("config.OUTPUT_DIR", temp_out):
            with patch("core.trend_radar.TrendRadar.scout_live_trends", return_value={"status": "success", "trends": [fresh_trend]}) as mock_scout:
                with patch("core.trend_radar.TrendRadar.get_trends", side_effect=[[], [], [fresh_trend]]):
                    picked = self.orchestrator._select_daily_trend(preferred_category="kids", allow_live_scout=True)
                    mock_scout.assert_called_once()
                    self.assertEqual(picked.get("id"), fresh_trend["id"])

    @patch("core.background_orchestrator.GeminiBookEngine")
    @patch("core.background_orchestrator.BookWriter")
    @patch("core.background_orchestrator.ManuscriptCompiler")
    @patch("core.background_orchestrator.CoverGenerator")
    @patch("core.background_orchestrator.MetadataEngine")
    @patch("core.background_orchestrator.CatalogExporter")
    def test_05_mocked_autonomous_pipeline_execution(
        self, mock_exporter_cls, mock_meta_cls, mock_cover_cls, mock_comp_cls, mock_writer_cls, mock_engine_cls
    ):
        """Tests complete pipeline flow with mock generators and tracker persistence."""
        today_str = datetime.date.today().strftime("%Y-%m-%d")
        slug = "autonomous_rich_test_book"
        book_dir = self.temp_dir / slug
        book_dir.mkdir(parents=True, exist_ok=True)

        # Setup mocks
        mock_writer = mock_writer_cls.return_value
        mock_writer.create_book.return_value = {
            "title": "Autonomous Wealth Mastery",
            "subtitle": "Daily Systems",
            "author": "Antigravity AI",
            "publisher": "Autonomous Press",
            "slug": slug,
            "book_dir": str(book_dir),
            "chapters": [{"title": "Ch 1", "sections": [{"title": "S1", "content": "Text"}]}]
        }

        mock_comp = mock_comp_cls.return_value
        mock_comp.compile_pdf.return_value = {"page_count": 52, "pdf_path": str(book_dir / "manuscript_interior.pdf")}

        mock_cover = mock_cover_cls.return_value
        mock_cover.generate_full_wrap_pdf.return_value = {"cover_wrap_pdf": str(book_dir / "cover_full_wrap.pdf")}

        mock_meta = mock_meta_cls.return_value
        mock_meta.generate_all_metadata.return_value = {"book_details": {"title": "Autonomous Wealth Mastery"}}

        mock_exporter = mock_exporter_cls.return_value
        mock_exporter.export_all.return_value = {
            "flipkart_excel": str(book_dir / "flipkart.xlsx"),
            "amazon_markdown": str(book_dir / "amazon.md")
        }

        # Run pipeline without touching live pending_uploads.json / browsers
        with patch("uploader.pending_queue.pending_queue.process_startup_stored_contents", return_value={"dispatched_count": 0}):
            with patch("uploader.pending_queue.pending_queue.process_pending_queue", return_value={"dispatched_count": 0}):
                res = self.orchestrator.run_daily_publishing_pipeline(force=True, custom_topic="Mastering Autonomous Wealth")
        self.assertEqual(res.get("status"), "completed")
        self.assertEqual(res.get("book_slug"), slug)

        # Check tracker state
        tracker_data = self.orchestrator.get_tracker_data()
        self.assertEqual(tracker_data.get("last_run_date"), today_str)
        self.assertEqual(tracker_data.get("runs_today_count"), 1)
        self.assertEqual(tracker_data.get("last_book_slug"), slug)
        self.assertGreaterEqual(len(tracker_data.get("history", [])), 1)

    @patch.object(BackgroundPublishingOrchestrator, "run_daily_publishing_pipeline")
    def test_06_fastapi_background_endpoints(self, mock_run_pipeline):
        """Tests /api/background/status and /api/background/run endpoints."""
        mock_run_pipeline.return_value = {"status": "completed"}
        status_resp = self.client.get("/api/background/status")
        self.assertEqual(status_resp.status_code, 200)
        sdata = status_resp.json()
        self.assertEqual(sdata.get("status"), "success")
        self.assertIn("tracker", sdata)
        self.assertIn("prerequisites", sdata)

        # Test trigger endpoint
        run_resp = self.client.post("/api/background/run", json={"force": False})
        self.assertEqual(run_resp.status_code, 200)
        rdata = run_resp.json()
        self.assertEqual(rdata.get("status"), "queued")

    def test_07_youtube_publisher_bridge_integration(self):
        """Verifies youtube-agent/core/publisher_bridge module works cleanly."""
        import importlib.util
        bridge_path = Path("/home/alpesh/youtube-agent/core/publisher_bridge.py")
        if not bridge_path.exists():
            self.skipTest("youtube-agent not present in this environment (external local project)")
            return
        self.assertTrue(bridge_path.exists())
        spec = importlib.util.spec_from_file_location("yt_bridge", bridge_path)
        bridge = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bridge)
        self.assertTrue(bridge.PUBLISHER_SCRIPT.exists())
        ready = bridge.is_publisher_ready_to_run(force=True)
        self.assertTrue(ready)

    def test_08_jarvis_publisher_commander_integration(self):
        """Verifies jarvis-agent/core/publisher_commander module loads and functions."""
        import importlib.util
        jarvis_path = Path("/home/alpesh/jarvis-agent")
        comm_path = jarvis_path / "core" / "publisher_commander.py"
        if not comm_path.exists():
            self.skipTest("jarvis-agent not present in this environment (external local project)")
            return
        self.assertTrue(comm_path.exists())
        
        # Add jarvis path so relative imports within jarvis-agent work
        sys.path.insert(0, str(jarvis_path))
        try:
            spec = importlib.util.spec_from_file_location("jarvis_pub_comm", comm_path)
            pub_mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(pub_mod)
            commander = pub_mod.PublisheRCommander()
            status = commander.get_schedule_status()
            self.assertIsInstance(status, dict)
            self.assertIn("last_status", status)
        finally:
            if str(jarvis_path) in sys.path:
                sys.path.remove(str(jarvis_path))


if __name__ == "__main__":
    unittest.main()
