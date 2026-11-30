from uuid import UUID

MARKDOWN = """# 第一章 概述

第一章正文。

## 1.1 巡检

巡检正文。

### 1.1.1 电池

电池正文。

## 1.2 安全

安全正文。

# 第二章 故障

故障正文。
"""


def test_parent_chunks_split_by_header_hierarchy(rag_pipeline, knowledge_doc):
    parents, _ = rag_pipeline._chunk(MARKDOWN, knowledge_doc)

    assert [parent.section_path for parent in parents] == [
        ["第一章 概述"],
        ["第一章 概述", "1.1 巡检"],
        ["第一章 概述", "1.1 巡检", "1.1.1 电池"],
        ["第一章 概述", "1.2 安全"],
        ["第二章 故障"],
    ]
    assert [parent.content for parent in parents] == [
        "第一章正文。",
        "巡检正文。",
        "电池正文。",
        "安全正文。",
        "故障正文。",
    ]
    for parent in parents:
        assert parent.doc_id == 7
        assert parent.doc_name == "battery.md"
        assert isinstance(parent.id, UUID)


def test_child_chunks_link_parent_and_prefix_section_path(
    rag_pipeline,
    knowledge_doc,
):
    parents, children = rag_pipeline._chunk(MARKDOWN, knowledge_doc)
    section_path_by_parent = {
        str(parent.id): parent.section_path for parent in parents
    }

    assert len(children) == len(parents)
    for child in children:
        parent_id = child.metadata["parent_id"]
        section_path = section_path_by_parent[parent_id]
        prefix = "\n".join(section_path) + "\n"

        assert child.metadata["doc_id"] == 7
        assert child.page_content.startswith(prefix)


def test_long_section_is_split_into_multiple_children(
    rag_pipeline,
    knowledge_doc,
):
    body = "这是一段用于测试切分的正文。" * 80
    markdown = f"# 长章节\n\n{body}\n"

    parents, children = rag_pipeline._chunk(markdown, knowledge_doc)

    assert len(parents) == 1
    assert parents[0].section_path == ["长章节"]
    assert parents[0].content == body

    prefix = "长章节\n"
    assert len(children) > 1
    for child in children:
        assert child.page_content.startswith(prefix)
        assert len(child.page_content) - len(prefix) <= 500


def test_markdown_without_headers_becomes_single_parent(
    rag_pipeline,
    knowledge_doc,
):
    markdown = "没有标题的正文。\n第二段。"

    parents, children = rag_pipeline._chunk(markdown, knowledge_doc)

    assert len(parents) == 1
    assert parents[0].section_path == []
    assert parents[0].content == markdown

    assert len(children) == 1
    assert children[0].page_content == "\n" + markdown
