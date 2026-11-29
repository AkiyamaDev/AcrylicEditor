"""Checks that server-side water movement is broadcast to multiplayer clients."""
import sys
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from check_network import ServerProc, free_port, get, join, TMP  # noqa: E402
from voxel.blocks import WATER  # noqa: E402


def main():
    port = free_port()
    srv = ServerProc(port, "fluid_net")
    srv.wait_for("Done (")
    a, welcome, _ = join(port, "FlowA")
    b, _, _ = join(port, "FlowB")
    sx, sy, sz = (int(v) for v in welcome["spawn"])
    source = [sx + 1, sy + 3, sz, WATER]
    a.send({"t": "blocks", "d": [source]})
    initial = get(b, "blocks", timeout=4, pred=lambda m: source in m.get("d", []))
    assert source in initial["d"]
    flowed = get(b, "blocks", timeout=4,
                 pred=lambda m: any(row[0] == source[0] and row[2] == source[2]
                                   and row[3] == WATER and row[1] < source[1] for row in m.get("d", [])))
    assert any(row[0] == source[0] and row[2] == source[2]
               and row[3] == WATER and row[1] < source[1] for row in flowed["d"])
    print("[ok] вода течёт на сервере и изменения приходят всем клиентам")
    srv.cmd("stop")
    srv.p.wait(timeout=10)
    a.close(); b.close()
    print("ВСЁ ОК")


if __name__ == "__main__":
    main()
