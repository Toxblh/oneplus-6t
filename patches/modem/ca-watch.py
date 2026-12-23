"""Which LTE carriers the network gives the modem: a journal line for every change. Reads only; no cell ids. Root, on the phone."""
import re, subprocess, time


def carriers(t):
    """'B40 | B1 activated' from qmicli --nas-get-lte-cphy-ca-info: primary cell | secondary cells"""
    out = []
    for part in re.split(r"(?=Primary Cell Info|Secondary Cell)", t):
        b = re.search(r"eutran-(\d+)", part)
        if b:
            ch, st = re.search(r"RX Channel: '(\d+)'", part), re.search(r"State: '([^']+)'", part)
            out.append(f"B{b[1]}/{ch[1] if ch else '?'}" + (f" {st[1]}" if st else ""))
    return " | ".join(out) or "-"


assert carriers("Primary Cell Info\n RX Channel: '38752'\n LTE Band: 'eutran-40'\nNo Secondary Cells") == "B40/38752"
assert carriers("Primary Cell Info\n RX Channel: '1'\n LTE Band: 'eutran-1'\nSecondary Cell 1 Info\n RX Channel: '2'\n"
                " LTE Band: 'eutran-7'\n State: 'activated'") == "B1/1 | B7/2 activated"
if __name__ == "__main__":
    last = None
    while True:
        try:
            now = carriers(subprocess.run(["qmicli", "-d", "qrtr://0", "-p", "--nas-get-lte-cphy-ca-info"],
                                          capture_output=True, text=True, timeout=8).stdout)
        except subprocess.TimeoutExpired:
            now = "no answer"
        if now != last:
            print(now, flush=True)
            last = now
        time.sleep(5)
