#!/usr/bin/env python3
"""
Make diagrams/index.html : a searchable list of designs; click one to see its block diagram.

  python3 make_gallery.py                          # every svg in diagrams/
  python3 make_gallery.py --only dup_report.csv    # only the distinct (kept) designs
Open diagrams/index.html in your browser. Type words such as:  w16 ksa barrel
"""
import argparse, csv, html, os, re

OPS = ["ADD", "SUB", "AND", "OR", "XOR", "NOT", "SHL", "SHR"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="diagrams")
    ap.add_argument("--only", default="", help="dup_report.csv: list only designs with keep=1")
    a = ap.parse_args()
    ids = sorted(f[:-4] for f in os.listdir(a.dir) if f.endswith(".svg"))
    if a.only:
        keep = {r["design_id"] for r in csv.DictReader(open(a.only)) if r["keep"] == "1"}
        ids = [d for d in ids if d in keep]
    rows = []
    for d in ids:
        m = re.fullmatch(r"w(\d+)_m([0-9a-f]{2})_(\w+)_(\w+)", d)
        if not m:
            continue
        W, mask, ad, sh = int(m.group(1)), int(m.group(2), 16), m.group(3), m.group(4)
        ops = [o for i, o in enumerate(OPS) if mask >> i & 1]
        rows.append((d, W, ops, ad, sh))
    body = "\n".join(
        f'<tr data-s="{html.escape((d + " " + " ".join(ops) + " " + ad + " " + sh + " " + str(W) + "bit").lower())}" '
        f'data-id="{d}"><td>{html.escape(d)}</td><td>{W}</td><td>{html.escape("+".join(ops))}</td>'
        f'<td>{ad}</td><td>{sh}</td></tr>' for d, W, ops, ad, sh in rows)
    page = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>ALU design block diagrams</title>
<style>
body{{margin:0;font-family:Arial,sans-serif;display:flex;height:100vh}}
#left{{width:520px;display:flex;flex-direction:column;border-right:1px solid #ccc}}
#bar{{padding:10px;background:#f4f4f4;border-bottom:1px solid #ccc}}
#q{{width:96%;padding:6px;font-size:14px}}
#count{{font-size:12px;color:#555;margin-top:4px}}
#list{{overflow:auto;flex:1}}
table{{border-collapse:collapse;width:100%;font-size:12px}}
th{{position:sticky;top:0;background:#e8e8e8;text-align:left;padding:4px 6px}}
td{{padding:3px 6px;border-bottom:1px solid #eee}}
tr.row:hover{{background:#eef6ff;cursor:pointer}}
tr.sel{{background:#cfe3ff}}
#right{{flex:1;overflow:auto;padding:10px}}
#hint{{color:#777}}
</style></head><body>
<div id="left"><div id="bar"><input id="q" placeholder="type words, e.g.  w16 ksa barrel   or   w4 add sub">
<div id="count"></div></div>
<div id="list"><table><thead><tr><th>design</th><th>W</th><th>operations</th><th>adder</th><th>shifter</th></tr></thead>
<tbody id="t">
{body}
</tbody></table></div></div>
<div id="right"><div id="hint">Click a design on the left to see its block diagram.</div><img id="view" style="max-width:100%"></div>
<script>
const rows=[...document.querySelectorAll('#t tr')];
rows.forEach(r=>r.classList.add('row'));
const q=document.getElementById('q'), cnt=document.getElementById('count'), view=document.getElementById('view');
function filt(){{
  const toks=q.value.toLowerCase().split(/\\s+/).filter(Boolean); let n=0;
  rows.forEach(r=>{{const ok=toks.every(t=>r.dataset.s.includes(t)); r.style.display=ok?'':'none'; if(ok)n++;}});
  cnt.textContent=n+' of '+rows.length+' designs';
}}
q.addEventListener('input',filt); filt();
rows.forEach(r=>r.addEventListener('click',()=>{{
  rows.forEach(x=>x.classList.remove('sel')); r.classList.add('sel');
  document.getElementById('hint').style.display='none'; view.src=r.dataset.id+'.svg';
}}));
</script></body></html>"""
    out = os.path.join(a.dir, "index.html")
    open(out, "w").write(page)
    print(f"wrote {out} listing {len(rows)} designs")


if __name__ == "__main__":
    main()
