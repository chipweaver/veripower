# shellcheck shell=sh
# Set LIB_DB (a Tcl list of linked .db paths) and STRIP_PATH for PT-PX here
# or in the calling environment. STRIP_PATH is the captured DUT hierarchy.
# The experiment's compile/run scripts own simulator, model and service setup.
# Leave POWER_TOP empty to infer the top from a single synthesis netlist.
