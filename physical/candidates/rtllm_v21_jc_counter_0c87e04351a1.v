`timescale 1ns/1ns

module verified_JC_counter(
   input                clk ,
   input                rst_n,
 
   output reg [63:0]     Q  
);
    reg [63:0] next_Q;
    
    always @ (posedge clk or negedge rst_n) begin
       if (!rst_n)
          Q <= 64'd0;
       else
          Q <= next_Q;
    end
    
    assign next_Q = Q[0] ? {1'b0, Q[63:1]} : {1'b1, Q[63:1]};
    
endmodule
