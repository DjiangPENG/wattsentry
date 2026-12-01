"""比较检索评测结果：只比较可答题的 hit@k，不修改任何基线文件。"""

import argparse
import json
import sys
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
DEFAULT_BASELINE = EVAL_DIR / "baseline.json"
DEFAULT_CURRENT = EVAL_DIR / "last_run.json"

EXPECTED_TOTAL = 40
EXPECTED_ANSWERABLE = 32


def load_results(path: Path) -> tuple[dict, list[dict]]:
    if not path.exists():
        raise SystemExit(f"找不到评测结果：{path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    results = data.get("results")
    if not isinstance(results, list):
        raise SystemExit(f"评测结果缺少 results 列表：{path}")
    return data, results


def answerable_hits(results: list[dict]) -> dict[str, bool]:
    return {
        item["id"]: bool(item.get("hit"))
        for item in results
        if item.get("type") == "answerable"
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE)
    parser.add_argument("--current", type=Path, default=DEFAULT_CURRENT)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    baseline_data, baseline_results = load_results(args.baseline)
    current_data, current_results = load_results(args.current)

    if len(current_results) < EXPECTED_TOTAL:
        print(
            f"评测门禁失败：结果条数不足 {EXPECTED_TOTAL}"
            f"（本次 {len(current_results)} 条）"
        )
        return 1

    baseline_hits = answerable_hits(baseline_results)
    current_hits = answerable_hits(current_results)

    if len(baseline_hits) != EXPECTED_ANSWERABLE:
        print(
            f"评测门禁失败：基线可答题应为 {EXPECTED_ANSWERABLE} 道，"
            f"实际 {len(baseline_hits)} 道"
        )
        return 1
    if len(current_hits) != EXPECTED_ANSWERABLE:
        print(
            f"评测门禁失败：可答题应为 {EXPECTED_ANSWERABLE} 道，"
            f"本次 {len(current_hits)} 道"
        )
        return 1
    if set(baseline_hits) != set(current_hits):
        print("评测门禁失败：基线与本次的题号集合不一致")
        return 1

    baseline_count = sum(baseline_hits.values())
    current_count = sum(current_hits.values())
    dropped = [
        question_id
        for question_id, hit in baseline_hits.items()
        if hit and not current_hits.get(question_id, False)
    ]
    metric = (
        baseline_data.get("summary", {}).get("metric")
        or current_data.get("summary", {}).get("metric")
        or "hit@5"
    )

    print(f"评测门禁：{metric}")
    print(f"基线命中：{baseline_count}/{EXPECTED_ANSWERABLE}")
    print(f"本次命中：{current_count}/{EXPECTED_ANSWERABLE}")
    if dropped:
        print(f"掉下来的题（{len(dropped)}）：{', '.join(dropped)}")

    if current_count < baseline_count:
        print("结果：低于基线，拒绝提交。")
        return 1

    print("结果：通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
