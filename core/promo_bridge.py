"""Bridge to trigger a YouTube Shorts book-trailer via sibling youtube-agent."""

import subprocess
import sys
from pathlib import Path
from typing import Dict, Any, Optional


def trigger_book_trailer_short(
    book_title: str,
    topic_summary: str,
    youtube_agent_dir: Optional[Path] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Launches youtube-agent to produce a promo Short for a newly published book."""
    yt_dir = youtube_agent_dir or (Path.home() / "youtube-agent")
    entry = yt_dir / "agent.py"
    if not entry.exists():
        return {"status": "skipped", "reason": f"youtube-agent not found at {entry}"}

    venv_py = yt_dir / ".venv" / "bin" / "python"
    py_bin = str(venv_py) if venv_py.exists() else sys.executable
    topic = f"Book Trailer: {book_title} — {topic_summary[:120]}"
    cmd = [py_bin, str(entry), "--topic", topic]
    if dry_run:
        cmd.append("--dry-run")

    res = subprocess.run(cmd, cwd=str(yt_dir), capture_output=True, text=True, timeout=60)
    return {
        "status": "success" if res.returncode == 0 else "failed",
        "returncode": res.returncode,
        "topic": topic,
    }
