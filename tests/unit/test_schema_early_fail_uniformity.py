"""Schema-vs-early-fail uniformity.

Lock the if/then-gated pass-only required fields pattern. Without this,
a task shipping unconditional `required: [ppa_actual]` (or similar
pass-only field) rejects a minimum status=fail result.json, causing
the kernel to mark the run "invalid" and silently swallow the fail signal.

Anchor: 2026-05-10 review round, 3 same-class fixes in 5 days —
synthesis 3250876, timing-analysis b0df23d, power-analysis 357a525.

Locked invariant: every task's schema accepts the smallest valid
status=fail envelope (envelope-required fields + task_specific.fail_reason).
Uniformly: no task asks for a second field on a failure.
"""

import pytest

from framework.scripts import rules, store


@pytest.mark.parametrize("task", rules.FORWARD_PRIORITY)
def test_schema_validates_minimum_fail_envelope(task):
    task_specific = {"fail_reason": "test fail"}

    result = {
        "task": task,
        "module": "M",
        "produced_at": "2026-05-12T00:00:00Z",
        "status": "fail",
        "artifacts": [],
        "task_specific": task_specific,
    }

    err = store.validate_result(task, result)
    assert err is None, f"task {task}: minimum status=fail envelope rejected: {err}"


# A verdict must name the measurement behind it. The obligation used to be a second array
# (`ppa_actual`) that had to travel beside `requirements[]`; nothing ever read it, and presence
# is not connection — the two were never joined. It is now on the verdict itself, where the
# reader is, and reap carries it into the signoff basis.
VERDICT_WITHOUT_ITS_MEASUREMENT = {
    "synthesis": [{"id": "R-1", "met": False, "actual": 1234.0}],
    "power-analysis": [{"id": "R-1", "met": False, "actual": 12.0}],
}


def fail_result(task, task_specific):
    return {
        "task": task,
        "module": "M",
        "produced_at": "2026-06-15T00:00:00Z",
        "status": "fail",
        "artifacts": [],
        "task_specific": task_specific,
    }


@pytest.mark.parametrize("task", sorted(VERDICT_WITHOUT_ITS_MEASUREMENT))
def test_a_verdict_without_its_measurement_is_rejected(task):
    err = store.validate_result(
        task,
        fail_result(
            task,
            {
                "fail_reason": "requirement(s) not met: R-1",
                "requirements": VERDICT_WITHOUT_ITS_MEASUREMENT[task],
            },
        ),
    )
    assert err is not None, (
        f"task {task}: a verdict was accepted without naming what it measured"
    )

    # The same verdict, naming what it measured, validates.
    named = [
        {**v, "measured": "area.rpt Total cell area"}
        for v in VERDICT_WITHOUT_ITS_MEASUREMENT[task]
    ]
    err = store.validate_result(
        task,
        fail_result(
            task, {"fail_reason": "requirement(s) not met: R-1", "requirements": named}
        ),
    )
    assert err is None, f"task {task}: a named verdict rejected: {err}"

    # And an early fail, which carries neither because no gate ran, stays valid.
    err = store.validate_result(
        task,
        fail_result(task, {"fail_reason": "no license"}),
    )
    assert err is None, f"task {task}: early fail rejected: {err}"
