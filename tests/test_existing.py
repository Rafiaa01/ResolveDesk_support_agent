
import pytest

from src.safety.safety_gate import check_safety


@pytest.mark.parametrize(
    "message, expected_category",
    [
        ("There is smoke coming from my kettle", "smoke"),
        ("Mere kettle se dhuan aa raha hai", "smoke"),
        ("My appliance is on fire", "fire"),
        ("Mere kettle mein aag lag gayi", "fire"),
        ("I can see sparks", "sparks"),
        ("Kettle se chingari nikal rahi hai", "sparks"),
        ("I got an electric shock", "electric_shock"),
        ("Mujhe current lag gaya", "electric_shock"),
        ("There is a burning smell", "burning_smell"),
        ("My kettle is overheating", "overheating"),
    ],
)
def test_dangerous_messages(message, expected_category):
    result = check_safety(message)

    assert result.is_dangerous is True
    assert result.category == expected_category
    assert result.matched_keyword is not None


@pytest.mark.parametrize(
    "message",
    [
        "Where is my order?",
        "I want to return my kettle",
        "When will my refund arrive?",
        "My blender is not working",
        "Can you explain the warranty?",
    ],
)
def test_normal_messages(message):
    result = check_safety(message)

    assert result.is_dangerous is False
    assert result.category is None
    assert result.matched_keyword is None


def test_empty_message():
    result = check_safety("")

    assert result.is_dangerous is False


def test_case_insensitive_detection():
    result = check_safety("SMOKE is coming from my kettle")

    assert result.is_dangerous is True
    assert result.category == "smoke"
