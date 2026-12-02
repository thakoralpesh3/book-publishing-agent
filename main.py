"""Main Entry Point for PublisheR AI
Run either the Web Studio UI or CLI commands for book generation & upload assistance.
"""

import sys
import argparse
import webbrowser
import logging
from pathlib import Path
from typing import Optional, List, Dict, Any

import uvicorn

import config
from core.gemini_engine import GeminiBookEngine
from core.book_writer import BookWriter
from core.manuscript_compiler import ManuscriptCompiler
from core.cover_generator import CoverGenerator
from core.metadata_engine import MetadataEngine
from core.catalog_exporter import CatalogExporter
from core.trend_radar import TrendRadar
from uploader.kdp_assistant import KDPAssistant
from uploader.flipkart_assistant import FlipkartAssistant

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("PublisheR")

def run_generate_cli(
    topic: str,
    chapters: int = 5,
    author: str = config.DEFAULT_AUTHOR_NAME,
    publisher: str = config.DEFAULT_PUBLISHER_NAME,
    trim_size: str = "6x9",
    book_type: str = "auto",
    audience: str = "General Reader",
    upload: str = "none"
):
    # Auto-detect book type
    if book_type == "auto":
        if any(k in topic.lower() for k in ["drawing", "draw", "coloring", "doodle", "tracing", "sketch"]):
            book_type = "activity_drawing"
        else:
            book_type = "standard"

    # Adaptive trim size: Kids activity and drawing books standard is 8.5x11
    if book_type == "activity_drawing" and trim_size == "6x9":
        trim_size = "8.5x11"

    logger.info(f"Starting generation for topic: '{topic}' [Type: {book_type}, Trim: {trim_size}]")
    engine = GeminiBookEngine()
    writer = BookWriter(engine)
    compiler = ManuscriptCompiler(trim_size=trim_size)
    cover_gen = CoverGenerator(trim_size=trim_size)
    meta_engine = MetadataEngine(engine)
    exporter = CatalogExporter()

    print(f"\n[1/5] Drafting {book_type.replace('_', ' ')} blueprint & chapters with Gemini...")
    book_data = writer.create_book(
        topic=topic,
        target_audience=audience,
        target_chapters=chapters,
        custom_author=author,
        custom_publisher=publisher,
        book_type=book_type
    )
    book_dir = Path(book_data["book_dir"])
    print(f"Manuscript drafted: {book_data['title']} ({book_data['total_words']} words, {book_data['estimated_pages']} est pages)")


    print("\n[2/5] Compiling print-ready interior PDF (ReportLab)...")
    pdf_res = compiler.compile_pdf(
        book_data=book_data,
        output_path=book_dir / "manuscript_interior.pdf"
    )
    final_pages = pdf_res["page_count"]
    print(f"PDF compiled: {pdf_res['pdf_path']} ({final_pages} pages)")

    print("\n[3/5] Generating front cover graphic & full-wrap print PDF...")
    front_jpg = book_dir / "cover_front.jpg"
    cover_gen.generate_front_cover_image(
        title=book_data["title"],
        subtitle=book_data.get("subtitle", ""),
        author=book_data["author"],
        output_path=front_jpg
    )
    wrap_res = cover_gen.generate_full_wrap_pdf(
        book_data=book_data,
        page_count=final_pages,
        front_cover_img_path=front_jpg,
        output_pdf_path=book_dir / "cover_full_wrap.pdf"
    )
    print(f"Cover wrap generated (Spine width: {wrap_res['spine_width_inches']} in)")

    print("\n[4/5] Generating Amazon KDP and Flipkart Seller Hub metadata...")
    dossier = meta_engine.generate_all_metadata(book_data, page_count=final_pages)

    print("\n[5/5] Exporting Flipkart bulk catalog (.xlsx) & Amazon listing dossier (.md)...")
    export_files = exporter.export_all(book_dir, dossier)

    print("\n" + "="*70)
    print("✨ BOOK & LISTINGS SUCCESSFULLY GENERATED! ✨")
    print("="*70)
    print(f"📁 Output Directory:      {book_dir.resolve()}")
    print(f"📄 Interior PDF:          {pdf_res['pdf_path']}")
    print(f"🎨 Full-Wrap Cover PDF:   {wrap_res['cover_wrap_pdf']}")
    print(f"📊 Flipkart Bulk Excel:   {export_files['flipkart_excel']}")
    print(f"📝 Amazon Listing Sheet:  {export_files['amazon_markdown']}")

    from core.preflight_validator import PreflightValidator
    validator = PreflightValidator(book_dir)
    audit = validator.run_full_audit()
    print(f"🛡️ Zero-Mistake Audit:    {audit.get('compliance_score')} ({audit.get('passed_checks_count')}/25 Checks Passed)")
    print("="*70 + "\n")

    # Post-generation upload if requested
    if upload and upload.lower() != "none":
        print("="*70)
        print(f"🚀 INITIATING POST-GENERATION UPLOAD ({upload.upper()})...")
        print("="*70)
        if upload.lower() in ["kdp", "amazon", "both"]:
            print("\nLaunching Amazon KDP Upload Assistant...")
            try:
                kdp = KDPAssistant()
                res = kdp.launch_assisted_session(book_dir, headless=True)
                if res.get("status") in ["failed", "error"]:
                    from uploader.pending_queue import pending_queue
                    pending_queue.add_or_update(
                        slug=book_dir.name,
                        platform="kdp",
                        error_reason=res.get("message", "KDP upload failed"),
                        title=book_data.get("title")
                    )
                    print(f"💾 Content saved! Preserved {book_dir.name} in pending queue for auto-retry on agent restart.")
            except Exception as e:
                from uploader.pending_queue import pending_queue
                pending_queue.add_or_update(
                    slug=book_dir.name,
                    platform="kdp",
                    error_reason=str(e),
                    title=book_data.get("title")
                )
                print(f"💾 Content saved! Upload interrupted ({e}). Preserved in pending queue for auto-retry on agent restart.")

        if upload.lower() in ["flipkart", "both"]:
            print("\nLaunching Flipkart Seller Hub Assistant...")
            try:
                fk = FlipkartAssistant()
                res = fk.launch_assisted_session(book_dir, headless=True)
                if res.get("status") in ["failed", "error"]:
                    from uploader.pending_queue import pending_queue
                    pending_queue.add_or_update(
                        slug=book_dir.name,
                        platform="flipkart",
                        error_reason=res.get("message", "Flipkart upload failed"),
                        title=book_data.get("title")
                    )
                    print(f"💾 Content saved! Preserved {book_dir.name} in pending queue for auto-retry on agent restart.")
            except Exception as e:
                from uploader.pending_queue import pending_queue
                pending_queue.add_or_update(
                    slug=book_dir.name,
                    platform="flipkart",
                    error_reason=str(e),
                    title=book_data.get("title")
                )
                print(f"💾 Content saved! Upload interrupted ({e}). Preserved in pending queue for auto-retry on agent restart.")

def _open_browser_after_healthy(url: str, port: int):
    """Waits until FastAPI is healthy before opening the browser to prevent 'Unable to connect' error."""
    import time
    import urllib.request
    for _ in range(40):
        time.sleep(0.3)
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{port}/api/health", headers={"User-Agent": "HealthChecker/1.0"})
            with urllib.request.urlopen(req, timeout=1.0) as resp:
                if resp.status == 200:
                    time.sleep(0.5)
                    try:
                        # Prefer opening directly in default desktop browser
                        import subprocess
                        if Path("/usr/bin/firefox").exists():
                            subprocess.Popen(["firefox", "--new-window", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                        else:
                            webbrowser.open(url)
                    except Exception:
                        webbrowser.open(url)
                    return
        except Exception:
            pass

def run_server(port: int = 8550, open_browser: bool = True, with_mobile_tunnel: bool = True):
    import socket
    import subprocess
    import threading

    url = f"http://127.0.0.1:{port}"
    print("\n" + "="*70)
    print(f"🚀 PublisheR AI Web Studio launching on: {url}")
    print("="*70 + "\n")

    # Check if port is already running
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        if s.connect_ex(("127.0.0.1", port)) == 0:
            import urllib.request
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1.0) as resp:
                    if resp.status == 200:
                        print(f"✅ Studio is already running and healthy on {url}!")
                        if open_browser:
                            webbrowser.open(url)
                        return
            except Exception:
                print(f"Port {port} is occupied by an unresponsive process. Freeing port...")
                subprocess.run(["fuser", "-k", f"{port}/tcp"], stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
                import time
                time.sleep(1)

    if open_browser:
        t = threading.Thread(target=_open_browser_after_healthy, args=(url, port), daemon=True)
        t.start()

    # Launch mobile tunnel in background if requested
    if with_mobile_tunnel:
        def _start_tunnel_async():
            try:
                from mobile_gateway import MobileGatewayWatchdog
                gw = MobileGatewayWatchdog(port=port)
                # Wait 3 seconds for server to bind
                import time
                time.sleep(3)
                gw.start_tunnel()
            except Exception as e:
                logger.debug(f"Mobile tunnel background init: {e}")
        t_tunnel = threading.Thread(target=_start_tunnel_async, daemon=True)
        t_tunnel.start()

    uvicorn.run("ui.app:app", host="0.0.0.0", port=port, reload=False)

def run_trends_cli(category: Optional[str] = None, query: Optional[str] = None):
    radar = TrendRadar()
    trends = radar.get_trends(category=category, search_query=query)
    print("\n" + "="*80)
    print("🔥 DAILY TREND RADAR — Top Amazon & Flipkart Book Niches 🔥")
    print("="*80)
    for idx, t in enumerate(trends, 1):
        print(f"\n[{idx}] {t.get('title')}")
        print(f"    ID:           {t.get('id')}")
        print(f"    Category:     {t.get('category_name')} ({t.get('category')}) | Badge: {t.get('badge', 'Bestseller')}")
        print(f"    Format:       {t.get('book_type')} | Trim: {t.get('suggested_trim_size')} | Chapters: {t.get('suggested_chapters', 5)}")
        print(f"    Demand:       {t.get('demand_score')}/100 | Competition: {t.get('competition_score')} | Profit: {t.get('profit_potential')}")
        print(f"    Audience:     {t.get('target_audience')}")
        if t.get('amazon_signals'):
            print(f"    Amazon:       {t['amazon_signals'][0]}")
        if t.get('flipkart_signals'):
            print(f"    Flipkart:     {t['flipkart_signals'][0]}")
    print("\n" + "="*80)
    print("💡 To generate a book from any trend above, run:")
    print("   python3 main.py generate --trend <ID>\n")

def run_refresh_trends_cli():
    print("\n🔍 Scouting live trends across Amazon and Flipkart via Gemini...")
    radar = TrendRadar()
    res = radar.scout_live_trends()
    print(f"✅ Refresh status: {res.get('status')} | Total trends active: {res.get('count', 0)}\n")

def main():
    parser = argparse.ArgumentParser(description="PublisheR AI — Amazon & Flipkart Publishing Agent")
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # Serve command
    serve_p = subparsers.add_parser("serve", help="Launch Web Studio Dashboard")
    serve_p.add_argument("--port", type=int, default=8550, help="Port to listen on (default: 8550)")
    serve_p.add_argument("--no-browser", action="store_true", help="Do not open browser automatically")

    # Trends command
    trends_p = subparsers.add_parser("trends", help="View daily trending book niches on Amazon & Flipkart")
    trends_p.add_argument("--category", "-c", type=str, default=None, choices=["all", "kids", "wealth", "mindset", "tech", "health"], help="Filter by niche category")
    trends_p.add_argument("--query", "-q", type=str, default=None, help="Search trends by keyword")

    # Refresh Trends command
    subparsers.add_parser("refresh-trends", help="Scout fresh daily trends from Amazon & Flipkart via Gemini")

    # Generate command
    gen_p = subparsers.add_parser("generate", help="Generate book and listings via CLI")
    gen_p.add_argument("pos_topic", nargs="?", default=None, help="Book topic or concept (positional)")
    gen_p.add_argument("--topic", type=str, default=None, help="Book topic or concept")
    gen_p.add_argument("--trend", type=str, default=None, help="ID of trend from trend radar to generate")
    gen_p.add_argument("--book-type", type=str, default="auto", choices=["auto", "standard", "activity_drawing", "workbook_journal"], help="Book structure type")
    gen_p.add_argument("--chapters", type=int, default=5, help="Number of chapters (default: 5)")
    gen_p.add_argument("--author", type=str, default=config.DEFAULT_AUTHOR_NAME, help="Author name")
    gen_p.add_argument("--publisher", type=str, default=config.DEFAULT_PUBLISHER_NAME, help="Publisher name")
    gen_p.add_argument("--trim-size", type=str, default="6x9", choices=["6x9", "5.5x8.5", "8.5x11"], help="Trim size")
    gen_p.add_argument("--upload", type=str, choices=["none", "kdp", "flipkart", "both"], default="none", help="Immediately launch upload assistant after generation")

    # Background execution commands
    bg_p = subparsers.add_parser("run-background", help="Run daily publishing pipeline autonomously in background")
    bg_p.add_argument("--force", action="store_true", help="Force execution even if daily quota is reached")
    bg_p.add_argument("--category", type=str, default=None, help="Preferred trend category (kids, wealth, etc.)")
    bg_p.add_argument("--topic", type=str, default=None, help="Custom topic override")
    bg_p.add_argument("--auto-upload", type=str, choices=["none", "kdp", "flipkart", "both"], default="none", help="Auto upload to platform after generation")

    watch_p = subparsers.add_parser("watch-and-run", help="Watch for Aradhya, YouTube & Social agents completion, then execute")
    watch_p.add_argument("--poll-interval", type=int, default=15, help="Poll interval in seconds (default: 15)")
    watch_p.add_argument("--timeout", type=int, default=1800, help="Max wait timeout in seconds (default: 1800)")

    # Validate command
    val_p = subparsers.add_parser("validate", help="Validate Flipkart listing data")
    val_p.add_argument("--slug", type=str, required=True, help="Book slug")


    # Upload commands
    kdp_p = subparsers.add_parser("upload-kdp", help="Launch Amazon KDP Playwright assistant")
    kdp_p.add_argument("--slug", type=str, required=True, help="Book slug")

    fk_p = subparsers.add_parser("upload-flipkart", help="Launch Flipkart Seller Hub assistant")
    fk_p.add_argument("--slug", type=str, required=True, help="Book slug")

    # Pending upload commands
    pending_p = subparsers.add_parser("pending-uploads", help="View saved pending/failed uploads awaiting retry")
    pending_p.add_argument("--json", action="store_true", help="Output raw JSON")

    retry_p = subparsers.add_parser("retry-pending", help="Retry pending uploads when platforms are online")
    retry_p.add_argument("--slug", type=str, default=None, help="Specific book slug to retry")
    retry_p.add_argument("--force", action="store_true", help="Force retry bypassing backoff timer")

    # Git sync commands
    sync_p = subparsers.add_parser("git-sync", help="Synchronize and push changes to GitHub")
    sync_p.add_argument("-m", "--message", type=str, default=None, help="Commit message")
    sync_p.add_argument("--pull", action="store_true", help="Pull upstream before pushing")

    status_p = subparsers.add_parser("git-status", help="Show GitHub cloud synchronization status")

    watch_git_p = subparsers.add_parser("watch-git", help="Run 24/7 autonomous Antigravity-to-GitHub auto-sync watcher")
    watch_git_p.add_argument("--debounce", type=float, default=10.0, help="Debounce seconds before committing (default: 10.0)")

    # Schedule commands (8-hour interval & daily anchor)
    sched_p = subparsers.add_parser("schedule", help="Manage 8-hour recurring and startup auto-publishing schedule")
    sched_sub = sched_p.add_subparsers(dest="schedule_action")
    sched_sub.add_parser("status", help="Show current schedule status, countdown, and prerequisite state")
    sched_sub.add_parser("run-now", help="Trigger scheduled publishing pipeline immediately")
    sched_sub.add_parser("enable", help="Enable scheduled auto-publishing")
    sched_sub.add_parser("disable", help="Disable scheduled auto-publishing")

    set_p = sched_sub.add_parser("set", help="Update schedule settings")
    set_p.add_argument("--interval", type=float, default=None, help="Recurring interval in hours (default: 8.0)")
    set_p.add_argument("--time", type=str, default=None, help="Daily target anchor time (e.g. 23:30)")
    set_p.add_argument("--upload", type=str, choices=["none", "kdp", "flipkart", "both"], default=None, help="Target upload platform")
    set_p.add_argument("--category", type=str, default=None, help="Trend category override")
    set_p.add_argument("--startup-wait", type=str, choices=["true", "false"], default=None, help="Wait for YouTube & Social agents on startup")

    # Startup sentry command
    sentry_p = subparsers.add_parser("startup-sentry", help="Run background sentry waiting for YouTube & Social agents, then generate & post")
    sentry_p.add_argument("--poll-interval", type=int, default=15, help="Poll interval in seconds (default: 15)")
    sentry_p.add_argument("--timeout", type=int, default=3600, help="Max wait timeout in seconds (default: 3600)")
    sentry_p.add_argument("--auto-upload", type=str, choices=["none", "kdp", "flipkart", "both"], default="both", help="Auto upload platform")
    sentry_p.add_argument("--force", action="store_true", help="Force run bypassing 8-hour cooldown")

    args = parser.parse_args()

    if args.command == "serve" or args.command is None:
        port = getattr(args, "port", 8550)
        no_b = getattr(args, "no_browser", False)
        run_server(port=port, open_browser=not no_b)

    elif args.command == "trends":
        run_trends_cli(category=args.category, query=args.query)

    elif args.command == "refresh-trends":
        run_refresh_trends_cli()

    elif args.command == "generate":
        topic = args.topic or args.pos_topic
        chapters = args.chapters
        trim_size = args.trim_size
        book_type = args.book_type
        audience = "General Reader"

        if args.trend:
            radar = TrendRadar()
            trend_obj = radar.get_trend_by_id(args.trend)
            if not trend_obj:
                print(f"❌ Error: Trend ID '{args.trend}' not found. Run 'python3 main.py trends' to see available trends.")
                return
            topic = topic or trend_obj.get("topic") or trend_obj.get("title")
            audience = trend_obj.get("target_audience", audience)
            if book_type == "auto":
                book_type = trend_obj.get("book_type", "auto")
            if trim_size == "6x9" and trend_obj.get("suggested_trim_size"):
                trim_size = trend_obj.get("suggested_trim_size")
            if args.chapters == 5 and trend_obj.get("suggested_chapters"):
                chapters = trend_obj.get("suggested_chapters")

        if not topic:
            print("❌ Error: Must specify --topic or --trend <ID>. Run 'python3 main.py trends' to see ideas.")
            return

        run_generate_cli(
            topic=topic,
            chapters=chapters,
            author=args.author,
            publisher=args.publisher,
            trim_size=trim_size,
            book_type=book_type,
            audience=audience,
            upload=getattr(args, "upload", "none")
        )

    elif args.command == "run-background":
        from core.background_orchestrator import BackgroundPublishingOrchestrator
        from core.daily_scheduler import daily_scheduler
        sched_cfg = daily_scheduler.get_config()
        interval_h = float(sched_cfg.get("interval_hours", 0.0))
        orchestrator = BackgroundPublishingOrchestrator()
        result = orchestrator.run_daily_publishing_pipeline(
            force=args.force,
            category=args.category,
            custom_topic=args.topic,
            auto_upload=getattr(args, "auto_upload", "none"),
            min_interval_hours=interval_h
        )
        print(f"\nBackground Pipeline Result: {result.get('status')}")
        if result.get("book_slug"):
            print(f"Book Generated: {result.get('title')} ({result.get('book_slug')})")
            print(f"Output Directory: {result.get('output_dir')}")
        elif result.get("message"):
            print(f"Notice: {result.get('message')}")

    elif args.command == "watch-and-run":
        from core.background_orchestrator import BackgroundPublishingOrchestrator
        orchestrator = BackgroundPublishingOrchestrator()
        result = orchestrator.watch_and_run(
            poll_interval_seconds=args.poll_interval,
            max_wait_seconds=args.timeout
        )
        print(f"\nWatch and Run Result: {result.get('status')}")

    elif args.command == "validate":
        from core.preflight_validator import PreflightValidator
        book_dir = config.OUTPUT_DIR / args.slug
        if not book_dir.exists():
            print(f"❌ Error: Book directory not found: {book_dir}")
            return
        validator = PreflightValidator(book_dir)
        res = validator.run_full_audit()

        print("\n" + "="*75)
        print("🛡️  PUBLISHER AI — ZERO-MISTAKE PRE-FLIGHT PUBLISHING AUDIT  🛡️")
        print("="*75)
        status_str = "✅ ZERO-MISTAKE CERTIFIED" if res.get("zero_mistake_certified") else "⚠️ COMPLIANCE ATTENTION NEEDED"
        print(f"Status:             {status_str}")
        print(f"Compliance Score:   {res.get('compliance_score')} ({res.get('passed_checks_count')}/{res.get('total_checks_count')} checks passed)")
        readiness = res.get("platform_readiness", {})
        print(f"Amazon KDP Ready:   {'YES [✓]' if readiness.get('amazon_kdp_ready') else 'NO [✗]'}")
        print(f"Flipkart Ready:     {'YES [✓]' if readiness.get('flipkart_ready') else 'NO [✗]'}")
        print(f"POD Ready:          {'YES [✓]' if readiness.get('pod_aggregators_ready') else 'NO [✗]'}")
        print("-" * 75)

        print("\n[Passed Checks]:")
        for c in res.get("passed_checks", []):
            print(f"  [✓] {c.get('check')}: {c.get('detail')}")

        if res.get("warnings"):
            print("\n[Warnings]:")
            for w in res.get("warnings"):
                print(f"  [!] {w}")

        if res.get("issues"):
            print("\n[Blocking Issues]:")
            for err in res.get("issues"):
                print(f"  [✗] {err}")
        print("="*75 + "\n")

    elif args.command == "upload-kdp":
        book_dir = config.OUTPUT_DIR / args.slug
        assistant = KDPAssistant()
        res = assistant.launch_assisted_session(book_dir, headless=True)
        print("\nKDP Assistant Result:", res["status"])

    elif args.command == "upload-flipkart":
        book_dir = config.OUTPUT_DIR / args.slug
        assistant = FlipkartAssistant()
        res = assistant.launch_assisted_session(book_dir, headless=True)
        print("\nFlipkart Assistant Result:", res["status"])

    elif args.command == "pending-uploads":
        from uploader.pending_queue import pending_queue
        items = pending_queue.list_items()
        if getattr(args, "json", False):
            import json
            print(json.dumps(items, indent=2))
            return

        print("\n" + "=" * 75)
        print("💾  PUBLISHER AI — PENDING & OFFLINE UPLOAD QUEUE  💾")
        print("=" * 75)
        if not items:
            print("✅ No pending uploads. All book publications are completed and up to date!\n")
            return

        print(f"Total Pending Items: {len(items)}\n")
        for idx, it in enumerate(items, 1):
            plat_icon = "📦 Amazon KDP" if it["platform"] == "kdp" else "🛒 Flipkart"
            print(f"{idx}. [{plat_icon}] {it.get('title')} (slug: {it.get('slug')})")
            print(f"   Status:        {it.get('status').upper()} (Retry attempt #{it.get('retry_count')})")
            print(f"   Error Reason:  {it.get('error_reason')}")
            print(f"   Saved At:      {it.get('created_at')}")
            artifacts = it.get("artifacts", {})
            int_pdf = "✓" if artifacts.get("interior_pdf") else "✗"
            cov_pdf = "✓" if artifacts.get("cover_pdf") else "✗"
            print(f"   Saved Assets:  Interior PDF [{int_pdf}] | Cover Wrap [{cov_pdf}]")
            print("-" * 75)
        print("💡 Run 'python3 main.py retry-pending' to retry all when platforms are online.\n")

    elif args.command == "retry-pending":
        from uploader.pending_queue import pending_queue
        health = pending_queue.check_platform_health()
        print("\nChecking platform health...")
        for p, h in health.items():
            print(f"  [{'✓' if h else '✗'}] {p.upper()}: {'Online & Reachable' if h else 'Unreachable'}")

        print("\nProcessing pending upload queue...")
        res = pending_queue.process_pending_queue(force=args.force)
        if res.get("status") == "empty":
            print("✅ No pending uploads to process.")
        else:
            print(f"🚀 Dispatched {res.get('dispatched_count', 0)} upload job(s):")
            for d in res.get("dispatched", []):
                print(f"  • {d['slug']} ({d['platform'].upper()}) -> Job ID: {d['job_id']}")
            for s in res.get("skipped", []):
                print(f"  • {s['slug']}: Skipped ({s['reason']})")
        print()

    elif args.command == "git-sync":
        from core.git_manager import GitManager
        gm = GitManager()
        res = gm.sync(message=args.message, pull_first=args.pull)
        if res.get("success"):
            print(f"✅ {res.get('message')}")
            if res.get("last_commit"):
                lc = res["last_commit"]
                print(f"📌 Latest Commit: {lc.get('hash')} - \"{lc.get('message')}\" by {lc.get('author')}")
        else:
            print(f"❌ Error: {res.get('error')}")

    elif args.command == "git-status":
        from core.git_manager import GitManager
        gm = GitManager()
        status = gm.get_status()
        print(f"📦 Branch: {status.get('branch')}")
        print(f"🌐 Remote: {status.get('remote_url') or 'None'}")
        print(f"📊 Changes: {status.get('total_changes', 0)} files")
        if status.get("changed_files"):
            for cf in status["changed_files"]:
                print(f"  [{cf['status']}] {cf['path']}")
        if status.get("last_commit"):
            lc = status["last_commit"]
            print(f"📌 Last Commit: {lc.get('hash')} - {lc.get('message')} ({lc.get('date')})")

    elif args.command == "watch-git":
        import time
        from core.git_watcher import GitAutoSyncWatcher
        debounce = getattr(args, "debounce", 10.0)
        print(f"\n===========================================================================")
        print(f"👀  PUBLISHER AI — AUTONOMOUS ANTIGRAVITY GIT AUTO-SYNC WATCHER  👀")
        print(f"===========================================================================")
        print(f"Listening for filesystem edits across repository...")
        print(f"Debounce Window: {debounce}s | Press Ctrl+C to stop.\n")
        watcher = GitAutoSyncWatcher(debounce_seconds=debounce)
        watcher.start()
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            watcher.stop()
            print("\nGit watcher stopped cleanly.")

    elif args.command == "schedule":
        from core.daily_scheduler import daily_scheduler
        action = getattr(args, "schedule_action", "status") or "status"

        if action == "status":
            st = daily_scheduler.get_status()
            nr = st.get("next_run", {})
            pr = st.get("prerequisites", {})
            print("\n" + "=" * 75)
            print("⏰  PUBLISHER AI — AUTONOMOUS 8-HOUR & STARTUP PUBLISHING SCHEDULE  ⏰")
            print("=" * 75)
            print(f"Status:             {'🟢 ENABLED' if st.get('enabled') else '🔴 DISABLED'}")
            print(f"Interval Cycle:     Every {st.get('interval_hours')} Hours")
            print(f"Daily Anchor Time:  {st.get('scheduled_time')} IST")
            print(f"Auto-Upload Target: {st.get('auto_upload', 'both').upper()} (Amazon KDP + Flipkart)")
            print(f"Startup Sync:       {'YES (Waits for YouTube & Social agents)' if st.get('startup_prereq_wait') else 'NO'}")
            print("-" * 75)
            print(f"Next Run:           {nr.get('target_run_iso')} ({nr.get('countdown_human')})")
            print(f"Last Run:           {st.get('last_run_timestamp') or 'None'} [Status: {st.get('last_run_status') or 'None'}]")
            if st.get("last_book_title"):
                print(f"Last Book:          {st.get('last_book_title')} ({st.get('last_book_slug')})")
            print("-" * 75)
            print("Prerequisite Agent Readiness:")
            yt = pr.get("youtube", {})
            sc = pr.get("social", {})
            print(f"  • YouTube Shorts: Running={'YES' if yt.get('running') else 'NO'} | Completed Today={'YES [✓]' if yt.get('completed_today') else 'NO'}")
            print(f"  • Social Stories: Running={'YES' if sc.get('running') else 'NO'} | Completed Today={'YES [✓]' if sc.get('completed_today') else 'NO'}")
            print(f"  • Prerequisites Finished: {'YES [✓]' if pr.get('prerequisites_finished') else 'PENDING / RUNNING'}")
            print("=" * 75 + "\n")

        elif action == "run-now":
            print("\n🚀 Triggering scheduled publishing & posting pipeline immediately...")
            res = daily_scheduler.execute_daily_pipeline(force=True)
            print(f"\nExecution Result: {res.get('status')}")
            if res.get("title"):
                print(f"Book Published: {res.get('title')} ({res.get('slug')})")
                print(f"Interior PDF:   {res.get('pdf_interior')}")
                print(f"Cover Wrap:     {res.get('cover_wrap_pdf')}")
                print(f"Auto-Upload:    {res.get('upload_job_ids') or res.get('upload_job_id')}")

        elif action == "enable":
            daily_scheduler.update_config(enabled=True)
            print("✅ Scheduled auto-publishing enabled.")

        elif action == "disable":
            daily_scheduler.update_config(enabled=False)
            print("⏸️ Scheduled auto-publishing disabled.")

        elif action == "set":
            sw = None
            if args.startup_wait is not None:
                sw = args.startup_wait.lower() == "true"
            daily_scheduler.update_config(
                interval_hours=args.interval,
                scheduled_time=args.time,
                auto_upload=args.upload,
                category=args.category,
                startup_prereq_wait=sw
            )
            print("✅ Schedule settings updated successfully:")
            st = daily_scheduler.get_status()
            print(f"  Interval:    Every {st.get('interval_hours')} Hours")
            print(f"  Anchor Time: {st.get('scheduled_time')} IST")
            print(f"  Auto-Upload: {st.get('auto_upload').upper()}")

    elif args.command == "startup-sentry":
        from core.background_orchestrator import BackgroundPublishingOrchestrator
        orch = BackgroundPublishingOrchestrator()
        print("\n" + "=" * 75)
        print("🛡️  PUBLISHER AI — STARTUP PREREQUISITE SENTRY  🛡️")
        print("=" * 75)
        print("Waiting for YouTube Agent and Social Media Agent to finish before generating book...")
        print(f"Poll Interval: {args.poll_interval}s | Timeout: {args.timeout}s | Target Upload: {args.auto_upload.upper()}\n")
        res = orch.watch_and_run(
            poll_interval_seconds=args.poll_interval,
            max_wait_seconds=args.timeout,
            auto_upload=args.auto_upload,
            force=args.force
        )
        print(f"\nSentry Completed with status: {res.get('status')}")
        if res.get("title"):
            print(f"Book Generated: {res.get('title')} ({res.get('slug')})")

if __name__ == "__main__":
    main()

