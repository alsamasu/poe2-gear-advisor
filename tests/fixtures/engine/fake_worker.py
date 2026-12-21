"""Stands in for the engine worker: same line protocol, numbers made up from the request."""
import json
import sys


def send(obj):
    sys.stdout.write("noise the engine prints\n@@" + json.dumps(obj) + "\n")
    sys.stdout.flush()


mode = sys.argv[1] if len(sys.argv) > 1 else "ok"
if mode == "dead":
    send({"ready": False, "error": "engine did not start"})
    sys.exit(0)
send({"ready": True})
loaded = None
for line in sys.stdin:
    req = json.loads(line)
    if req["cmd"] == "load":
        loaded = req
        send({"ok": True, "base": {"CombinedDPS": 100.0, "TotalEHP": 1000.0}, "skipped": [],
              "level": req["level"], "points": len(req["nodes"]), "skill": "Fake Skill"})
    elif req["cmd"] == "compare":
        if mode == "hang":
            continue
        if "Broken" in req["raw"]:
            send({"ok": False, "error": "item not understood"})
            continue
        # The item text carries the numbers: "dps=120 ehp=900".
        words = dict(w.split("=") for w in req["raw"].split() if "=" in w)
        send({"ok": True, "base": {"CombinedDPS": 100.0, "TotalEHP": 1000.0},
              "new": {"CombinedDPS": float(words.get("dps", 100)), "TotalEHP": float(words.get("ehp", 1000))},
              "loads": 1 if loaded else 0})
