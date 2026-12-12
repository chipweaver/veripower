# Recommended Engineering Practices

## Early design evaluation

During hardware design, use Synopsys Design Compiler with `compile -map_effort medium`
for quick feedback on critical timing paths and a preliminary area estimate.
When a particular design risk needs clarification, start with a focused run before
considering an evaluation of the full design.

## Waiting for long tool runs

For long tool runs, wait for completion or error notifications whenever possible.
If polling is necessary, have code check an explicit completion condition. Call the
model again only when the run completes, an error is reported, or an infrequent
fallback check is due. Avoid repeatedly reading the same log when there is no new
information.
