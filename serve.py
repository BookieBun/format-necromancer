"""Open the local web app: python serve.py [--port 8731] [--no-browser] [--judge]"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from necro.__main__ import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(["app", *sys.argv[1:]]))
