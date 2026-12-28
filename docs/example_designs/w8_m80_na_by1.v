// w8_m80_na_by1: width=8 ops=SHR adder=na shifter=by1
module alu_w8_m80_na_by1 (
    input  [7:0] a, b,
    input  [2:0] opcode,
    output reg [7:0] result,
    output zero
);
    wire [7:0] shr_res = a >> 1;
    always @(*) begin
        case (opcode)
            3'd7: result = shr_res;
            default: result = {8{1'b0}};
        endcase
    end
    assign zero = (result == {8{1'b0}});
endmodule
