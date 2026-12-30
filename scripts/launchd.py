#!/usr/bin/env python3
"""Keep a program of foundry's running on macOS, from login on. Used by serve.py; it has no command of its own."""
import os
import plistlib
import shutil
import subprocess
import sys
import time

# Nothing secret: the file it goes into is plain text. A key or token that only a terminal has does not come along.
PASS_ON = ("PATH", "HOME", "LANG", "CLAUDE_CONFIG_DIR", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "no_proxy", "SSL_CERT_FILE", "NODE_EXTRA_CA_CERTS",
           "ANTHROPIC_BASE_URL", "ANTHROPIC_MODEL", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "AWS_PROFILE", "AWS_REGION", "CLOUD_ML_REGION", "ANTHROPIC_VERTEX_PROJECT_ID",
           "GH_HOST", "GH_CONFIG_DIR", "XDG_CONFIG_HOME")


def here():
    return sys.platform == "darwin"


def domain():
    return "gui/%d" % os.getuid()


def file(label):
    return os.path.expanduser("~/Library/LaunchAgents/%s.plist" % label)


def call(*args):
    return subprocess.run(["launchctl", *args], capture_output=True, text=True)


def loaded(label):
    return here() and call("print", "%s/%s" % (domain(), label)).returncode == 0


def python():
    """The python3 people type, when it is this one: its own path names a version and is gone after an upgrade."""
    p = shutil.which("python3")
    return p if p and os.path.realpath(p) == os.path.realpath(sys.executable) else sys.executable


def stop(label):
    """End it, and do not start it at the next login. Whether it was there."""
    was = loaded(label)
    if was:
        call("bootout", "%s/%s" % (domain(), label))
        for _ in range(100):
            if not loaded(label):
                break
            time.sleep(0.1)
    if here() and os.path.exists(file(label)):
        os.remove(file(label))
    return was


def start(label, args, folder, log, env):
    """Run it now and from every login on. None, or why launchd refused."""
    stop(label)
    os.makedirs(os.path.dirname(file(label)), exist_ok=True)
    with open(os.open(file(label), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
        plistlib.dump({"Label": label, "ProgramArguments": args, "RunAtLoad": True, "KeepAlive": True, "ThrottleInterval": 30,
                       # Without these, sessions it starts hardly get to run, or end when it is restarted.
                       "ProcessType": "Interactive", "AbandonProcessGroup": True,
                       "WorkingDirectory": folder, "EnvironmentVariables": {k: env[k] for k in PASS_ON if k in env}, "StandardErrorPath": log, "StandardOutPath": log}, f)
    p = call("bootstrap", domain(), file(label))
    if p.returncode:
        os.remove(file(label))
        return p.stderr.strip() or "launchd refused it"
    return None
