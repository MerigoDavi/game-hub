import os
import sys

from gamehub.ui.app import main

if __name__ == "__main__":
    sys.exit(main(os.environ.get("GAMEHUB_HOME")))
