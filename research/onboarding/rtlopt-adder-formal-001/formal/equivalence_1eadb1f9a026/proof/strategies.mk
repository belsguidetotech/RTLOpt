.DEFAULT_GOAL := all

strategies/adder.reg_0/induction/status:
	@echo "Running strategy 'induction' on 'adder.reg_0'.."
	@bash -c "cd strategies/adder.reg_0/induction; source run.sh"

strategies/adder.mux_1/induction/status:
	@echo "Running strategy 'induction' on 'adder.mux_1'.."
	@bash -c "cd strategies/adder.mux_1/induction; source run.sh"

strategies/adder.mux_0/induction/status:
	@echo "Running strategy 'induction' on 'adder.mux_0'.."
	@bash -c "cd strategies/adder.mux_0/induction; source run.sh"

strategies/adder.Add_0/induction/status:
	@echo "Running strategy 'induction' on 'adder.Add_0'.."
	@bash -c "cd strategies/adder.Add_0/induction; source run.sh"

.PHONY: all summary
all: strategies/adder.Add_0/induction/status strategies/adder.mux_0/induction/status strategies/adder.mux_1/induction/status strategies/adder.reg_0/induction/status
	$(MAKE) -f strategies.mk summary
summary:
	@rc=0 ; \
	while read f; do \
		p=$${f#strategies/} ; p=$${p%/*/status} ; \
		if grep -q "PASS" $$f ; then \
			echo "* Successfully proved equivalence of partition $$p" ; \
		else \
			echo "* Failed to prove equivalence of partition $$p" ; rc=1 ; \
		fi ; \
	done < summary_targets.list ; \
	if [ "$$rc" -eq 0 ] ; then \
		echo "* Successfully proved designs equivalent" ; \
	fi
