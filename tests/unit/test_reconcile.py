from cegep_mcp.core.reconcile import check, summarize


def test_states():
    assert check("c", "documents", 5, 5, 5)["state"] == "ok"
    assert check("c", "documents", 5, 4, 4)["state"] == "listing_mismatch"
    assert check("c", "documents", 5, 5, 3)["state"] == "not_all_indexed"
    assert check("c", "documents", 5, None, 3)["state"] == "read_failed"
    assert check("c", "documents", None, 5, 5)["state"] == "unverifiable"
    assert check("c", "grades_weight", 53.18, 53.19, None, tolerance=0.06)["state"] == "ok"
    assert (
        check("c", "grades_weight", 53.18, 55.0, None, tolerance=0.06)["state"]
        == "listing_mismatch"
    )


def test_unverifiable_is_a_gap_not_a_pass_and_failures_block():
    ok = check("c", "documents", 1, 1, 1)
    gap = check("c", "grades_weight", None, 3.0, None)
    bad = check("d", "documents", 2, 1, 1)
    assert summarize([ok])["complete"] is True
    summary = summarize([ok, gap])
    assert summary["verified"] is True and summary["complete"] is False
    assert summary["unverifiable"] == [gap]
    assert summarize([ok, bad])["verified"] is False
    assert summarize([])["verified"] is False
