"""`python -m formosa` does the same as run.py."""
import sys

from formosa.cli import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
