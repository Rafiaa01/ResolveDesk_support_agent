import json
import re
from functools import lru_cache

from src.auth.openai_client import get_openai_client
from src.core.log_config import get_logger
from src.prompts.rag_sys_prompt import ANSWER_GENERATION_SYSTEM_PROMPT

logger = get_logger("rag.answer_generation")

SAFETY_TERMS = re.compile(r"smok|spark|burn|shock", re.IGNORECASE)


@lru_cache(maxsize=1)
def get_client():
    """Create the OpenAI client once and reuse its connection."""

    return get_openai_client()


def generate_answer(
    query: str,
    supporting_results: list[dict],
    citations: list[dict],
) -> str:
    """
    Generate a concise customer-facing answer using the supplied evidence only.
    """

    if not query.strip():
        raise ValueError("Query cannot be empty.")

    if not supporting_results:
        return (
            "I couldn't find enough information in our knowledge base "
            "to answer your question confidently. "
            "I'll need to refer this to our support team."
        )

    if not citations:
        raise ValueError("Cannot generate an answer without citations.")

    evidence = [
        {
            "source": result["source"],
            "section": result["heading"],
            "content": result["content"],
        }
        for result in supporting_results
    ]

    available_citations = [citation["citation"] for citation in citations]

    response = get_client().chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {
                "role": "system",
                "content": ANSWER_GENERATION_SYSTEM_PROMPT,
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "question": query,
                        "supporting_evidence": evidence,
                        "available_citations": available_citations,
                    },
                    ensure_ascii=False,
                ),
            },
        ],
        temperature=0,
    )

    answer = response.choices[0].message.content

    if not answer or not answer.strip():
        raise ValueError("Answer generation returned an empty response.")

    answer = answer.strip()

    # Safety replies must carry their citation, even if the model leaves it out.
    safety_citation = next(
        (
            c["citation"]
            for c in citations
            if c["source"] == "safety_policy.md"
        ),
        None,
    )

    if safety_citation and "[" not in answer and SAFETY_TERMS.search(query):
        answer = f"{answer} {safety_citation}"

    logger.info(
        "Answer generation completed | Evidence chunks: %s",
        len(supporting_results),
    )

    return answer