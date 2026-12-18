module multiplier_shift_add(
    input wire [7:0] a,b,
    output reg [15:0] product
);
    integer i;
    always @* begin
        product=0;
        for(i=0;i<8;i=i+1)
            if(b[i])
                product=product+({8'b0,a} << i);
    end
endmodule
