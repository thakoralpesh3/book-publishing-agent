"""Pre-publish asset validation for covers (dimensions/DPI) and EPUB archives."""

import zipfile
from pathlib import Path
from typing import Dict, Any, List


def validate_cover_image(image_path: Path, min_width: int = 1600, min_height: int = 2560) -> Dict[str, Any]:
    """Validates cover image resolution and aspect ratio for KDP/Flipkart."""
    issues: List[str] = []
    if not image_path.exists():
        return {"valid": False, "issues": [f"Cover file not found: {image_path}"]}
    try:
        from PIL import Image
        with Image.open(image_path) as img:
            w, h = img.size
            if w < min_width or h < min_height:
                issues.append(f"Cover resolution {w}x{h} below minimum {min_width}x{min_height}")
            if h <= w:
                issues.append(f"Cover must be portrait (height > width), got {w}x{h}")
            return {"valid": len(issues) == 0, "width": w, "height": h, "issues": issues}
    except Exception as e:
        return {"valid": False, "issues": [f"Failed to read cover image: {e}"]}


def validate_epub_archive(epub_path: Path) -> Dict[str, Any]:
    """Validates basic EPUB container structure (mimetype + META-INF/container.xml)."""
    issues: List[str] = []
    if not epub_path.exists():
        return {"valid": False, "issues": [f"EPUB not found: {epub_path}"]}
    try:
        with zipfile.ZipFile(epub_path, "r") as zf:
            names = zf.namelist()
            if "mimetype" not in names:
                issues.append("Missing required 'mimetype' entry")
            elif zf.read("mimetype").decode("utf-8", errors="ignore").strip() != "application/epub+zip":
                issues.append("Invalid 'mimetype' content (expected application/epub+zip)")
            if "META-INF/container.xml" not in names:
                issues.append("Missing 'META-INF/container.xml'")
        return {"valid": len(issues) == 0, "issues": issues}
    except zipfile.BadZipFile:
        return {"valid": False, "issues": ["Corrupted or invalid EPUB zip archive"]}
