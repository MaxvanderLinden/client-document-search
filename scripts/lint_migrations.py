"""Lint every Alembic revision with Squawk (https://squawkhq.com).

Alembic migrations are Python, so each revision is rendered to SQL in offline
mode (`alembic upgrade <down>:<rev> --sql`) and passed to Squawk on stdin.
Findings are reported as `<migration>.sql:<line>`, where the line number is in
that rendered SQL, not in the Python file.

Each revision is linted on its own. Squawk skips some rules (for example
require-concurrent-index-creation) for tables created earlier in the same file,
so linting the whole history as one file would hide problems in later revisions.

Usage: uv run python scripts/lint_migrations.py
"""

import io
import shutil
import subprocess
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

ROOT = Path(__file__).resolve().parent.parent
ALEMBIC_INI = ROOT / "alembic.ini"

# Alembic creates its own bookkeeping table with VARCHAR(32). We don't own that
# DDL, so silence prefer-text-field for that one column only.
VERSION_COLUMN = "    version_num VARCHAR(32)"
IGNORED_VERSION_COLUMN = "    -- squawk-ignore prefer-text-field\n" + VERSION_COLUMN


def render_sql(start: str, end: str) -> str:
    buffer = io.StringIO()
    command.upgrade(Config(str(ALEMBIC_INI), output_buffer=buffer), f"{start}:{end}", sql=True)
    return buffer.getvalue().replace(VERSION_COLUMN, IGNORED_VERSION_COLUMN, 1)


def main() -> int:
    squawk = shutil.which("squawk")
    if squawk is None:
        print("squawk not found; run `uv sync` first", file=sys.stderr)
        return 1

    script_dir = ScriptDirectory.from_config(Config(str(ALEMBIC_INI)))
    revisions = list(reversed(list(script_dir.walk_revisions())))
    if not revisions:
        print("No migrations to lint.")
        return 0

    failed = False
    for revision in revisions:
        path = Path(revision.path).relative_to(ROOT)
        down = revision.down_revision
        if isinstance(down, tuple | list):
            print(f"Skipping merge revision {path} (no single parent to diff from).")
            continue

        sql = render_sql(down or "base", revision.revision)
        result = subprocess.run(  # noqa: S603 -- fixed argv, no user input
            [squawk, "--stdin-filepath", str(path.with_suffix(".sql"))],
            input=sql,
            text=True,
            cwd=ROOT,
            check=False,
        )
        failed = failed or result.returncode != 0

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
