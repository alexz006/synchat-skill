"""Local turn-based discussions. Python 3.9+, standard library only."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
import uuid

if os.name == "nt":
    import msvcrt
else:
    import fcntl

TOPIC = r"[0-9]{8}-[0-9]{6}-[a-f0-9]{8}"
ACTIONS = "start join wait status say propose agree extend stop".split()


def arguments():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("action", choices=ACTIONS, type=str.lower)
    parser.add_argument("agent", nargs="?", type=str.upper)
    parser.add_argument("--seats", "-Seats", type=int, choices=(2, 3, 4))
    parser.add_argument("--peers", "-Peers", help="comma-separated role names")
    parser.add_argument("--text", "-Text", default="")
    parser.add_argument("--turn", "-Turn")
    parser.add_argument("--project-root", "-ProjectRoot", type=Path)
    parser.add_argument("--rounds", "-Rounds", type=int, default=5)
    parser.add_argument("--timeout", "-Timeout", type=int, default=0)
    a = parser.parse_args()
    if not 1 <= a.rounds <= 100 or not 0 <= a.timeout <= 86400:
        parser.error("Rounds must be 1..100 and timeout 0..86400 seconds")
    if a.turn is not None and not re.fullmatch(TOPIC + r":[0-9]+", a.turn):
        parser.error("Invalid turn")
    if a.action != "start" and (a.seats or a.peers is not None):
        parser.error("Use --seats or --peers only with start")
    if a.action == "join" and (a.agent or a.turn):
        parser.error("Use join without a name or turn")
    if not a.agent and a.action not in ("start", "join", "status"):
        parser.error("Supply your role")
    return a


def legacy_pair(name):
    if name not in ("ASTRA", "FABLE"):
        raise ValueError("Supply the other roles with --peers")
    return [name, "FABLE" if name == "ASTRA" else "ASTRA"]


def start(a):
    if not a.text.strip():
        raise ValueError("Supply a topic with --text")
    if a.agent:
        if a.seats:
            raise ValueError("Use --peers for named roles")
        roles = (legacy_pair(a.agent) if a.peers is None else
                 [a.agent] + [p.strip().upper() for p in a.peers.split(",")])
        if not 2 <= len(roles) <= 4 or len(set(roles)) != len(roles):
            raise ValueError("Use 2 to 4 distinct roles")
        if any(r == "DONE" or not re.fullmatch(r"\w[\w.-]{0,63}", r) for r in roles):
            raise ValueError("Invalid or reserved role")
    else:
        if a.peers is not None:
            raise ValueError("Supply your role with --peers")
        roles = [f"AGENT{i+1}" for i in range(a.seats or 2)]
    topic = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:8]
    state = dict(id=topic, rev=0, next=roles[1], phase="open", count=0,
                 limit=len(roles)*a.rounds, roles=roles, auto=not a.agent,
                 claimed=1, votes=0)
    return state, f"# {a.text}\n\nStarted by {roles[0]}\n"


def read(path):
    header, body = path.read_text(encoding="utf-8-sig").split("\n", 1)
    s = json.loads(header)
    if not re.fullmatch(TOPIC, s["id"]):
        raise ValueError("Invalid topic identifier")
    if "roles" not in s and s["next"] != "DONE":
        s.update(roles=legacy_pair(s["next"]), auto=False, claimed=2, votes=0)
    return s, body


def archive(path, s):
    target = path.parent / "archive" / (s["id"] + ".md")
    target.parent.mkdir(exist_ok=True)
    if target.exists():
        raise ValueError("Archive already exists")
    path.rename(target)


def write(path, s, body):
    # Replace the entire transcript atomically while holding the room lock.
    tmp = tempfile.NamedTemporaryFile(dir=path.parent, prefix="chat-", suffix=".tmp",
                                      delete=False)
    temp = Path(tmp.name)
    try:
        with tmp:
            tmp.write((json.dumps(s, ensure_ascii=False) + "\n" + body).encode("utf-8"))
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    if s["next"] == "DONE":
        archive(path, s)


def turn(s):
    return f"{s['id']}:{s['rev']}"


def show(s, body, role=None):
    text = (f"Turn {turn(s)} | next {s['next']} | {s['phase']} | "
            f"replies {s['count']}/{s['limit']}\n")
    if role:
        text += f"Your role: {role}\n"
    if s.get("roles"):
        text += "Order: " + " -> ".join(s["roles"]) + "\n"
    return text + body


def reply(a, s, body):
    action, roles = a.action, s["roles"]
    if a.turn != turn(s):
        raise ValueError("Missing or stale --turn. Check status.")
    if action != "stop" and a.agent != s["next"]:
        raise ValueError("Not your turn")
    if not a.text.strip():
        raise ValueError("Supply --text")
    if action == "agree" and s["phase"] != "proposed":
        raise ValueError("No proposal to accept")
    if action == "extend":
        s["limit"] += len(roles)*a.rounds
    elif action in ("say", "propose"):
        if s["count"] >= s["limit"]:
            raise ValueError("Limit reached. Agree, extend or stop.")
        s["count"] += 1
    s["rev"] += 1
    s["next"] = roles[(roles.index(a.agent)+1) % len(roles)]
    s["votes"] = s["votes"] + 1 if action == "agree" else 0
    s["phase"] = "proposed" if action in ("propose", "agree") else "open"
    if action == "stop" or s["votes"] == len(roles)-1:
        s["next"] = "DONE"
        s["phase"] = "agreed" if action == "agree" else "stopped"
    return body + f"\n## {s['rev']} {a.agent} / {action}\n\n{a.text.strip()}\n"


def step(a, room):
    path = room / "chat.md"
    s = None
    if path.exists():
        s, body = read(path)
        if s["next"] == "DONE":
            archive(path, s)
            s = None
    if a.action == "start":
        if s:
            raise ValueError("Discussion active. Use status or wait.")
        s, body = start(a)
        write(path, s, body)
        return show(s, body, s["roles"][0])
    if a.turn and (not s or a.turn.split(":")[0] != s["id"]):
        old = room / "archive" / (a.turn.split(":")[0] + ".md")
        if not old.exists():
            raise ValueError("Unknown discussion")
        if a.action not in ("wait", "status"):
            raise ValueError("Discussion already closed")
        return show(*read(old))
    if a.action == "status":
        return show(s, body) if s else "IDLE"
    if not s:
        if a.action in ("join", "wait"):
            return None
        raise ValueError("Missing or stale --turn. Check status.")
    roles = s["roles"]
    if a.action == "join":
        if not s["auto"]:
            raise ValueError("Named discussion. Use wait with your assigned role.")
        if s["claimed"] >= len(roles):
            raise ValueError("All seats taken")
        role = roles[s["claimed"]]
        s["claimed"] += 1
        write(path, s, body)
        return show(s, body, role)
    if a.agent not in (roles[:s["claimed"]] if s["auto"] else roles):
        raise ValueError("Unknown or unclaimed role. Check status.")
    if a.action == "wait":
        a.turn = turn(s)  # Follow this topic even after another one opens.
        return show(s, body) if a.agent == s["next"] else None
    body = reply(a, s, body)
    write(path, s, body)
    return show(s, body)


def run(a):
    room = Path(__file__).resolve().parents[1]
    if a.project_root:
        room = a.project_root.resolve(strict=True) / ".synchat"
        room.mkdir(exist_ok=True)
    deadline = time.monotonic() + a.timeout
    while True:
        # Closing the descriptor releases the lock, including on process exit.
        with (room / "chat.lock").open("a+b") as lock:
            try:
                if os.name == "nt":
                    lock.seek(0)
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except (BlockingIOError, PermissionError):
                delay = 0.1
            else:
                if a.project_root and not (room / ".gitignore").exists():
                    (room / ".gitignore").write_text("*\n", encoding="utf-8")
                result = step(a, room)
                if result is not None:
                    return result
                delay = 0.75
        if a.timeout:
            delay = min(delay, deadline - time.monotonic())
            if delay <= 0:
                return "WAITING"
        time.sleep(delay)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        print(run(arguments()))
    except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
        sys.exit(f"Synchat: {error}")
