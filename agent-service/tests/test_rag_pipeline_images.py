def test_rewrite_image_links_points_to_asset_route(rag_pipeline):
    markdown = (
        '前 ![图1](./images/pic.png) 中 ![图2](images/raw.jpg "说明") 后'
    )

    rewritten = rag_pipeline._rewrite_image_links(
        markdown,
        doc_id=7,
        image_names={"pic.png": "pic.png", "raw.jpg": "renamed.jpg"},
    )

    assert rewritten == (
        "前 ![图1](/api/v1/documents/7/assets/pic.png) "
        '中 ![图2](/api/v1/documents/7/assets/renamed.jpg "说明") 后'
    )


def test_rewrite_image_links_keeps_unknown_images(rag_pipeline):
    markdown = "![图](images/missing.png)"

    rewritten = rag_pipeline._rewrite_image_links(markdown, 7, {})

    assert rewritten == markdown


def test_count_image_refs_counts_all_markdown_images(rag_pipeline):
    markdown = "![a](x.png) 文本 ![b](images/y.jpg) ![c](no-route)"

    assert rag_pipeline._count_image_refs(markdown) == 3
    assert rag_pipeline._count_image_refs("没有图片") == 0
