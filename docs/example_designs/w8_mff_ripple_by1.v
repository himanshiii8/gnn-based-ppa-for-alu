// w8_mff_ripple_by1: width=8 ops=ADD+SUB+AND+OR+XOR+NOT+SHL+SHR adder=ripple shifter=by1
module alu_w8_mff_ripple_by1 (
    input  [7:0] a, b,
    input  [2:0] opcode,
    output reg [7:0] result,
    output zero
);
    wire sub = (opcode == 3'd1);
    wire [7:0] bm = b ^ {8{sub}};
    wire [7:0] sum;
    wire [7:0] p = a ^ bm;
    wire [7:0] g = a & bm;
    wire [8:0] c;
    assign c[0] = sub;
    assign c[1] = g[0] | (p[0] & c[0]);
    assign c[2] = g[1] | (p[1] & c[1]);
    assign c[3] = g[2] | (p[2] & c[2]);
    assign c[4] = g[3] | (p[3] & c[3]);
    assign c[5] = g[4] | (p[4] & c[4]);
    assign c[6] = g[5] | (p[5] & c[5]);
    assign c[7] = g[6] | (p[6] & c[6]);
    assign c[8] = g[7] | (p[7] & c[7]);
    assign sum = p ^ c[7:0];
    wire [7:0] shl_res = a << 1;
    wire [7:0] shr_res = a >> 1;
    always @(*) begin
        case (opcode)
            3'd0: result = sum;
            3'd1: result = sum;
            3'd2: result = a & b;
            3'd3: result = a | b;
            3'd4: result = a ^ b;
            3'd5: result = ~a;
            3'd6: result = shl_res;
            3'd7: result = shr_res;
            default: result = {8{1'b0}};
        endcase
    end
    assign zero = (result == {8{1'b0}});
endmodule
