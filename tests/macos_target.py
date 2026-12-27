"""Run real VM tests using only the pre-14.4 wait implementation."""
from pathlib import Path
import sys

import boots

sys.path.insert(0, str(Path('packaging').resolve()))
from macos import deployment


def exercise_legacy(binary):
    deployment.check(binary, legacy=True)
    boots.CLI = Path(binary).resolve()
    # Both suites import CLI from boots. Use the fallback-only executable
    # without replacing the release binary or changing the user's PATH.
    import playground
    import sessions
    boots.main(4)
    sessions.test(True)
    playground.main()


if __name__ == '__main__':
    exercise_legacy(sys.argv[1])
