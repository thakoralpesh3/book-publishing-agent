import sys
import zipfile
from pathlib import Path
from unittest.mock import patch, MagicMock
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.preflight_assets import validate_cover_image, validate_epub_archive
from core.sales_feedback import import_sales_csv
from core.promo_bridge import trigger_book_trailer_short


def test_validate_cover_image(tmp_path):
    good = tmp_path / "good.png"
    Image.new("RGB", (1600, 2560)).save(good)
    assert validate_cover_image(good)["valid"] is True

    small = tmp_path / "small.png"
    Image.new("RGB", (800, 600)).save(small)
    res = validate_cover_image(small)
    assert res["valid"] is False
    assert len(res["issues"]) == 2


def test_validate_epub_archive(tmp_path):
    epub = tmp_path / "book.epub"
    with zipfile.ZipFile(epub, "w") as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr("META-INF/container.xml", "<container/>")
    assert validate_epub_archive(epub)["valid"] is True


def test_import_sales_csv(tmp_path):
    csv_file = tmp_path / "kdp.csv"
    csv_file.write_text("Title,Units,Royalty\nStoic Habit,12,45.5\nFocus Guide,5,10.0\n", encoding="utf-8")
    out = tmp_path / "sales.json"
    summary = import_sales_csv(csv_file, out)
    assert summary["total_units"] == 17
    assert summary["total_revenue"] == 55.5
    assert summary["top_titles"][0]["title"] == "Stoic Habit"
    assert out.exists()


def test_trigger_book_trailer_short(tmp_path):
    yt_dir = tmp_path / "youtube-agent"
    yt_dir.mkdir()
    (yt_dir / "agent.py").write_text("print('ok')")
    with patch("core.promo_bridge.subprocess.run", return_value=MagicMock(returncode=0)) as m:
        res = trigger_book_trailer_short("Stoic Habit", "Daily discipline", youtube_agent_dir=yt_dir, dry_run=True)
    assert res["status"] == "success"
    assert "--dry-run" in m.call_args.args[0]
