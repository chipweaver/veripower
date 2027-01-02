# shellcheck shell=sh

MODULE="${MODULE:-MY_MODULE}"
TOP="${TOP:-MY_TOP}"
TB_TOP="${TB_TOP:-${TOP}_tb_top}"
PYTHON="${PYTHON:-python3}"
# UVM_HOME is required for compilation and simulation, not report processing.
# Example: export UVM_HOME=/home/eda/UVM/uvm-1.1d
UVM_HOME="${UVM_HOME:-}"

TESTLIST_JSON="${TESTLIST_JSON:-tests/testlist.json}"
RUN_LOG_DIR="${RUN_LOG_DIR:-logs}"
COMPILE_LOG="${COMPILE_LOG:-$RUN_LOG_DIR/compile.log}"
VCS_COV="${VCS_COV:--cm line+cond+branch+tgl+fsm}"
SEED="${SEED:-$($PYTHON -c 'from random import randint; print(randint(0,99999999))')}"
# Concurrent simulations: about 80% of the CPUs.
SIM_JOBS="${SIM_JOBS:-$(($(nproc) * 4 / 5 > 1 ? $(nproc) * 4 / 5 : 1))}"

export MODULE TOP TB_TOP PYTHON UVM_HOME
export TESTLIST_JSON COMPILE_LOG RUN_LOG_DIR VCS_COV SEED SIM_JOBS
