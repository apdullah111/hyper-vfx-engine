"""PyInstaller entry point (kept at the repo root so the spec file is simple)."""
import sys

from hypervfx.app import main

if __name__ == "__main__":
    sys.exit(main())
