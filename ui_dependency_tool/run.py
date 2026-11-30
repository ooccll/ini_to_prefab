"""Run directly from a checkout, without the INI-to-Prefab package."""
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ui_dependency_tool.__main__ import main

if __name__ == "__main__":
    main()
