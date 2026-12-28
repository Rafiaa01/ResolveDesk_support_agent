from unittest.mock import patch

from src.rag.pipeline import answer_question


def test_dangerous_message_creates_escalation():
    with patch("src.rag.pipeline.create_escalation") as mock_escalation:
        mock_escalation.return_value = {"escalation_id": "ESC-TEST-001"}

        result = answer_question(
            "Mujhe current lag gaya",
            customer_id="C-101",
        )

    assert result["safety_escalation"] is True
    assert result["safety_category"] == "electric_shock"
    assert result["escalation_id"] == "ESC-TEST-001"

    mock_escalation.assert_called_once()


def test_dangerous_message_skips_rag():
    with (
        patch(
            "src.rag.pipeline.create_escalation",
            return_value={"escalation_id": "ESC-TEST-002"},
        ),
        patch("src.rag.pipeline.search_chunks") as mock_search,
        patch("src.rag.pipeline.generate_answer") as mock_generate,
    ):
        answer_question(
            "There is smoke coming from my kettle",
            customer_id="C-101",
        )

    mock_search.assert_not_called()
    mock_generate.assert_not_called()


def test_safe_message_uses_rag():
    fake_results = [
        {
            "source": "warranty_policy.md",
            "heading": "Document information",
            "content": "K200 warranty is 12 months.",
        }
    ]

    fake_citations = [{"citation": "[warranty_policy.md — Document information]"}]

    with (
        patch(
            "src.rag.pipeline.understand_message",
            return_value={
                "intent": "policy_question",
                "order_id": None,
                "english_query": "Does the K200 kettle have a warranty?",
            },
        ),
        patch("src.rag.pipeline.list_orders", return_value=[]),
        patch(
            "src.rag.pipeline.search_chunks",
            return_value=fake_results,
        ) as mock_search,
        patch(
            "src.rag.pipeline.format_citations",
            return_value=fake_citations,
        ),
        patch(
            "src.rag.pipeline.generate_answer",
            return_value=(
                "K200 has a 12-month warranty. "
                "[warranty_policy.md — Document information]"
            ),
        ) as mock_generate,
        patch(
            "src.rag.pipeline.validate_answer_citations",
            return_value=True,
        ),
    ):
        result = answer_question(
            "Does the K200 kettle have a warranty?",
            customer_id="C-101",
        )

    assert result["safety_escalation"] is False
    assert result["verified"] is True
    assert len(result["supporting"]) == 1

    mock_search.assert_called_once()
    mock_generate.assert_called_once()