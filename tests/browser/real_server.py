"""Starts a real Session HTTP server for the browser harness.

Invoked as a subprocess by `tests/browser/real_server.cjs`. Prints
`PORT <n>` once bound, then serves forever until killed. Calendar,
Reminders and weather all stay inert here: EventKit only exists on
macOS, and no weather location is ever saved in the temporary data
folder, so `tomorrow.session` makes no network call.
"""

from datetime import datetime
from pathlib import Path
import argparse

from tomorrow.session_http import bind_session_server


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--now", required=True)
    parser.add_argument("--wake", default="06:30")
    parser.add_argument("--sleep", default="23:00")
    args = parser.parse_args()

    repo_root = Path(args.repo_root)
    data_dir = repo_root / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "defaults.toml").write_text(
        f'wake = "{args.wake}"\nsleep = "{args.sleep}"\n', encoding="utf-8"
    )
    Path(args.output_dir).mkdir(parents=True, exist_ok=True)

    server = bind_session_server(
        repo_root,
        output_dir=Path(args.output_dir),
        now=datetime.fromisoformat(args.now),
        port=0,
    )
    _, port = server.server_address[:2]
    print(f"PORT {port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
