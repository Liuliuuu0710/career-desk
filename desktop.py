"""macOS entry point. Keep private files outside the application bundle."""

import os
from pathlib import Path
import subprocess
import threading
import webbrowser
from http.server import ThreadingHTTPServer

os.umask(0o077)
os.environ.setdefault(
    "CAREER_DATA", str(Path.home() / "Library/Application Support/Career Desk/data")
)
os.environ.setdefault("CAREER_PORT", "8766")
import server
import crm
import first_run


def main():
    from contextlib import closing

    first_run.initialize()
    with closing(crm.connect()) as db, db:
        crm.init(db)
    with ThreadingHTTPServer(("127.0.0.1", server.PORT), server.Handler) as http:
        if not os.environ.get("CAREER_TEST"):
            threading.Timer(
                0.25, webbrowser.open, args=("http://" + server.HOST + "/",)
            ).start()
        http.serve_forever()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        if os.environ.get("CAREER_TEST"):
            raise
        message = (
            "本地端口被占用，请退出已打开的 Career Desk 后重试。"
            if isinstance(exc, OSError) and exc.errno == 48
            else "未能打开工作区。请检查资料目录与备份，现有资料不会自动覆盖。"
        )
        subprocess.run(
            [
                "/usr/bin/osascript",
                "-e",
                'display alert "Career Desk" message "' + message + '"',
            ]
        )
