module elastic_exec16 (
    input wire clk, rst, in_valid,
    input wire [1:0] op,
    input wire [15:0] a, b,
    output wire in_ready,
    output wire out_valid,
    output wire [31:0] result,
    input wire out_ready
);
    reg v1, v2;
    reg [1:0] op1;
    reg [15:0] a1, b1;
    reg [31:0] r2;
    reg [31:0] computed;
    wire ready2 = !v2 || out_ready;
    assign in_ready = !v1 || ready2;
    assign out_valid = v2;
    assign result = v2 ? r2 : 32'd0;
    always @* begin
        case (op1)
            2'd0: computed = {16'd0,a1} + {16'd0,b1};
            2'd1: computed = a1 * b1;
            2'd2: computed = {16'd0, (a1 ^ b1)};
            2'd3: computed = {16'd0, (a1 < b1 ? a1 : b1)};
            default: computed = 0;
        endcase
    end
    always @(posedge clk) begin
        if (rst) begin
            v1 <= 0; v2 <= 0;
            op1 <= 0; a1 <= 0; b1 <= 0; r2 <= 0;
        end else begin
            if (ready2) begin
                v2 <= v1;
                if (v1) r2 <= computed;
            end
            if (in_ready) begin
                v1 <= in_valid;
                if (in_valid) begin op1 <= op; a1 <= a; b1 <= b; end
            end
        end
    end
endmodule
