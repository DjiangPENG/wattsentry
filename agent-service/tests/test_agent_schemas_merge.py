from app.agents import schemas


def test_merge_additional_info_returns_right_when_left_empty():
    right = {"m1": {"ref": 1}}

    assert schemas.merge_additional_info({}, right) is right


def test_merge_additional_info_merges_and_overwrites_same_key():
    left = {"m1": {"a": 1}, "m2": {"b": 2}}
    right = {"m2": {"b": 3}, "m3": {"c": 4}}

    result = schemas.merge_additional_info(left, right)

    assert result is left
    assert left == {
        "m1": {"a": 1},
        "m2": {"b": 3},
        "m3": {"c": 4},
    }


def test_merge_additional_info_with_empty_right_keeps_left():
    left = {"m1": {"a": 1}}

    assert schemas.merge_additional_info(left, {}) is left
    assert left == {"m1": {"a": 1}}


def test_merge_trace_info_returns_right_when_left_empty():
    right = {"m1": [{"id": "step-1"}]}

    assert schemas.merge_trace_info({}, right) is right


def test_merge_trace_info_merges_and_overwrites_same_key():
    left = {"m1": [{"id": "old"}], "m2": [{"id": "keep"}]}
    right = {"m2": [{"id": "new"}]}

    result = schemas.merge_trace_info(left, right)

    assert result is left
    assert left == {
        "m1": [{"id": "old"}],
        "m2": [{"id": "new"}],
    }


def test_merge_trace_info_with_empty_right_keeps_left():
    left = {"m1": [{"id": "step-1"}]}

    assert schemas.merge_trace_info(left, {}) is left
