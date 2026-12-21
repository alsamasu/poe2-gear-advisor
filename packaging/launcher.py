"""Entry point of the packaged Windows programs: with no arguments, wait for the game."""
import sys

from gear_advisor import cli

if __name__ == "__main__":
    sys.exit(cli.main(sys.argv[1:] or ["wait"]))
