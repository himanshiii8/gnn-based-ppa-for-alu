#!/usr/bin/env python3
"""
Block diagram (SVG) for every ALU design, drawn from the design's own settings
(width, operation set, adder style, shifter style). Pure Python, no packages.

  python3 draw_block_diagram.py w16_mff_ksa_barrel          # one design
  python3 draw_block_diagram.py --all                        # every design in designs/manifest.csv
  python3 draw_block_diagram.py --all --only dup_report.csv  # only designs kept by the duplicate scan

Files go to diagrams/<design_id>.svg  (double-click to open in the browser).
"""
import argparse, csv, os, re, sys
from xml.sax.saxutils import escape

OPS = ["ADD", "SUB", "AND", "OR", "XOR", "NOT", "SHL", "SHR"]
ADDER_NAME = {"ripple": "ripple-carry", "cla": "carry-lookahead (4-bit groups)", "behav": "behavioral (+ operator)",
              "ksa": "Kogge-Stone prefix adder", "bka": "Brent-Kung prefix adder", "csel": "carry-select (4-bit blocks)"}
ADDER_NOTE = {"ripple": "carry passes bit by bit", "cla": "carry computed 4 bits at a time",
              "behav": "synthesis tool picks the structure", "ksa": "log2(W) stages, many cells, fast",
              "bka": "about 2*log2(W) stages, fewer cells", "csel": "two sums per block, mux picks one"}
C_ADD, C_LOG, C_SHF, C_MUX = "#c8ece6", "#d4e4fb", "#e6dcfb", "#e8e8e8"


def parse(did):
    m = re.fullmatch(r"w(\d+)_m([0-9a-f]{2})_(\w+)_(\w+)", did)
    if not m:
        raise ValueError(f"cannot read design name: {did}")
    W, mask = int(m.group(1)), int(m.group(2), 16)
    return W, [o for i, o in enumerate(OPS) if mask >> i & 1], m.group(3), m.group(4)


def build_blocks(W, ops, adder, shifter):
    k = (W - 1).bit_length()
    sh = "shift by 1 place" if shifter == "by1" else f"barrel, {k} stages, amount = b[{k-1}:0]"
    bl = []
    if "ADD" in ops or "SUB" in ops:
        codes = [f"{o} {OPS.index(o):03b}" for o in ("ADD", "SUB") if o in ops]
        sub = "SUB: b inverted, carry-in = 1" if "SUB" in ops else "carry-in = 0"
        bl.append(dict(t="Adder / Subtractor", s=ADDER_NAME[adder], n=[ADDER_NOTE[adder], sub],
                       col=C_ADD, uses="ab", codes=codes, ctl=True))
    for o, lab in (("AND", "a AND b"), ("OR", "a OR b"), ("XOR", "a XOR b")):
        if o in ops:
            bl.append(dict(t=o, s=lab, n=[], col=C_LOG, uses="ab", codes=[f"{o} {OPS.index(o):03b}"]))
    if "NOT" in ops:
        bl.append(dict(t="NOT", s="NOT a", n=[], col=C_LOG, uses="a", codes=[f"NOT {OPS.index('NOT'):03b}"]))
    for o, lab in (("SHL", "Shift left"), ("SHR", "Shift right")):
        if o in ops:
            bl.append(dict(t=lab, s=sh, n=[], col=C_SHF, uses="a" if shifter == "by1" else "ab",
                           codes=[f"{o} {OPS.index(o):03b}"]))
    return bl


def diagram(did):
    W, ops, adder, shifter = parse(did)
    bl = build_blocks(W, ops, adder, shifter)
    Y0, GAP = 190, 16
    hs = [50 + 12 * len(b["n"]) for b in bl]
    ys, y = [], Y0
    for h in hs:
        ys.append(y)
        y += h + GAP
    H = int(y + 90)
    Wd = 960
    XA, XB, XC = 175, 195, 215            # a, b, opcode bus x positions
    XBL, BW = 270, 250                    # block left / width
    XM, MW = 640, 64                      # mux
    top, bot = Y0 - 10, max(ys[-1] + hs[-1] + 10, Y0 - 10 + 180)   # mux at least 180 high
    mid = (top + bot) / 2
    H = int(bot + 80)                    # canvas tall enough for the select line
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{Wd}" height="{H}" viewBox="0 0 {Wd} {H}" '
         'font-family="Arial" font-size="11">',
         '<rect width="100%" height="100%" fill="white"/>',
         '<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" '
         'orient="auto"><path d="M0 1L9 5L0 9z" fill="#555"/></marker></defs>',
         f'<text x="20" y="26" font-size="16" font-weight="bold">{escape(did)}</text>',
         f'<text x="20" y="46" fill="#555">{W}-bit ALU with {len(ops)} operation(s): {", ".join(ops)}'
         f' | adder: {adder if adder != "na" else "none"} | shifter: {shifter if shifter != "na" else "none"}</text>',
         '<text x="20" y="62" fill="#888" font-size="10">Block diagram drawn from the design settings. '
         'The gate-level circuit is in the graph files.</text>']

    def box(x, y, w, h, fill, lines, bold_first=True):
        o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{fill}" stroke="#555"/>')
        for i, (txt, size, col) in enumerate(lines):
            o.append(f'<text x="{x+w/2}" y="{y+16+i*13}" text-anchor="middle" font-size="{size}" '
                     f'fill="{col}"{" font-weight=\"bold\"" if i == 0 and bold_first else ""}>{escape(txt)}</text>')

    # inputs
    for lab, y, x in ((f"a [{W-1}:0]", 100, XA), (f"b [{W-1}:0]", 124, XB), ("opcode [2:0]", 148, XC)):
        o.append(f'<rect x="20" y="{y-11}" width="110" height="20" fill="#c9efc9" stroke="#2a8a2a"/>')
        o.append(f'<text x="75" y="{y+4}" text-anchor="middle">{lab}</text>')
        o.append(f'<line x1="130" y1="{y}" x2="{x}" y2="{y}" stroke="#444" stroke-width="1.6"/>')
        o.append(f'<line x1="{x}" y1="{y}" x2="{x}" y2="{bot + (28 if x == XC else 0)}" stroke="#444" stroke-width="1.6"/>')
    # blocks and taps
    for i, b in enumerate(bl):
        y, BH = ys[i], hs[i]
        cy = y + BH / 2
        lines = [(b["t"], 12, "#000"), (b["s"], 10, "#333")] + [(t, 9, "#666") for t in b["n"]]
        box(XBL, y, BW, BH, b["col"], lines)
        if "a" in b["uses"]:
            o.append(f'<line x1="{XA}" y1="{cy-8}" x2="{XBL}" y2="{cy-8}" stroke="#444" marker-end="url(#a)"/>')
            o.append(f'<circle cx="{XA}" cy="{cy-8}" r="2.5" fill="#444"/>')
        if "b" in b["uses"]:
            o.append(f'<line x1="{XB}" y1="{cy+8}" x2="{XBL}" y2="{cy+8}" stroke="#444" marker-end="url(#a)"/>')
            o.append(f'<circle cx="{XB}" cy="{cy+8}" r="2.5" fill="#444"/>')
        if b.get("ctl"):
            o.append(f'<line x1="{XC}" y1="{cy+20}" x2="{XBL}" y2="{cy+20}" stroke="#b03030" stroke-dasharray="3 2" marker-end="url(#a)"/>')
            o.append(f'<circle cx="{XC}" cy="{cy+20}" r="2.5" fill="#b03030"/>')
        # to mux
        o.append(f'<line x1="{XBL+BW}" y1="{cy}" x2="{XM}" y2="{cy}" stroke="#444" marker-end="url(#a)"/>')
        o.append(f'<text x="{XBL+BW+8}" y="{cy-4}" font-size="9" fill="#444">{escape(" / ".join(b["codes"]))}</text>')
    # mux
    o.append(f'<rect x="{XM}" y="{top}" width="{MW}" height="{bot-top}" rx="8" fill="{C_MUX}" stroke="#555"/>')
    o.append(f'<text x="{XM+MW/2}" y="{mid}" text-anchor="middle" font-weight="bold" '
             f'transform="rotate(-90 {XM+MW/2} {mid})">output select (MUX)</text>')
    o.append(f'<line x1="{XC}" y1="{bot+28}" x2="{XM+MW/2}" y2="{bot+28}" stroke="#b03030" stroke-dasharray="3 2"/>')
    o.append(f'<line x1="{XM+MW/2}" y1="{bot+28}" x2="{XM+MW/2}" y2="{bot}" stroke="#b03030" stroke-dasharray="3 2" marker-end="url(#a)"/>')
    o.append(f'<text x="{XM+MW/2-6}" y="{bot+22}" text-anchor="end" font-size="9" fill="#b03030">select = opcode (unused codes give 0)</text>')
    # output
    o.append(f'<line x1="{XM+MW}" y1="{mid}" x2="850" y2="{mid}" stroke="#444" stroke-width="1.6" marker-end="url(#a)"/>')
    o.append(f'<rect x="850" y="{mid-11}" width="84" height="22" fill="#f9c9c9" stroke="#b03030"/>')
    o.append(f'<text x="892" y="{mid+4}" text-anchor="middle">result [{W-1}:0]</text>')
    zx = 755
    o.append(f'<line x1="{zx}" y1="{mid}" x2="{zx}" y2="{mid+46}" stroke="#444" marker-end="url(#a)"/>')
    o.append(f'<circle cx="{zx}" cy="{mid}" r="2.5" fill="#444"/>')
    box(zx - 45, mid + 46, 110, 34, "#f3f3f3", [("zero detect", 11, "#000"), ("result == 0", 9, "#333")])
    o.append(f'<line x1="{zx+65}" y1="{mid+63}" x2="850" y2="{mid+63}" stroke="#444" marker-end="url(#a)"/>')
    o.append(f'<rect x="850" y="{mid+52}" width="84" height="22" fill="#f9c9c9" stroke="#b03030"/>')
    o.append(f'<text x="892" y="{mid+67}" text-anchor="middle">zero</text>')
    o.append("</svg>")
    return "\n".join(o)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("design_id", nargs="?")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--manifest", default="designs/manifest.csv")
    ap.add_argument("--only", default="", help="dup_report.csv: draw only designs with keep=1")
    ap.add_argument("--out", default="diagrams")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    if a.all:
        ids = [r["design_id"] for r in csv.DictReader(open(a.manifest))]
        if a.only:
            keep = {r["design_id"] for r in csv.DictReader(open(a.only)) if r["keep"] == "1"}
            ids = [d for d in ids if d in keep]
    elif a.design_id:
        ids = [a.design_id]
    else:
        sys.exit("give a design id or --all")
    for d in ids:
        open(f"{a.out}/{d}.svg", "w").write(diagram(d))
    print(f"wrote {len(ids)} diagrams to {a.out}/")


if __name__ == "__main__":
    main()
