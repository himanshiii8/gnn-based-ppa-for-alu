// w4_m03_ripple_na: width=4 ops=ADD+SUB adder=ripple shifter=na
module alu_w4_m03_ripple_na (
    input  [3:0] a, b,
    input  [2:0] opcode,
    output reg [3:0] result,
    output zero
);
    wire sub = (opcode == 3'd1);
    wire [3:0] bm = b ^ {4{sub}};
    wire [3:0] sum;
    wire [3:0] p = a ^ bm;
    wire [3:0] g = a & bm;
    wire [4:0] c;
    assign c[0] = sub;
    assign c[1] = g[0] | (p[0] & c[0]);
    assign c[2] = g[1] | (p[1] & c[1]);
    assign c[3] = g[2] | (p[2] & c[2]);
    assign c[4] = g[3] | (p[3] & c[3]);
    assign sum = p ^ c[3:0];
    always @(*) begin
        case (opcode)
            3'd0: result = sum;
            3'd1: result = sum;
            default: result = {4{1'b0}};
        endcase
    end
    assign zero = (result == {4{1'b0}});
endmodule
