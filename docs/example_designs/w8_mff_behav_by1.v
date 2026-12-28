// w8_mff_behav_by1: width=8 ops=ADD+SUB+AND+OR+XOR+NOT+SHL+SHR adder=behav shifter=by1
module alu_w8_mff_behav_by1 (
    input  [7:0] a, b,
    input  [2:0] opcode,
    output reg [7:0] result,
    output zero
);
    wire sub = (opcode == 3'd1);
    wire [7:0] bm = b ^ {8{sub}};
    wire [7:0] sum;
    assign sum = a + bm + sub;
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
