`timescale 1ns/1ps

module rtlopt_alu64_tb;
    reg [63:0] a;
    reg [63:0] b;
    reg [2:0] Oper;
    wire [63:0] sum;
    integer checks = 0;
    integer bit_index;
    integer op_index;
    integer trial;
    reg [63:0] rng = 64'h7af08e622c4a9b31;
    reg [63:0] rand_a;
    reg [63:0] rand_b;

    alu_64bit dut (.a(a), .b(b), .Oper(Oper), .sum(sum));

    function [63:0] step_random;
        input [63:0] prior;
        reg [63:0] x;
        begin
            x = prior ^ (prior << 13);
            x = x ^ (x >> 7);
            x = x ^ (x << 17);
            step_random = x;
        end
    endfunction

    task automatic check_case;
        input [63:0] lhs;
        input [63:0] rhs;
        input [2:0] opcode;
        reg [63:0] expected;
        begin
            case (opcode)
                3'd0: expected = lhs + rhs;
                3'd1: expected = lhs - rhs;
                3'd2: expected = rhs - lhs;
                3'd3: expected = lhs | rhs;
                3'd4: expected = lhs & rhs;
                3'd5: expected = lhs ^ rhs;
                3'd6: expected = ~(lhs ^ rhs);
                3'd7: expected = 64'd0;
                default: expected = 64'hxxxxxxxxxxxxxxxx;
            endcase
            a = lhs;
            b = rhs;
            Oper = opcode;
            #1;
            if (sum !== expected) begin
                $display("ALU64_MISMATCH check=%0d op=%0d a=%016h b=%016h got=%016h want=%016h",
                    checks, opcode, lhs, rhs, sum, expected);
                $fatal(1, "ALU64 functional mismatch");
            end
            checks = checks + 1;
        end
    endtask

    initial begin
        #1;
        for (op_index = 0; op_index < 8; op_index = op_index + 1) begin
            check_case(64'h0, 64'h0, op_index[2:0]);
            check_case(64'h0, 64'hffffffffffffffff, op_index[2:0]);
            check_case(64'hffffffffffffffff, 64'h1, op_index[2:0]);
            check_case(64'hffffffffffffffff, 64'hffffffffffffffff, op_index[2:0]);
            check_case(64'h7fffffffffffffff, 64'h1, op_index[2:0]);
            check_case(64'h8000000000000000, 64'h8000000000000000, op_index[2:0]);
            check_case(64'h8000000000000000, 64'h7fffffffffffffff, op_index[2:0]);
            check_case(64'haaaaaaaaaaaaaaaa, 64'h5555555555555555, op_index[2:0]);
            check_case(64'h0123456789abcdef, 64'hfedcba9876543210, op_index[2:0]);
            check_case(64'h1, 64'h0, op_index[2:0]);
            for (bit_index = 0; bit_index < 64; bit_index = bit_index + 1) begin
                check_case(64'h1 << bit_index, 64'h1 << (63-bit_index), op_index[2:0]);
                check_case(~(64'h1 << bit_index), 64'h1 << bit_index, op_index[2:0]);
            end
            for (trial = 0; trial < 512; trial = trial + 1) begin
                rng = step_random(rng);
                rand_a = rng;
                rng = step_random(rng);
                rand_b = rng;
                check_case(rand_a, rand_b, op_index[2:0]);
            end
        end
        if (checks < 5000) $fatal(1, "ALU64 test coverage too low");
        $display("RTLRECIPE_ALU64_PASS checks=%0d", checks);
        $finish;
    end
endmodule
