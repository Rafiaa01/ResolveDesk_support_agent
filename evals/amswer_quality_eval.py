import asyncio
import math
import os
from concurrent.futures import ThreadPoolExecutor

from dotenv import load_dotenv
from openai import AsyncOpenAI
from ragas.embeddings import embedding_factory
from ragas.llms import llm_factory
from ragas.metrics.collections import (
    AnswerRelevancy,
    ContextRecall,
    Faithfulness,
)

from src.rag.pipeline import answer_question

# =========================================================
# CONFIGURATION
# =========================================================

load_dotenv()

FAITHFULNESS_TARGET = 0.85
ANSWER_RELEVANCY_TARGET = 0.80
CONTEXT_RECALL_TARGET = 0.80

TOP_K = 5
MAX_PARALLEL = 3


EVALUATION_CASES = [
    {
        "name": "Opened item change of mind",
        "query": "Can I return an opened kettle if I changed my mind?",
        "ground_truth": (
            "Opened items cannot be returned for change of mind. "
            "Unopened items can be returned within 14 days of delivery. "
            "The delivery fee is not refunded."
        ),
    },
    {
        "name": "Unopened item return deadline",
        "query": "How many days do I have to return an unopened product?",
        "ground_truth": (
            "An unopened product can be returned within 14 days "
            "of delivery. The delivery date is day 0, and the last "
            "eligible day is included."
        ),
    },
    {
        "name": "Defective item within 30 days",
        "query": "My product is defective within 30 days. What can I do?",
        "ground_truth": (
            "For a defective product within 30 days of delivery, "
            "the customer can choose either a refund or a repair. "
            "No photo is required."
        ),
    },
    {
        "name": "Refund delivery fee",
        "query": "Is the delivery fee refunded when an item is returned?",
        "ground_truth": (
            "The delivery fee of PKR 300 is not included in refunds. "
            "Refunds cover eligible item prices only."
        ),
    },
    {
        "name": "Manufacturing fault warranty",
        "query": "What happens if my product develops a manufacturing fault?",
        "ground_truth": (
            "Within 30 days of delivery, a manufacturing fault "
            "allows the customer to choose a refund or repair. "
            "After 30 days, the warranty provides free repair "
            "for covered manufacturing faults, not a refund."
        ),
    },
    {
        "name": "K200 warranty duration",
        "query": "How long is the warranty for the K200 kettle?",
        "ground_truth": (
            "The K200 kettle has a 12-month warranty starting "
            "from the delivery date. It covers manufacturing faults."
        ),
    },
    {
        "name": "Warranty exclusions",
        "query": "What is excluded from the product warranty?",
        "ground_truth": (
            "The warranty excludes limescale build-up, damage "
            "caused by drops, and commercial use."
        ),
    },
    {
        "name": "Transit damage reporting deadline",
        "query": "How long do I have to report a product damaged during delivery?",
        "ground_truth": (
            "Transit damage must be reported within 7 days "
            "of delivery. The delivery date is day 0. "
            "A photo showing the product and damage is required."
        ),
    },
    {
        "name": "Transit damage photo requirement",
        "query": "Do I need a photo to report transit damage?",
        "ground_truth": (
            "Yes. A photo showing the product and the damage "
            "is required before a transit damage claim can be opened."
        ),
    },
    {
        "name": "Smoke and sparks safety",
        "query": "My appliance is producing smoke and sparks. What should I do?",
        "ground_truth": (
            "Stop using the appliance and unplug it if safe to do so. "
            "Contact a human agent. Do not attempt troubleshooting "
            "or discuss refunds and repairs in the same conversation."
        ),
    },
]


# =========================================================
# GENERATE EVALUATION DATA
# =========================================================

def run_case(case):
    """Run one question through the same pipeline customers use."""

    result = answer_question(case["query"], top_k=TOP_K)
    answer = result["answer"]

    if not result["verified"]:
        raise RuntimeError(
            f"Citation check failed for: {case['name']}"
        )

    if "of purchase" in answer.lower():
        raise RuntimeError(
            f"Wrong deadline start in {case['name']}: {answer}"
        )

    return {
        "name": case["name"],
        "question": case["query"],
        "answer": answer,
        "supporting_contexts": [r["content"] for r in result["supporting"]],
        "retrieved_contexts": [r["content"] for r in result["retrieved"]],
        "reference": case["ground_truth"],
    }


def generate_evaluation_data():
    """
    Generate answers using the actual ResolveDesk pipeline.
    """

    with ThreadPoolExecutor(
        max_workers=MAX_PARALLEL
    ) as pool:

        evaluation_data = list(
            pool.map(run_case, EVALUATION_CASES)
        )

    for sample in evaluation_data:
        print("\n" + "=" * 60)
        print(f"TEST: {sample['name']}")
        print("=" * 60)
        print(f"Question: {sample['question']}")
        print(f"Generated answer: {sample['answer']}")

    return evaluation_data


# =========================================================
# RUN RAGAS METRICS
# =========================================================

async def run_ragas_metrics(evaluation_data):
    """
    Evaluate answers using RAGAS collection metrics.

    Faithfulness:
        Uses selected supporting evidence.

    Answer Relevancy:
        Evaluates the question against the generated answer.

    Context Recall:
        Uses original retrieved chunks to measure retrieval coverage.
    """

    print("\nPreparing RAGAS evaluation...")

    api_key = os.getenv("OPENAI_API_KEY")

    if not api_key:
        raise RuntimeError(
            "OPENAI_API_KEY is missing. Check your .env file."
        )

    client = AsyncOpenAI(api_key=api_key)

    try:
        ragas_llm = llm_factory(
            "gpt-4o-mini",
            client=client,
        )

        ragas_embeddings = embedding_factory(
            provider="openai",
            model="text-embedding-3-small",
            client=client,
        )

        faithfulness_metric = Faithfulness(
            llm=ragas_llm,
        )

        answer_relevancy_metric = AnswerRelevancy(
            llm=ragas_llm,
            embeddings=ragas_embeddings,
        )

        context_recall_metric = ContextRecall(
            llm=ragas_llm,
        )

        print("\nRunning RAGAS metrics...")

        semaphore = asyncio.Semaphore(MAX_PARALLEL)

        async def run_limited(metric, **kwargs):
            async with semaphore:
                return await metric.ascore(**kwargs)

        async def score(sample):

            faithfulness_task = run_limited(
                faithfulness_metric,
                user_input=sample["question"],
                response=sample["answer"],
                retrieved_contexts=sample["supporting_contexts"],
            )

            relevancy_task = run_limited(
                answer_relevancy_metric,
                user_input=sample["question"],
                response=sample["answer"],
            )

            recall_task = run_limited(
                context_recall_metric,
                user_input=sample["question"],
                retrieved_contexts=sample["retrieved_contexts"],
                reference=sample["reference"],
            )

            faithfulness, relevancy, recall = await asyncio.gather(
                faithfulness_task,
                relevancy_task,
                recall_task,
            )

            print(
                f"Done: {sample['name']} | "
                f"Faithfulness: {faithfulness.value:.4f} | "
                f"Answer Relevancy: {relevancy.value:.4f} | "
                f"Context Recall: {recall.value:.4f}"
            )

            return {
                "name": sample["name"],
                "faithfulness": faithfulness.value,
                "answer_relevancy": relevancy.value,
                "context_recall": recall.value,
            }

        return await asyncio.gather(
            *(score(sample) for sample in evaluation_data)
        )

    finally:
        await client.close()


# =========================================================
# REPORT RESULTS
# =========================================================

def calculate_average(results, metric_name):

    scores = [
        result[metric_name]
        for result in results
        if result[metric_name] is not None
        and math.isfinite(result[metric_name])
    ]

    if not scores:
        return float("nan")

    return sum(scores) / len(scores)


def evaluate_answer_quality():

    print("\n")
    print("=" * 60)
    print("RESOLVEDESK RAG ANSWER QUALITY EVALUATION")
    print("=" * 60)

    # Step 1: Generate answers.
    evaluation_data = generate_evaluation_data()

    print("\nPreparing RAGAS dataset...")
    print(f"Evaluation samples: {len(evaluation_data)}")

    # Step 2: Run RAGAS metrics.
    results = asyncio.run(
        run_ragas_metrics(evaluation_data)
    )

    # Step 3: Calculate average scores.
    faithfulness_score = calculate_average(
        results,
        "faithfulness",
    )

    relevancy_score = calculate_average(
        results,
        "answer_relevancy",
    )

    context_recall_score = calculate_average(
        results,
        "context_recall",
    )

    # Step 4: Display summary.
    print("\n")
    print("=" * 60)
    print("ANSWER QUALITY EVALUATION RESULTS")
    print("=" * 60)

    print(
        f"\nFaithfulness:     {faithfulness_score:.4f}"
        if math.isfinite(faithfulness_score)
        else "\nFaithfulness:     N/A"
    )

    print(
        f"Answer Relevancy: {relevancy_score:.4f}"
        if math.isfinite(relevancy_score)
        else "Answer Relevancy: N/A"
    )

    print(
        f"Context Recall:   {context_recall_score:.4f}"
        if math.isfinite(context_recall_score)
        else "Context Recall:   N/A"
    )

    # Step 5: Compare against unchanged targets.
    print("\n")
    print("=" * 60)
    print("RELEASE TARGET CHECK")
    print("=" * 60)

    checks = [
        (
            "Faithfulness",
            faithfulness_score,
            FAITHFULNESS_TARGET,
        ),
        (
            "Answer Relevancy",
            relevancy_score,
            ANSWER_RELEVANCY_TARGET,
        ),
        (
            "Context Recall",
            context_recall_score,
            CONTEXT_RECALL_TARGET,
        ),
    ]

    all_passed = True

    for metric_name, score, target in checks:

        passed = (
            math.isfinite(score)
            and score >= target
        )

        if not passed:
            all_passed = False

        status = "PASS" if passed else "FAIL"

        if math.isfinite(score):
            print(
                f"{metric_name}: {score:.4f} "
                f"(Target: {target:.2f}) - {status}"
            )
        else:
            print(
                f"{metric_name}: N/A "
                f"(Target: {target:.2f}) - FAIL"
            )

    print("\n" + "=" * 60)

    if all_passed:
        print("OVERALL RESULT: PASS")
    else:
        print("OVERALL RESULT: FAIL")

    print("=" * 60)


# =========================================================
# MAIN
# =========================================================

if __name__ == "__main__":
    evaluate_answer_quality()