"""Vercel entry point: every request is routed here (see vercel.json) and handled by server.Handler.

Vercel runs the app only while a request or a scheduled tick is being answered, so the background
worker thread from `python server.py` is replaced by /api/cron/tick, called every minute by Vercel Cron.
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import server  # noqa: E402

missing = [name for name in ("DATABASE_URL", "CRON_SECRET") if not os.environ.get(name)]
if not (server.PUBLIC_NO_AUTH or (server.AUTH_USER and server.AUTH_PASSWORD)):
    missing.append("VOXEL1_AUTH_USER and VOXEL1_AUTH_PASSWORD")
elif not server.PUBLIC_NO_AUTH and not server.SESSION_SECRET:
    missing.append("VOXEL1_SESSION_SECRET")
if missing:
    # The app's disk is read-only and is wiped between runs, and an app without sign-in would be open to anyone.
    raise RuntimeError("Set these in Vercel's Environment Variables: " + ", ".join(missing))

server.init_db()


class handler(server.Handler):
    pass
