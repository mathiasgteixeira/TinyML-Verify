"""T3-S04 / A11 — análise estática de segurança do firmware hil_acq (Fase 3A).

Verifica, sem hardware:
 1. no código-fonte do hil_acq (src/ e lib/tvacq/src): nenhuma configuração de pino como saída,
    nenhum uso de DAC, nenhum roteamento da referência interna do ADC para GPIO, nenhum PWM/RMT/sigma-delta;
    gpio_config só com GPIO_MODE_INPUT e sem pull;
 2. no mapa de ligação: nenhum objeto/seção de DAC, de roteamento de Vref ou de LEDC/sigma-delta foi ligado.

Uso: python -I host/scripts/check_acq_safety.py firmware/hil_acq [--json saida.json]
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

FORBIDDEN_SRC = {
    "pinMode": r"\bpinMode\s*\(",
    "digitalWrite": r"\bdigitalWrite\s*\(",
    "GPIO_MODE_OUTPUT": r"GPIO_MODE_(?:INPUT_)?OUTPUT",
    "gpio_set_direction": r"\bgpio_set_direction\s*\(",
    "gpio_set_level": r"\bgpio_set_level\s*\(",
    "gpio_pullup_en": r"\bgpio_pull(?:up|down)_en\s*\(",
    "dac": r"\bdac\w*\s*\(|\bdacWrite\b|driver/dac",
    "vref_to_gpio": r"vref_to_gpio",
    "ledc/pwm": r"\bledc\w*\s*\(|analogWrite\s*\(",
    "sigma_delta": r"sigmaDelta\w*\s*\(|sdm_new",
    "rmt": r"\brmt\w*\s*\(",
    "PULLUP_ENABLE": r"GPIO_PULL(?:UP|DOWN)_ENABLE",
}
FORBIDDEN_MAP = {
    "esp32-hal-dac": r"esp32-hal-dac\.c\.o\)?\s*$",
    "dac_oneshot/continuous/cosine": r"^\s*\.(?:literal|text)\.dac_(?:oneshot|continuous|cosine|output)\w*",
    "adc_vref_to_gpio": r"^\s*\.(?:literal|text)\.adc2?_vref_to_gpio",
    "ledc": r"^\s*\.(?:literal|text)\.ledc_\w+",
    "sigmadelta": r"^\s*\.(?:literal|text)\.sigmaDelta\w*",
}


def strip_comments(src: str) -> str:
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return re.sub(r"//[^\n]*", "", src)


def main(argv=None) -> int:
    argv = argv or sys.argv[1:]
    proj = Path(argv[0])
    files = sorted([*proj.glob("src/*.c*"), *proj.glob("src/*.h"), *proj.glob("lib/tvacq/src/*.[ch]")])
    src_hits = []
    gpio_cfg = []
    for f in files:
        code = strip_comments(f.read_text(encoding="utf-8"))
        for name, pat in FORBIDDEN_SRC.items():
            for m in re.finditer(pat, code):
                line = code[: m.start()].count("\n") + 1
                src_hits.append({"file": f.as_posix(), "rule": name, "line": line, "text": code.splitlines()[line - 1].strip()})
        for m in re.finditer(r"\.mode\s*=\s*(GPIO_MODE_\w+)", code):
            gpio_cfg.append({"file": f.as_posix(), "mode": m.group(1)})
        for m in re.finditer(r"\.pin_bit_mask\s*=\s*([^;]+);", code):
            gpio_cfg.append({"file": f.as_posix(), "pin_bit_mask": m.group(1).strip()})
    mp = proj / ".pio/build/esp32dev/firmware.map"
    map_hits = []
    if mp.exists():
        text = mp.read_text(encoding="utf-8", errors="replace")
        body = text.split("Linker script and memory map", 1)[-1]
        for name, pat in FORBIDDEN_MAP.items():
            for m in re.finditer(pat, body, re.M):
                map_hits.append({"rule": name, "match": m.group(0).strip()[:120]})
        archive = text.split("Archive member included to satisfy reference by file (symbol)")[1].split("\n\n\n")[0] \
            if "Archive member included" in text else ""
        dac_members = sorted(set(re.findall(r"\(([^)]*dac[^)]*\.o(?:bj)?)\)", archive)))
        # controles positivos: as mesmas formas de busca encontram símbolos que SABIDAMENTE estão ligados
        positive = {
            ".text.gpio_config": len(re.findall(r"^\s*\.(?:literal|text)\.gpio_config\b", body, re.M)),
            ".text.adc_oneshot_read": len(re.findall(r"^\s*\.(?:literal|text)\.adc_oneshot_read\b", body, re.M)),
            ".text.gptimer_start": len(re.findall(r"^\s*\.(?:literal|text)\.gptimer_start\b", body, re.M)),
            "archive member com 'uart'": len(re.findall(r"\(([^)]*uart[^)]*\.o(?:bj)?)\)", archive)),
        }
    else:
        dac_members = None
        positive = {}
    modes_ok = all(g.get("mode", "GPIO_MODE_INPUT") == "GPIO_MODE_INPUT" for g in gpio_cfg)
    res = {"project": proj.as_posix(), "files_scanned": [f.as_posix() for f in files], "source_violations": src_hits,
           "gpio_config": gpio_cfg, "gpio_modes_input_only": modes_ok, "map": mp.as_posix() if mp.exists() else None,
           "map_violations": map_hits, "archive_members_with_dac_in_name": dac_members, "positive_controls": positive}
    res["ok"] = (not src_hits and modes_ok and mp.exists() and not map_hits and not dac_members
                 and positive and all(v > 0 for v in positive.values()))
    out = json.dumps(res, indent=1, ensure_ascii=False)
    print(out)
    if "--json" in argv:
        Path(argv[argv.index("--json") + 1]).write_text(out, encoding="utf-8")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
