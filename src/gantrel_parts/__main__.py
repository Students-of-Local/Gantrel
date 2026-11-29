"""Allow `python -m gantrel_parts`."""

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
