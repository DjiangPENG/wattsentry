import asyncio
import importlib.util
import json
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = PROJECT_ROOT / "scripts" / "langfuse_dataset.py"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


mod = _load("langfuse_dataset_under_test", SCRIPT)


def _parent(
    doc_id: int = 101,
    section: tuple[str, ...] = ("日常维护", "冷却液"),
    content: str = "液位低于 MIN 时补充同型号冷却液，出现浑浊或异味时取样送检。",
    parent_id: uuid.UUID | None = None,
    doc_name: str = "storage_1500v_liquid_cooling_om.md",
):
    return SimpleNamespace(
        id=parent_id or uuid.uuid4(),
        doc_id=doc_id,
        doc_name=doc_name,
        section_path=list(section),
        content=content,
    )


def _seed(items: list[dict], fingerprint: str = "fp") -> dict:
    return {
        "schema_version": mod.SCHEMA_VERSION,
        "dataset": "wattsentry-retrieval-v1",
        "generated_at": "2026-12-12T00:00:00+00:00",
        "model": "deepseek-v4-flash",
        "prompt_sha256": "prompt",
        "collection": "wattsentry_docs",
        "embedding_model": "Qwen/Qwen3-Embedding-0.6B",
        "parent_count": 1,
        "kb_fingerprint": fingerprint,
        "items": items,
    }


def _item(parent, question="冷却液液位低时应该怎么处理？") -> dict:
    return mod.build_seed_item(
        parent,
        [parent],
        "wattsentry-retrieval-v1",
        question,
        parent.content,
        "easy",
        "deepseek-v4-flash",
    )


def test_stable_item_id_is_stable_and_dataset_scoped():
    first = mod.stable_item_id("ds-a", 101, ["日常维护"], "sha")
    second = mod.stable_item_id("ds-a", 101, ["日常维护"], "sha")
    other_dataset = mod.stable_item_id("ds-b", 101, ["日常维护"], "sha")
    other_content = mod.stable_item_id("ds-a", 101, ["日常维护"], "sha2")

    assert first == second
    assert first != other_dataset
    assert first != other_content


def test_kb_fingerprint_ignores_parent_uuid_but_tracks_content():
    content = "冷却液液位低于 MIN 时补充同型号冷却液。"
    first = _parent(content=content)
    second = _parent(content=content)
    changed = _parent(content=content + "新增一句。")

    assert mod.compute_kb_fingerprint([first]) == mod.compute_kb_fingerprint([second])
    assert mod.compute_kb_fingerprint([first]) != mod.compute_kb_fingerprint([changed])


def test_question_issues_accepts_clean_question():
    content = "液位低于 MIN 时补充同型号冷却液，出现浑浊或异味时取样送检。"
    assert mod.question_issues("冷却液液位低时应该怎么处理？", content, "液位低于 MIN 时补充同型号冷却液") == []


def test_question_issues_rejects_leak_context_and_bad_evidence():
    content = "液位低于 MIN 时补充同型号冷却液，出现浑浊或异味时取样送检。"
    leaks = mod.question_issues(
        "请说明液位低于MIN时补充同型号冷却液的做法？", content, content
    )
    context = mod.question_issues("该段说明了什么？", content, content)
    evidence = mod.question_issues("冷却液液位低时怎么办？", content, "原文没有这句")

    assert any("重合" in issue for issue in leaks)
    assert any("指代" in issue for issue in context)
    assert any("evidence" in issue for issue in evidence)


def test_gold_parent_ids_includes_exact_and_near_duplicates_only():
    content = "液位低于 MIN 时补充同型号冷却液，出现浑浊或异味时取样送检。"
    parent = _parent(content=content)
    duplicate = _parent(doc_id=102, content=content)
    near_duplicate = _parent(doc_id=103, content=content + "。")
    unrelated = _parent(doc_id=104, content="消防系统每季度检查喷头和探测器。")

    gold = mod.gold_parent_ids(parent, [parent, duplicate, near_duplicate, unrelated])

    assert set(gold) == {str(parent.id), str(duplicate.id), str(near_duplicate.id)}


def test_build_seed_item_shape_and_gold_docs():
    parent = _parent()
    item = _item(parent)

    assert item["id"] == mod.stable_item_id(
        "wattsentry-retrieval-v1", parent.doc_id, parent.section_path, item["content_sha256"]
    )
    assert item["parent_ids"] == [str(parent.id)]
    assert item["doc_ids"] == [parent.doc_id]
    assert item["schema_version"] == mod.SCHEMA_VERSION


def test_validate_seed_reports_missing_and_duplicate_items():
    parent = _parent()
    item = _item(parent)
    errors = mod.validate_seed(_seed([item, dict(item)]))
    assert any("重复" in error for error in errors)

    broken = dict(item)
    broken.pop("question")
    assert any("缺少 question" in error for error in mod.validate_seed(_seed([broken])))


def test_evaluate_retrieval_scores_rank_mrr_and_doc_hit():
    output = {"parent_ids": ["a", "b", "c"], "doc_ids": [101, 102, 103]}
    expected = {"parent_ids": ["c", "z"], "doc_ids": [103]}

    evaluations = {
        item.name: item.value
        for item in mod.evaluate_retrieval(
            input={"question": "q"},
            output=output,
            expected_output=expected,
            metadata={},
        )
    }

    assert evaluations == {
        "hit_at_1": 0.0,
        "hit_at_3": 1.0,
        "hit_at_5": 1.0,
        "mrr": pytest.approx(1 / 3),
        "doc_hit_at_5": 1.0,
    }


def test_evaluate_retrieval_handles_misses_and_empty_output():
    evaluations = {
        item.name: item.value
        for item in mod.evaluate_retrieval(
            input={},
            output={"parent_ids": [], "doc_ids": []},
            expected_output={"parent_ids": ["x"], "doc_ids": [101]},
            metadata=None,
        )
    }

    assert evaluations["hit_at_5"] == 0.0
    assert evaluations["mrr"] == 0.0
    assert evaluations["doc_hit_at_5"] == 0.0


def test_evaluate_run_aggregates_item_scores():
    def result(hit, mrr, doc_hit):
        return SimpleNamespace(
            evaluations=[
                SimpleNamespace(name="hit_at_5", value=hit),
                SimpleNamespace(name="mrr", value=mrr),
                SimpleNamespace(name="doc_hit_at_5", value=doc_hit),
            ]
        )

    evaluations = {
        item.name: item.value
        for item in mod.evaluate_run(
            item_results=[result(1.0, 1.0, 1.0), result(0.0, 0.0, 1.0)]
        )
    }

    assert evaluations == {
        "hit_at_5_rate": 0.5,
        "mean_mrr": 0.5,
        "mean_doc_hit_at_5": 1.0,
    }


class FakeLangfuse:
    def __init__(self, exists: bool = True):
        self.exists = exists
        self.created_datasets: list[dict] = []
        self.created_items: list[dict] = []

    def get_dataset(self, _name):
        if not self.exists:
            from langfuse.api import NotFoundError

            raise NotFoundError("not found")
        return SimpleNamespace(id="dataset-id", items=[])

    def create_dataset(self, **kwargs):
        self.created_datasets.append(kwargs)
        return SimpleNamespace(id="dataset-id", items=[])

    def create_dataset_item(self, **kwargs):
        self.created_items.append(kwargs)


def test_sync_seed_upserts_items_with_stable_id():
    parent = _parent()
    item = _item(parent)
    seed = _seed([item])
    client = FakeLangfuse(exists=False)

    mod.sync_seed(
        client,
        seed,
        check=False,
        live_fingerprint="fp",
        allow_kb_changed=False,
    )

    assert client.created_datasets[0]["name"] == "wattsentry-retrieval-v1"
    assert client.created_items == [
        {
            "dataset_name": "wattsentry-retrieval-v1",
            "id": item["id"],
            "input": {"question": item["question"]},
            "expected_output": {
                "doc_ids": item["doc_ids"],
                "parent_ids": item["parent_ids"],
            },
            "metadata": {
                "schema_version": item["schema_version"],
                "doc_id": item["doc_id"],
                "doc_name": item["doc_name"],
                "section_path": item["section_path"],
                "content_sha256": item["content_sha256"],
                "parent_id": item["parent_id"],
                "difficulty": item["difficulty"],
                "generator_model": item["generator_model"],
                "source": item["source"],
            },
        }
    ]


def test_sync_seed_check_mode_writes_nothing():
    seed = _seed([_item(_parent())])
    mod.sync_seed(
        None,
        seed,
        check=True,
        live_fingerprint="fp",
        allow_kb_changed=False,
    )


def test_sync_seed_rejects_changed_knowledge_base():
    seed = _seed([_item(_parent())])
    with pytest.raises(ValueError, match="知识库已变化"):
        mod.sync_seed(
            FakeLangfuse(),
            seed,
            check=False,
            live_fingerprint="other",
            allow_kb_changed=False,
        )


def test_ensure_dataset_creates_when_missing():
    client = FakeLangfuse(exists=False)
    mod.ensure_dataset(client, "wattsentry-retrieval-v1", {"k": "v"})
    assert client.created_datasets == [
        {
            "name": "wattsentry-retrieval-v1",
            "description": "WattSentry 检索评测集（由知识库父块扩充生成）",
            "metadata": {"k": "v"},
        }
    ]


class FakeRetriever:
    def __init__(self):
        self.calls: list[tuple] = []

    async def retrieve(self, question, k, doc_id, *, fusion):
        self.calls.append((question, k, doc_id, fusion))
        return [
            SimpleNamespace(id=uuid.uuid4(), doc_id=101, content="a"),
            SimpleNamespace(id=uuid.uuid4(), doc_id=102, content="bb"),
        ]


class FakeMilvusClient:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


class FakeVectorStore:
    def __init__(self):
        self.client = FakeMilvusClient()


def test_build_task_returns_ranked_parents_and_closes_store():
    retriever = FakeRetriever()
    vector_store = FakeVectorStore()
    task = mod.build_task(retriever_factory=lambda: (retriever, vector_store))

    output = asyncio.run(task(item=SimpleNamespace(input={"question": "怎么处理？"})))
    task.close()

    assert len(output["parent_ids"]) == 2
    assert output["doc_ids"] == [101, 102]
    assert output["top_k"][1]["chars"] == 2
    assert retriever.calls == [("怎么处理？", 5, 0, "function")]
    assert vector_store.client.closed is True


def test_load_local_questions_keeps_only_answerable(tmp_path):
    path = tmp_path / "questions.json"
    path.write_text(
        json.dumps(
            {
                "questions": [
                    {
                        "id": "q001",
                        "question": "怎么处理？",
                        "type": "answerable",
                        "doc_ids": [101],
                        "gold_parent_ids": ["p1"],
                    },
                    {
                        "id": "q040",
                        "question": "资料不足的问题",
                        "type": "refusal",
                        "doc_ids": [],
                    },
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    data = mod.load_local_questions(path)

    assert len(data) == 1
    assert data[0]["metadata"]["id"] == "q001"
    assert data[0]["expected_output"] == {"doc_ids": [101], "parent_ids": ["p1"]}
