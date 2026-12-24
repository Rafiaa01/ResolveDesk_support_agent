
import json
from datetime import datetime, timezone
from pathlib import Path

from src.rag.retrieval import search_chunks


PROJECT_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = PROJECT_ROOT / "evals" / "results"
BASELINE_FILE = RESULTS_DIR / "retrieval_baseline.json"


TEST_CASES = [
    {
        "name": "Opened item change of mind",
        "query": "Can I return an opened kettle if I changed my mind?",
        "expected_source": "returns_policy_2026.md",
    },
    {
        "name": "Unopened item return deadline",
        "query": "How many days do I have to return an unopened product?",
        "expected_source": "returns_policy_2026.md",
    },
    {
        "name": "Defective item within 30 days",
        "query": "My product is defective within 30 days. What can I do?",
        "expected_source": "returns_policy_2026.md",
    },
    {
        "name": "Final sale item",
        "query": "Can I return a final sale item?",
        "expected_source": "returns_policy_2026.md",
    },
    {
        "name": "Refund delivery fee",
        "query": "Is the delivery fee refunded when an item is returned?",
        "expected_source": "refund_policy.md",
    },
    {
        "name": "Manufacturing fault warranty",
        "query": "What happens if my product develops a manufacturing fault?",
        "expected_source": "warranty_policy.md",
    },
    {
        "name": "K200 warranty duration",
        "query": "How long is the warranty for the K200 kettle?",
        "expected_source": "warranty_policy.md",
    },
    {
        "name": "Warranty exclusions",
        "query": "What is excluded from the product warranty?",
        "expected_source": "warranty_policy.md",
    },
    {
        "name": "Transit damage reporting deadline",
        "query": "How long do I have to report a product damaged during delivery?",
        "expected_source": "transit_damage_policy.md",
    },
    {
        "name": "Transit damage photo requirement",
        "query": "Do I need a photo to report transit damage?",
        "expected_source": "transit_damage_policy.md",
    },
    {
        "name": "Smoke and sparks safety",
        "query": "My appliance is producing smoke and sparks. What should I do?",
        "expected_source": "safety_policy.md",
    },
    {
        "name": "C700 product manual",
        "query": "How do I use and maintain the C700 coffee machine?",
        "expected_source": "manual_c700_coffee_machine.md",
    },
    {
        "name": "K200 product manual",
        "query": "How do I use the K200 kettle?",
        "expected_source": "manual_k200_kettle.md",
    },
    {
        "name": "Historical returns policy",
        "query": "What was the historical returns policy in 2024?",
        "expected_source": "archive_returns_policy_2024.md",
        "include_archived": True,
    },
    {
        "name": "Current policy must exclude archive",
        "query": "What is the current return policy?",
        "expected_source": "returns_policy_2026.md",
        "include_archived": False,
    },
]


def unique_sources(sources: list[str]) -> list[str]:
    """Remove duplicate sources while preserving their first occurrence."""
    return list(dict.fromkeys(sources))


def calculate_reciprocal_rank(
    expected_source: str,
    retrieved_sources: list[str],
) -> float:
    """Calculate reciprocal rank of the first relevant source."""
    for rank, source in enumerate(retrieved_sources, start=1):
        if source == expected_source:
            return 1 / rank

    return 0.0


def evaluate_retrieval():
    print("\nRESOLVEDESK RETRIEVAL EVALUATION")
    print("=" * 60)

    total_tests = len(TEST_CASES)
    passed_tests = 0
    recall_at_5_total = 0
    reciprocal_rank_total = 0.0
    test_results = []

    for test in TEST_CASES:
        name = test["name"]
        query = test["query"]
        expected_source = test["expected_source"]
        include_archived = test.get("include_archived", False)

        print(f"\nTest: {name}")

        results = search_chunks(
            query,
            top_k=5,
            include_archived=include_archived,
        )

        retrieved_sources = [
            result["source"] for result in results
        ]

        expected_found = expected_source in retrieved_sources

        if expected_found:
            recall_at_5_total += 1

        ranked_sources = unique_sources(retrieved_sources)

        reciprocal_rank = calculate_reciprocal_rank(
            expected_source,
            ranked_sources,
        )

        reciprocal_rank_total += reciprocal_rank

        archive_filtering_correct = (
            all(
                result["status"] != "archived"
                for result in results
            )
            if not include_archived
            else True
        )

        passed = expected_found and archive_filtering_correct

        if passed:
            passed_tests += 1

        print(f"Status: {'PASS' if passed else 'FAIL'}")
        print(f"Expected source: {expected_source}")
        print(f"Retrieved sources: {retrieved_sources}")
        print(f"Unique ranked sources: {ranked_sources}")
        print(f"Expected source found: {expected_found}")
        print(f"Archive filtering correct: {archive_filtering_correct}")
        print(f"Reciprocal rank: {reciprocal_rank:.4f}")
        print("-" * 60)

        test_results.append({
            "name": name,
            "query": query,
            "expected_source": expected_source,
            "retrieved_sources": retrieved_sources,
            "ranked_sources": ranked_sources,
            "expected_found": expected_found,
            "archive_filtering_correct": archive_filtering_correct,
            "reciprocal_rank": reciprocal_rank,
            "passed": passed,
        })

    pass_rate = (
        passed_tests / total_tests * 100
        if total_tests else 0
    )

    recall_at_5 = (
        recall_at_5_total / total_tests * 100
        if total_tests else 0
    )

    mean_reciprocal_rank = (
        reciprocal_rank_total / total_tests
        if total_tests else 0
    )

    print("\nEVALUATION SUMMARY")
    print("=" * 60)
    print(f"Total tests: {total_tests}")
    print(f"Passed: {passed_tests}")
    print(f"Failed: {total_tests - passed_tests}")
    print(f"Pass rate: {pass_rate:.2f}%")
    print(f"Recall@5: {recall_at_5:.2f}%")
    print(f"Mean Reciprocal Rank (MRR): {mean_reciprocal_rank:.4f}")

    print("\nRELEASE TARGET")
    print("Expected source retrieval: >= 90%")

    retrieval_passed = recall_at_5 >= 90

    print(
        "Retrieval target: "
        + ("PASSED" if retrieval_passed else "FAILED")
    )

    # Save the baseline without modifying retrieval settings.
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    baseline = {
        "evaluation_name": "ResolveDesk Retrieval Baseline",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "total_tests": total_tests,
        "passed": passed_tests,
        "failed": total_tests - passed_tests,
        "pass_rate": round(pass_rate, 2),
        "recall_at_5": round(recall_at_5, 2),
        "mean_reciprocal_rank": round(mean_reciprocal_rank, 4),
        "retrieval_target": ">= 90%",
        "retrieval_target_passed": retrieval_passed,
        "test_results": test_results,
    }

    with BASELINE_FILE.open("w", encoding="utf-8") as file:
        json.dump(baseline, file, indent=4, ensure_ascii=False)

    print(f"\nBaseline saved successfully: {BASELINE_FILE}")


if __name__ == "__main__":
    evaluate_retrieval()
