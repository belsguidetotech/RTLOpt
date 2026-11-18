yosys -ql run.log run.ys
if grep "SAT temporal induction proof finished - model found for base case: FAIL!" run.log > /dev/null ; then
	echo FAIL > status
	echo "Could not prove equivalence of partition 'fsm.data_out' using strategy 'induction': partitions not equivalent"
elif grep "Reached maximum number of time steps -> proof failed." run.log > /dev/null ; then
	echo UNKNOWN > status
	echo "Could not prove equivalence of partition 'fsm.data_out' using strategy 'induction': equivalence unknown"
elif grep "Interrupted SAT solver: TIMEOUT!" run.log > /dev/null ; then
	echo UNKNOWN > status
	echo "Could not prove equivalence of partition 'fsm.data_out' using strategy 'induction': timeout"
elif grep "Induction step proven: SUCCESS!" run.log > /dev/null ; then
	echo PASS > status
	echo "Proved equivalence of partition 'fsm.data_out' using strategy 'induction'"
else
	echo ERROR > status
	echo "Execution of strategy 'induction' on partition 'fsm.data_out' encountered an error.
Details can be found in '/Users/bellaho/Desktop/skillbuilder/0ml/computing/RTLOpt/research/physical_preflight/rtlopt-fsm-expert-v1/formal/equivalence_8a6e587fe10c/proof/strategies/fsm.data_out/induction/run.log'."
	exit 1
fi
exit 0

