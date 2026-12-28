#!/usr/bin/env python3
"""
Step 2: Verilog generator for the ALU design knobs (see knobs.md).

Knobs
  width    : 4, 8, 16, 32, 64 (powers of two)
  op subset: any non-empty subset of ADD,SUB,AND,OR,XOR,NOT,SHL,SHR
  adder    : ripple | cla | behav | ksa | bka | csel   (only if ADD or SUB in subset)
  shifter  : by1 | barrel           (only if SHL or SHR in subset)

Every design has the same ports:
  input [W-1:0] a, b ; input [2:0] opcode ; output reg [W-1:0] result ; output zero
Opcode codes are fixed for all designs, unused codes give result = 0.

Usage
  python gen_designs.py --count                       # just count designs
  python gen_designs.py --widths 4 8 --out designs    # write .v files
  python gen_designs.py --out designs                 # all 16 widths
"""
import argparse, os
from itertools import combinations

WIDTHS = [4, 8, 16, 32, 64]
HELD_OUT_WIDTH = None          # no width is held out any more
OPS = ["ADD", "SUB", "AND", "OR", "XOR", "NOT", "SHL", "SHR"]
CODE = {"ADD": 0, "SUB": 1, "AND": 2, "OR": 3, "XOR": 4, "NOT": 5, "SHL": 6, "SHR": 7}
ADDERS = ["ripple", "cla", "behav", "ksa", "bka", "csel"]
SHIFTERS = ["by1", "barrel"]


def mask_of(ops):
    return sum(1 << CODE[o] for o in ops)


def enumerate_designs(widths=WIDTHS):
    """Yield one dict per DISTINCT design (irrelevant knobs collapsed to 'na')."""
    for W in widths:
        for r in range(1, len(OPS) + 1):
            for sub in combinations(OPS, r):
                has_arith = "ADD" in sub or "SUB" in sub
                has_shift = "SHL" in sub or "SHR" in sub
                for ad in (ADDERS if has_arith else ["na"]):
                    for sh in (SHIFTERS if has_shift else ["na"]):
                        did = f"w{W}_m{mask_of(sub):02x}_{ad}_{sh}"
                        yield {"id": did, "W": W, "ops": sub, "adder": ad, "shifter": sh,
                               "held_out": W == HELD_OUT_WIDTH}


# ---------------------------------------------------------------- adders
def _adder_ripple(W):
    L = ["    wire [%d:0] p = a ^ bm;" % (W - 1),
         "    wire [%d:0] g = a & bm;" % (W - 1),
         "    wire [%d:0] c;" % W,
         "    assign c[0] = sub;"]
    for i in range(W):
        L.append(f"    assign c[{i+1}] = g[{i}] | (p[{i}] & c[{i}]);")
    L.append("    assign sum = p ^ c[%d:0];" % (W - 1))
    return L


def _adder_cla(W, block=4):
    """4-bit lookahead blocks, carry rippling between blocks."""
    L = ["    wire [%d:0] p = a ^ bm;" % (W - 1),
         "    wire [%d:0] g = a & bm;" % (W - 1),
         "    wire [%d:0] c;" % W,
         "    assign c[0] = sub;"]
    for s in range(0, W, block):
        e = min(s + block, W) - 1
        for j in range(s, e + 1):
            terms = [f"g[{j}]"]
            for i in range(j - 1, s - 1, -1):          # p[j]..p[i+1] & g[i]
                terms.append(" & ".join([f"p[{k}]" for k in range(j, i, -1)] + [f"g[{i}]"]))
            terms.append(" & ".join([f"p[{k}]" for k in range(j, s - 1, -1)] + [f"c[{s}]"]))
            L.append(f"    assign c[{j+1}] = " + " | ".join(f"({t})" for t in terms) + ";")
    L.append("    assign sum = p ^ c[%d:0];" % (W - 1))
    return L


def _prefix_adder(W, schedule):
    """Parallel-prefix adder. schedule = list of stages; each stage = list of (i, j) meaning
    'combine position i with position j (j < i)'. All combines in a stage read the values
    from before that stage. The carry-in (sub) is folded into bit 0."""
    L = ["    wire [%d:0] p = a ^ bm;" % (W - 1),
         "    wire [%d:0] g = a & bm;" % (W - 1),
         "    wire [%d:0] c;" % W,
         "    assign c[0] = sub;",
         "    wire gf0 = g[0] | (p[0] & sub);"]
    G = {i: (f"g[{i}]" if i else "gf0") for i in range(W)}
    P = {i: f"p[{i}]" for i in range(W)}
    n = 0
    for stage in schedule:
        newG, newP = dict(G), dict(P)
        for i, j in stage:
            n += 1
            L.append(f"    wire pg{n} = {G[i]} | ({P[i]} & {G[j]});")
            L.append(f"    wire pp{n} = {P[i]} & {P[j]};")
            newG[i], newP[i] = f"pg{n}", f"pp{n}"
        G, P = newG, newP
    for i in range(W):
        L.append(f"    assign c[{i+1}] = {G[i]};")
    L.append("    assign sum = p ^ c[%d:0];" % (W - 1))
    return L


def _adder_ksa(W):
    """Kogge-Stone: log2(W) stages, every position combines with the one d places below."""
    sched, d = [], 1
    while d < W:
        sched.append([(i, i - d) for i in range(d, W)])
        d *= 2
    return _prefix_adder(W, sched)


def _adder_bka(W):
    """Brent-Kung: up-sweep then down-sweep, fewer cells than Kogge-Stone, about 2*log2(W) stages."""
    sched, ups, d = [], [], 1
    while d < W:
        sched.append([(i, i - d) for i in range(2 * d - 1, W, 2 * d)])
        ups.append(d)
        d *= 2
    for d in reversed(ups[:-1]):
        sched.append([(i, i - d) for i in range(3 * d - 1, W, 2 * d)])
    return _prefix_adder(W, [st for st in sched if st])


def _adder_csel(W, block=4):
    """Carry-select: first block ripples; later blocks compute sums for carry-in 0 and 1,
    then a mux picks one using the carry from the block before."""
    L = ["    wire [%d:0] p = a ^ bm;" % (W - 1),
         "    wire [%d:0] g = a & bm;" % (W - 1),
         "    wire [%d:0] c;" % W,
         "    assign c[0] = sub;"]
    for s in range(0, W, block):
        e = min(s + block, W) - 1
        if s == 0:
            for j in range(s, e + 1):
                L.append(f"    assign c[{j+1}] = g[{j}] | (p[{j}] & c[{j}]);")
                L.append(f"    assign sum[{j}] = p[{j}] ^ c[{j}];")
            continue
        for j in range(s, e + 1):
            a0 = "1'b0" if j == s else f"k0_{j}"        # chain assuming block carry-in = 0
            a1 = "1'b1" if j == s else f"k1_{j}"        # chain assuming block carry-in = 1
            L.append(f"    wire k0_{j+1} = g[{j}] | (p[{j}] & {a0});")
            L.append(f"    wire k1_{j+1} = g[{j}] | (p[{j}] & {a1});")
            L.append(f"    assign sum[{j}] = c[{s}] ? (p[{j}] ^ {a1}) : (p[{j}] ^ {a0});")
        L.append(f"    assign c[{e+1}] = c[{s}] ? k1_{e+1} : k0_{e+1};")
    return L


def _adder_behav(W):
    return ["    assign sum = a + bm + sub;"]


# ---------------------------------------------------------------- shifters
def _shifter(W, name, kind, direction):
    """direction: '<<' or '>>'. Result wire is <name>_res."""
    if kind == "by1":
        return [f"    wire [{W-1}:0] {name}_res = a {direction} 1;"]
    k = (W - 1).bit_length()
    L = [f"    wire [{W-1}:0] {name}_s0 = a;"]
    for i in range(k):
        L.append(f"    wire [{W-1}:0] {name}_s{i+1} = b[{i}] ? ({name}_s{i} {direction} {1 << i}) : {name}_s{i};")
    L.append(f"    wire [{W-1}:0] {name}_res = {name}_s{k};")
    return L


# ---------------------------------------------------------------- top
def make_verilog(d):
    W, ops, ad, sh = d["W"], d["ops"], d["adder"], d["shifter"]
    mod = "alu_" + d["id"]
    has_arith = ad != "na"
    L = [f"// {d['id']}: width={W} ops={'+'.join(ops)} adder={ad} shifter={sh}",
         f"module {mod} (",
         f"    input  [{W-1}:0] a, b,",
         "    input  [2:0] opcode,",
         f"    output reg [{W-1}:0] result,",
         "    output zero",
         ");"]
    if has_arith:
        sub_expr = "(opcode == 3'd1)" if "SUB" in ops else "1'b0"
        L += [f"    wire sub = {sub_expr};",
              f"    wire [{W-1}:0] bm = b ^ {{{W}{{sub}}}};",
              f"    wire [{W-1}:0] sum;"]
        L += {"ripple": _adder_ripple, "cla": _adder_cla, "behav": _adder_behav,
               "ksa": _adder_ksa, "bka": _adder_bka, "csel": _adder_csel}[ad](W)
    if "SHL" in ops:
        L += _shifter(W, "shl", sh, "<<")
    if "SHR" in ops:
        L += _shifter(W, "shr", sh, ">>")
    L += ["    always @(*) begin", "        case (opcode)"]
    expr = {"ADD": "sum", "SUB": "sum", "AND": "a & b", "OR": "a | b", "XOR": "a ^ b",
            "NOT": "~a", "SHL": "shl_res", "SHR": "shr_res"}
    for o in OPS:
        if o in ops:
            L.append(f"            3'd{CODE[o]}: result = {expr[o]};")
    L += [f"            default: result = {{{W}{{1'b0}}}};", "        endcase", "    end",
          f"    assign zero = (result == {{{W}{{1'b0}}}});", "endmodule"]
    return "\n".join(L) + "\n"


def make_tb(d, nvec=300):
    """Self-checking testbench against a plain behavioural golden model."""
    W, ops, sh = d["W"], d["ops"], d["shifter"]
    mod = "alu_" + d["id"]
    k = (W - 1).bit_length()
    shl = "a << 1" if sh == "by1" else f"a << b[{k-1}:0]"
    shr = "a >> 1" if sh == "by1" else f"a >> b[{k-1}:0]"
    g = {"ADD": "a + b", "SUB": "a - b", "AND": "a & b", "OR": "a | b", "XOR": "a ^ b",
         "NOT": "~a", "SHL": shl, "SHR": shr}
    cases = "\n".join(f"                3'd{CODE[o]}: golden = {g[o]};" for o in OPS if o in ops)
    return f"""`timescale 1ns/1ps
module tb;
    reg [{W-1}:0] a, b; reg [2:0] opcode;
    wire [{W-1}:0] result; wire zero;
    integer i, k, errors;
    reg [{W-1}:0] exp;
    {mod} dut (.a(a), .b(b), .opcode(opcode), .result(result), .zero(zero));
    function [{W-1}:0] golden;
        input [{W-1}:0] a, b; input [2:0] opcode;
        begin
            case (opcode)
{cases}
                default: golden = {{{W}{{1'b0}}}};
            endcase
        end
    endfunction
    task check; begin
        #1; exp = golden(a, b, opcode);
        if (result !== exp || zero !== (exp == 0)) begin
            errors = errors + 1;
            if (errors < 4) $display("MISMATCH op=%0d a=%0d b=%0d got=%0d exp=%0d", opcode, a, b, result, exp);
        end
    end endtask
    initial begin
        errors = 0;
        for (i = 0; i < 8; i = i + 1) begin
            opcode = i;
            a = 0; b = 0; check;
            a = {{{W}{{1'b1}}}}; b = {{{W}{{1'b1}}}}; check;
            a = {{{W}{{1'b1}}}}; b = 1; check;
            a = 1; b = {{{W}{{1'b1}}}}; check;
        end
        // long carry / borrow chains: all-propagate patterns and runs of ones, for every opcode
        for (i = 0; i < 8; i = i + 1) begin
            opcode = i;
            for (k = 0; k <= {W}; k = k + 1) begin
                a = ~({{{W}{{1'b1}}}} << k); b = 1; check;
                a = ({{{W}{{1'b1}}}} << k); b = ~({{{W}{{1'b1}}}} << k); check;
                a = {{$random, $random}}; b = ~a; check;
                b = ~a ^ ({W}'d1 << (k % {W})); check;
            end
        end
        for (i = 0; i < {nvec}; i = i + 1) begin
            a = {{$random, $random}}; b = {{$random, $random}}; opcode = $random; check;
        end
        if (errors == 0) $display("PASS"); else $display("FAIL %0d", errors);
        $finish;
    end
endmodule
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--widths", type=int, nargs="*", default=WIDTHS)
    ap.add_argument("--out", default="designs")
    ap.add_argument("--count", action="store_true", help="only count, write nothing")
    args = ap.parse_args()

    designs = list(enumerate_designs(args.widths))
    per_w = {}
    for d in designs:
        per_w[d["W"]] = per_w.get(d["W"], 0) + 1
    print("designs per width:", per_w)
    print("total designs:", len(designs),
          "| training:", sum(1 for d in designs if not d["held_out"]),
          "| held out:", sum(1 for d in designs if d["held_out"]))
    if args.count:
        return
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "manifest.csv"), "w") as m:
        m.write("design_id,W,op_mask,ops,adder,shifter,held_out\n")
        for d in designs:
            open(os.path.join(args.out, d["id"] + ".v"), "w").write(make_verilog(d))
            m.write(f"{d['id']},{d['W']},{mask_of(d['ops']):02x},{'+'.join(d['ops'])},"
                    f"{d['adder']},{d['shifter']},{int(d['held_out'])}\n")
    print(f"wrote {len(designs)} .v files + manifest.csv to {args.out}/")


if __name__ == "__main__":
    main()
