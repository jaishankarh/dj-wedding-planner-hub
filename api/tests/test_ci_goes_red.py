def test_deliberate_failure_to_prove_ci_goes_red():
    assert False, "deliberate failure (#60): CI must be red; this commit is reverted right after"
