import pytest

from app.rag.query_concepts import split_query_concepts


@pytest.mark.parametrize("separator", ["；", ";", "，", ",", "/", "／"])
def test_split_on_each_separator(separator):
    query = f"检查冷却液{separator}检查风扇"

    assert split_query_concepts(query) == ["检查冷却液", "检查风扇"]


def test_split_preserves_fragment_order():
    query = "检查冷却液；检查风扇，检查滤网"

    assert split_query_concepts(query) == ["检查冷却液", "检查风扇", "检查滤网"]


def test_short_fragment_is_dropped():
    query = "检查冷却液；风；检查滤网"

    assert split_query_concepts(query) == ["检查冷却液", "检查滤网"]


def test_fragment_starting_with_this_is_dropped():
    query = "检查冷却液；检查风扇；这不重要"

    assert split_query_concepts(query) == ["检查冷却液", "检查风扇"]


def test_single_valid_fragment_falls_back_to_original():
    query = "检查冷却液；风"

    assert split_query_concepts(query) == ["检查冷却液；风"]


def test_eight_fragments_are_allowed():
    query = "；".join(f"检查项目{index}" for index in range(1, 9))

    assert split_query_concepts(query) == [
        f"检查项目{index}" for index in range(1, 9)
    ]


def test_more_than_eight_fragments_falls_back():
    query = "；".join(f"检查项目{index}" for index in range(1, 10))

    assert split_query_concepts(query) == [query]


def test_no_separator_falls_back():
    query = "液冷储能系统的冷却液液位低于 MIN 时应如何处理？"

    assert split_query_concepts(query) == [query]


def test_whitespace_is_trimmed():
    query = "  检查冷却液 ；  检查风扇  "

    assert split_query_concepts(query) == ["检查冷却液", "检查风扇"]


def test_empty_query_returns_empty_list():
    assert split_query_concepts("   ") == []
