import pytest

from app.scam_check import find_scam_signs

RISKY = [
    "Pay a registration fee of Rs. 500 to confirm your seat.",
    "A refundable security deposit of ₹2000 is needed for the laptop.",
    "Please share your bank details and Aadhaar on WhatsApp.",
    "Send the OTP to our HR team to finish joining.",
    "Get your offer letter today without any interview!",
    "There is no registration fee, but you must pay ₹999 for training.",
    "You cannot join without paying the training fee.",
    "No interview, direct joining.",
]

NORMAL = [
    "We never charge a fee",
    "We do not ask for any registration fee or security deposit.",
    "You will build an OTP login service for our bank customers.",
    "Training is provided and we pay a monthly stipend.",
    "Nobody is hired here; you will not get an offer without an interview.",
    "A registration fee is not required.",
    "Experience with payment security and bank account APIs is a plus.",
    "The process is one coding test and two interviews.",
    "Never share your OTP or bank details with anyone.",
    "You will send OTP messages through our API.",
]


@pytest.mark.parametrize("sentence", RISKY)
def test_risky_sentence_is_returned_exactly(sentence):
    assert find_scam_signs(sentence) == [sentence]


@pytest.mark.parametrize("sentence", NORMAL)
def test_normal_sentence_is_not_flagged(sentence):
    assert find_scam_signs(sentence) == []


def test_only_the_risky_sentence_is_returned():
    text = "We need a Python intern.\nPay a registration\nfee of 500. Apply soon."
    assert find_scam_signs(text) == ["Pay a registration fee of 500."]
