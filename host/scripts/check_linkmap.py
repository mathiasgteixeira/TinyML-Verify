"""B3 — evidência no mapa de ligação de que DebugLog/DebugVsnprintf vêm do firmware e que
nenhum objeto que escreve no console (debug_log.cc.obj do TFLM, esp_nn_softmax_opt) foi ligado.

Uso: python host/scripts/check_linkmap.py firmware/hil_infer/.pio/build/esp32dev/firmware.map [--json saida.json]
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path


def main(argv=None) -> int:
    argv = argv or sys.argv[1:]
    mp = Path(argv[0])
    text = mp.read_text(encoding="utf-8", errors="replace")
    # 1) membros de arquivo incluídos (seção "Archive member included ...")
    sec = text.split("Archive member included to satisfy reference by file (symbol)")[1].split("\n\n\n")[0] \
        if "Archive member included" in text else ""
    members = re.findall(r"^\S*?lib(espressif__esp-(?:tflite-micro|nn))\.a\(([^)]+)\)", sec, re.M)
    tflm = sorted({m for lib, m in members if lib.endswith("tflite-micro")})
    nn = sorted({m for lib, m in members if lib.endswith("nn")})
    # 2) de qual objeto vêm as seções .text.DebugLog / .text.DebugVsnprintf
    origin = {}
    for sym in ("DebugLog", "DebugVsnprintf"):
        m = re.search(r"^\s*\.(?:literal|text)\." + sym + r"\s*(?:\n\s*)?0x[0-9a-f]+\s+0x[0-9a-f]+\s+(\S+)", text, re.M)
        origin[sym] = m.group(1) if m else None
    res = {
        "map": mp.as_posix(),
        "tflm_members_linked": tflm,
        "esp_nn_members_linked": nn,
        "debug_log_cc_obj_linked": "debug_log.cc.obj" in tflm,
        "esp_nn_softmax_opt_linked": any("softmax" in m for m in nn),
        "DebugLog_from": origin["DebugLog"],
        "DebugVsnprintf_from": origin["DebugVsnprintf"],
    }
    res["ok"] = (not res["debug_log_cc_obj_linked"] and not res["esp_nn_softmax_opt_linked"]
                 and all(o and "tv_debug_log" in o for o in origin.values()))
    out = json.dumps(res, indent=1)
    print(out)
    if "--json" in argv:
        Path(argv[argv.index("--json") + 1]).write_text(out, encoding="utf-8")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
