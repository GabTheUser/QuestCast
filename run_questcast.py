"""Entry point for the packaged app (and a handy way to run from source: python run_questcast.py)."""
import sys

from questcast.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
