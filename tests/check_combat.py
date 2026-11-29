"""Server-authoritative multiplayer melee hitboxes and damage."""
import os, sys, math, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from check_network import ServerProc, free_port, get, join


def main():
    port = free_port()
    srv = ServerProc(port, "combat_test")
    srv.wait_for("Done (")
    a, wa, _ = join(port, "FighterA")
    b, wb, _ = join(port, "FighterB")
    sx, sy, sz = map(float, wb["spawn"])
    a.send({"t": "pos", "p": [sx-2.0, sy, sz], "yaw": math.pi/2, "pitch": 0.0})
    b.send({"t": "pos", "p": [sx, sy, sz], "yaw": 0.0, "pitch": 0.0})
    time.sleep(0.15)
    a.send({"t": "attack", "target": wb["id"]})
    hit = get(b, "damage", timeout=3, pred=lambda m: m.get("target") == wb["id"])
    assert hit["health"] == 18.0, hit
    print("[ok] melee attack reaches server, validates player hitbox and applies 2 damage")
    srv.cmd("stop")
    srv.p.wait(timeout=10)
    a.close(); b.close()
    print("ВСЁ ОК")

if __name__ == "__main__":
    main()
