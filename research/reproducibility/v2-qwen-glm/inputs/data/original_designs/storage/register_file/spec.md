# register_file

8 registers of 16 bits; two asynchronous read ports and one synchronous write port. Synchronous active-high reset clears all eight words and overrides write enable. Writes on rising edge update exactly one word; read outputs immediately reflect addressed state, including the updated word after the edge. Register 0 is ordinary storage. No write when we=0.
