"""Build the React interface into web/dist (same as `npm ci` and `npm run build` in web/).

Vercel runs this during deployment; locally you can run it instead of the npm commands.
"""

import shutil
import subprocess
import sys
from pathlib import Path

WEB = Path(__file__).parent / "web"


def main() -> int:
    npm = shutil.which("npm")
    if npm is None:
        print("npm was not found. Install Node.js 20.19 or newer.", file=sys.stderr)
        return 1
    for args in (["ci", "--no-fund", "--no-audit"], ["run", "build"]):
        result = subprocess.run([npm, *args], cwd=WEB)
        if result.returncode != 0:
            return result.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
