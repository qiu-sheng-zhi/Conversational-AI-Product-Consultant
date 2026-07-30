import argparse
import asyncio
import json
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from app.core.config import Settings, get_settings
from app.rag.embeddings import EmbeddingService
from app.rag.loaders import load_directory
from app.rag.retriever import HybridRetriever
from app.rag.vector_store import MemoryVectorStore
from app.services.llm import LLMService


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate intent classification and retrieval")
    parser.add_argument("--online", action="store_true", help="Use configured DashScope models")
    parser.add_argument("--category", help="Only evaluate one category")
    parser.add_argument("--limit", type=int, help="Only evaluate the first N selected cases")
    parser.add_argument("--quiet", action="store_true", help="Hide per-case output")
    return parser.parse_args()


def merge_profile(existing: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    merged = dict(existing)
    for key, value in current.items():
        if value in (None, "", [], {}):
            continue
        if isinstance(value, list):
            previous = merged.get(key, [])
            previous = previous if isinstance(previous, list) else []
            merged[key] = [*previous, *[item for item in value if item not in previous]]
        elif isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = {**merged[key], **value}
        else:
            merged[key] = value
    return merged


def normalize(value: Any) -> Any:
    if isinstance(value, str):
        return value.strip().casefold()
    if isinstance(value, (int, float)):
        return float(value)
    return value


def slot_matches(actual: Any, expected: Any) -> bool:
    if isinstance(expected, list):
        actual_items = actual if isinstance(actual, list) else []
        normalized_actual = [normalize(item) for item in actual_items]
        return all(normalize(item) in normalized_actual for item in expected)
    return normalize(actual) == normalize(expected)


def new_stats() -> dict[str, float]:
    return defaultdict(float)


def percentage(numerator: float, denominator: float) -> str:
    return f"{numerator / denominator:.2%}" if denominator else "n/a"


def print_breakdown(title: str, groups: dict[str, dict[str, float]]) -> None:
    print(f"\n{title}")
    for name in sorted(groups):
        stats = groups[name]
        print(
            f"  {name:<16} n={int(stats['cases']):>2} "
            f"intent={percentage(stats['intent_hits'], stats['cases'])} "
            f"slots={percentage(stats['slot_hits'], stats['slot_total'])} "
            f"primary_top1={percentage(stats['primary_top1_hits'], stats['primary_total'])} "
            f"source_recall@5={percentage(stats['source_hits'], stats['source_total'])}"
        )


async def main(args: argparse.Namespace) -> None:
    configured = get_settings()
    if args.online and not configured.dashscope_api_key:
        raise RuntimeError("--online requires DASHSCOPE_API_KEY")
    settings = Settings(
        llm_provider="dashscope" if args.online else "local",
        dashscope_api_key=configured.dashscope_api_key if args.online else "",
        vector_backend="memory",
        rerank_top_n=5,
    )
    llm = LLMService(settings)
    retriever = HybridRetriever(settings, EmbeddingService(settings), MemoryVectorStore())
    indexed = await retriever.index(load_directory(Path("data/knowledge")))

    cases = json.loads(Path("data/eval_queries.json").read_text(encoding="utf-8"))
    if args.category:
        cases = [case for case in cases if case["category"] == args.category]
    if args.limit is not None:
        cases = cases[: args.limit]
    if not cases:
        raise RuntimeError("No evaluation cases selected")

    totals = new_stats()
    category_stats: dict[str, dict[str, float]] = defaultdict(new_stats)
    difficulty_stats: dict[str, dict[str, float]] = defaultdict(new_stats)
    failures: list[str] = []
    latencies: list[float] = []

    print(
        f"mode={'online' if args.online else 'local'} cases={len(cases)} indexed_chunks={indexed}"
    )
    for case in cases:
        started = time.perf_counter()
        history = case.get("history", [])
        summary = case.get("summary", "")
        profile = case.get("profile", {})
        rewritten = await llm.rewrite_query(case["query"], history, summary, profile)
        intent = await llm.classify_intent(rewritten)
        actual_slots = merge_profile(profile, intent.slots)
        documents = await retriever.retrieve(rewritten)
        latencies.append((time.perf_counter() - started) * 1000)

        groups = [
            totals,
            category_stats[case["category"]],
            difficulty_stats[case["difficulty"]],
        ]
        for stats in groups:
            stats["cases"] += 1

        expected_intent = case["expected_intent"]
        intent_ok = intent.intent == expected_intent
        for stats in groups:
            stats["intent_hits"] += int(intent_ok)
        if not intent_ok:
            failures.append(
                f"{case['id']} intent expected={expected_intent} actual={intent.intent}"
            )

        slot_errors = []
        for key, expected_value in case.get("expected_slots", {}).items():
            matched = slot_matches(actual_slots.get(key), expected_value)
            for stats in groups:
                stats["slot_total"] += 1
                stats["slot_hits"] += int(matched)
            if not matched:
                slot_errors.append(
                    f"{key}: expected={expected_value!r} actual={actual_slots.get(key)!r}"
                )
        if slot_errors:
            failures.append(f"{case['id']} slots " + "; ".join(slot_errors))

        rewrite_terms = case.get("expected_rewrite_terms", [])
        if rewrite_terms:
            rewrite_ok = all(term.casefold() in rewritten.casefold() for term in rewrite_terms)
            for stats in groups:
                stats["rewrite_total"] += 1
                stats["rewrite_hits"] += int(rewrite_ok)
            if not rewrite_ok:
                failures.append(
                    f"{case['id']} rewrite missing={rewrite_terms!r} actual={rewritten!r}"
                )

        top_documents = documents[:5]
        retrieved_sources = [document.metadata.get("source") for document in top_documents]
        expected_sources = case.get("expected_sources", [])
        missing_sources = []
        if expected_sources:
            primary_rank = next(
                (
                    index
                    for index, actual in enumerate(retrieved_sources, 1)
                    if actual == expected_sources[0]
                ),
                None,
            )
            for stats in groups:
                stats["primary_total"] += 1
                stats["primary_top1_hits"] += int(primary_rank == 1)
        for source in expected_sources:
            rank = next(
                (index for index, actual in enumerate(retrieved_sources, 1) if actual == source),
                None,
            )
            for stats in groups:
                stats["source_total"] += 1
                stats["source_hits"] += int(rank is not None)
                stats["reciprocal_rank"] += 1 / rank if rank else 0
            if rank is None:
                missing_sources.append(source)
        if expected_sources:
            all_sources_ok = not missing_sources
            for stats in groups:
                stats["source_cases"] += 1
                stats["all_source_hits"] += int(all_sources_ok)
            if missing_sources:
                failures.append(
                    f"{case['id']} sources missing={missing_sources!r} actual={retrieved_sources!r}"
                )

        status = (
            "PASS" if not any(item.startswith(case["id"] + " ") for item in failures) else "FAIL"
        )
        if not args.quiet:
            print(
                f"{case['id']} {status} intent={intent.intent:<18} "
                f"rewrite={rewritten!r} sources={retrieved_sources}"
            )

    total = totals["cases"]
    print("\nEvaluation summary")
    print(f"cases={int(total)}")
    print(f"intent_accuracy={percentage(totals['intent_hits'], total)}")
    print(f"slot_field_accuracy={percentage(totals['slot_hits'], totals['slot_total'])}")
    print(f"rewrite_term_accuracy={percentage(totals['rewrite_hits'], totals['rewrite_total'])}")
    print(
        "primary_source_top1_accuracy="
        f"{percentage(totals['primary_top1_hits'], totals['primary_total'])}"
    )
    print(f"top5_source_recall={percentage(totals['source_hits'], totals['source_total'])}")
    print(
        "top5_all_sources_case_rate="
        f"{percentage(totals['all_source_hits'], totals['source_cases'])}"
    )
    print(f"source_mrr={totals['reciprocal_rank'] / totals['source_total']:.3f}")
    print(f"average_latency_ms={sum(latencies) / len(latencies):.1f}")
    print(f"unanswerable_cases={sum(not case['answerable'] for case in cases)}")

    print_breakdown("By category", category_stats)
    print_breakdown("By difficulty", difficulty_stats)

    print(f"\nFailures ({len(failures)})")
    for failure in failures:
        print(f"  - {failure}")
    print(
        "\nNote: answerable and expected_facts are Gold labels for a future answer-level "
        "evaluation; this script currently scores intent, slots, rewrite, and retrieval."
    )


if __name__ == "__main__":
    asyncio.run(main(parse_args()))
