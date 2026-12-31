import json
import re

from agents import Agent

from src.core.log_config import get_logger
from src.prompts.rag_sys_prompt import ANSWER_GENERATION_SYSTEM_PROMPT
from src.rag.llm import run_agent

logger = get_logger("rag.answer_generation")

SAFETY_TERMS = re.compile(r"smok|spark|burn|shock", re.IGNORECASE)


CITATION_RULE = """

Citation rule, in every language including Roman Urdu:
- End your answer with the citation of the evidence you used.
- Copy it character for character from available_citations, including the square brackets.
- Never translate, shorten or invent a citation.
- An answer without a citation is rejected.
"""

compose_agent = Agent(
    name="Compose",
    instructions=ANSWER_GENERATION_SYSTEM_PROMPT + CITATION_RULE,
)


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

    answer = run_agent(
        compose_agent,
        json.dumps(
            {
                "question": query,
                "supporting_evidence": evidence,
                "available_citations": available_citations,
            },
            ensure_ascii=False,
        ),
    )

    # Safety replies must carry their citation, even if the model leaves it out.
    safety_citation = next(
        (c["citation"] for c in citations if c["source"] == "safety_policy.md"),
        None,
    )

    if safety_citation and safety_citation not in answer and SAFETY_TERMS.search(query):
        answer = f"{answer} {safety_citation}"

    logger.info(
        "Answer generation completed | Evidence chunks: %s",
        len(supporting_results),
    )

    return answer
