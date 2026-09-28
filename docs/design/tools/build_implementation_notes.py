"""Regenerate only the Word implementation supplement, preserving original artifacts."""
from pathlib import Path
from build_artifacts import build_word

root = Path(__file__).resolve().parents[1]
build_word(root, root / "implementation-status.md", root / "implementation-status.docx", supplement=True)
print("Created implementation-status.docx")
