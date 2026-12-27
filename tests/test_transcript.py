from tracker.models import Role
from tracker.transcript import read_turns, same_person

LONG = (
    "Ladies and gentlemen, good day and welcome to the Acme earnings conference call. "
    * 2
)
COVER = """Acme Limited
Regd. Office: 12 Some Road
MANAGEMENT: MR. RAVI SHAH - CHIEF FINANCIAL OFFICER
MODERATOR: MS. NEHA ROY - BIG BROKING"""
CALL = f"""Moderator: {LONG} I hand over to Neha Roy from Big Broking.
Neha Roy: Good evening. We have with us the management team of Acme.
Ravi Shah: Thank you. Our priorities are clear:
we expect revenue to grow by 20% this year.
Moderator: The first question is from the line of Asha Mehta from Alpha Capital.
Asha Mehta: So is your guidance 25%?
Ravi Shah: No, it is 20%."""


def turns():
    return read_turns([COVER, CALL])


def test_the_call_starts_at_the_operator():
    assert turns()[0].role is Role.MODERATOR
    assert turns()[0].n == 1
    assert not any("Office" in t.speaker for t in turns())


def test_analysts_and_the_brokers_host_are_not_management():
    roles = {t.speaker: t.role for t in turns()}
    assert roles["Ravi Shah"] is Role.MANAGEMENT
    assert roles["Asha Mehta"] is Role.ANALYST
    assert roles["Neha Roy"] is Role.ANALYST


def test_a_sentence_ending_in_a_colon_is_not_a_speaker():
    speech = next(t for t in turns() if t.speaker == "Ravi Shah")
    assert "priorities are clear: we expect revenue to grow by 20%" in speech.text


def test_turns_keep_the_page_they_start_on():
    assert {t.page for t in turns()} == {2}


def test_a_company_host_is_management():
    call = CALL.replace("We have with us the management team of Acme.", "I am the CFO.")
    call = call.replace("Neha Roy from Big Broking", "Neha Roy, CFO")
    roles = {t.speaker: t.role for t in read_turns(["Acme", call])}
    assert roles["Neha Roy"] is Role.MANAGEMENT


def test_one_person_spelled_two_ways():
    assert same_person("S. Krishnamurthy", "Subramanian Krishnamurthy")
    assert same_person("Nattasha Jain", "Natasha Jain")
    assert not same_person("Ashish Jain", "Natasha Jain")


def test_without_an_operator_nobody_gets_a_role():
    found = read_turns(["Ravi Shah: We grew.\nAsha Mehta: Well done."])
    assert {t.role for t in found} == {Role.UNKNOWN}
