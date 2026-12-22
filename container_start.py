"""Prepare a fresh mounted data directory, then drop privileges before serving."""
import os
import pwd
import sys
from pathlib import Path

if __name__ == "__main__":
    user = pwd.getpwnam("cricket")
    if os.getuid() == 0:
        data = Path("/data/krikbuzz")
        data.mkdir(mode=0o750, exist_ok=True)
        os.chown(data, user.pw_uid, user.pw_gid)
        os.setgroups([])
        os.setgid(user.pw_gid)
        os.setuid(user.pw_uid)
    os.execvp(sys.argv[1], sys.argv[1:])
