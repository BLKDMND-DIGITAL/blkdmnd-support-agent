"""Smoke-test a deployed API (used to label results `live_verified`). No secrets needed.

    python -m scripts.smoke_remote https://blkdmnd-support-agent-api.onrender.com
"""
import json
import sys
import time
import urllib.request


def main(base: str) -> int:
    t0 = time.perf_counter()
    with urllib.request.urlopen(f"{base}/health", timeout=120) as r:  # cold start can take ~1 min
        health = json.load(r)
    print(f"health {health} in {time.perf_counter() - t0:.1f}s")
    req = urllib.request.Request(f"{base}/api/chat", method="POST",
                                 data=json.dumps({"message": "What does the Pro tier include?",
                                                  "session_id": "smoke"}).encode(),
                                 headers={"content-type": "application/json"})
    t1 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=90) as r:
        body = r.read().decode()
    events = [json.loads(b.splitlines()[2][6:]) for b in body.strip().split("\n\n")]
    done = events[-1]
    ok = done["type"] == "done" and bool(done["data"].get("text"))
    print(f"chat turn {time.perf_counter() - t1:.1f}s, {len(events)} events, escalated="
          f"{done['data'].get('escalated')}, ok={ok}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1].rstrip("/")))
