import pytest
from app.services.customer_pilot_turns import payment_acceptance, closing_ack, offer_response_acceptance

@pytest.mark.parametrize('text', ['Bhej dijiye main baad main karta huu', 'haan bhej dijiye',
    'Yes please send the payment request', 'Ok send me the payment interface', 'Could you please send me the WhatsApp payment link?', "Send it, I'll pay later", 'Link bhej do', 'yes', 'send link'])
def test_natural_request_accepts_current_offer(text):
    assert payment_acceptance(text)

@pytest.mark.parametrize('text', ['Do not send link', 'yes but change to full service', 'send link for 2000',
    'bhej dijiye lekin discount badhao', 'Can you send it?', 'payment done', 'no', 'send it to another number',
    'yes?', 'kal bhej do', 'send link later', 'Bhej dijiye main baad main karta huu but change amount'])
def test_changed_terms_questions_and_deferrals_not_authorized(text):
    assert not payment_acceptance(text)

@pytest.mark.parametrize('text', ['Okay', 'Oky thank you so much', 'Ji shukriya 🙏', 'Thanks sir', 'Ha'])
def test_closing_ack_candidate(text):
    assert closing_ack(text)

@pytest.mark.parametrize('text', ['Okay but what is the price?', 'Hi', 'Yes change it', 'Where is it?', ''])
def test_substantive_message_is_not_closing_ack(text):
    assert not closing_ack(text)

@pytest.mark.parametrize('text', ['Do not switch to full service', "I don't want full service", 'Never switch to full service', "I don't want self transfer, cancel my order", 'Can you switch to full service?', 'I want full service if it is free'])
def test_service_change_negatives_are_not_commands(text):
    from app.services.customer_pilot_order_changes import explicit_full_service_request
    assert not explicit_full_service_request(text)


# Replies customers actually sent to our own "Shall I send the payment QR?"
# offer and which earned no QR, because the vocabulary was link-shaped and
# English-only. Each one is an answer to a question we asked.
@pytest.mark.parametrize('text', ['Confirm order', 'Confirm payment', 'Yes', 'Okk', 'Ha ha',
    'yes send', 'plz scanner send karo', 'Scanner dalo', 'Bhej dijiye main baad main karta huu',
    'ok', 'thik hai', 'theek hai', 'done', 'ji haan', 'bilkul', 'QR bhej do',
    'thik hai qr dalo', 'send karo'])
def test_bound_offer_reply_is_consent(text):
    assert offer_response_acceptance(text)


# The same replies against no offer at all must never authorize a payment:
# only the caller's binding of a sent offer makes a bare affirmative an answer.
@pytest.mark.parametrize('text', ['ok', 'okk', 'Confirm order', 'Ha ha', 'thik hai', 'done'])
def test_bare_affirmative_alone_is_not_an_unprompted_request(text):
    assert not payment_acceptance(text, explicit=True)


# A reply that questions, defers, refuses or moves the terms stays a rejection
# even when it answers our offer and even when it opens affirmatively.
@pytest.mark.parametrize('text', ['Aap ke website se book Kiya to discount milega keya', '1min',
    'Not now', 'plz call me on my number', 'ek min wait', 'No fast card', 'Card transfer  ?',
    'Dekh raha hu', 'Can I personally visit your office', 'Nahi itna Nahi de paunga', 'Cash hai',
    'Wait', 'But privacy?', 'Kb tk lane aa jayega card ko', 'Cash  delivery',
    'How will i send my card and where ?', 'How many days it will take guys',
    'Lekin me to mp jabalpur se huu', 'Abhi nahi', 'Urdu me please', 'Ok but kitna din me melaga',
    'Ek baar me full payment kardu', 'If I want to do self transfer then??',
    'Original card abi active b nhi h m bhj dunga'])
def test_bound_offer_still_rejects_questions_deferrals_and_changed_terms(text):
    assert not offer_response_acceptance(text)


def test_direct_qr_offer_question_is_recognisable_prose():
    """The gateway must recognise the answer to the question it actually asks.

    prepare_offer asks about a "payment QR" in the configured production mode.
    The structural outbound marker is the real authority; this pins the prose
    fallback so a hand-typed teammate question keeps working too.
    """
    import re
    from app.services.customer_pilot_policy import QuoteSpec, compute_quote
    from app.services.customer_pilot_payments import review_payload

    class _Run:
        id = 'ffffffff-ffff-4fff-8fff-ffffffffffff'

    quote = compute_quote(QuoteSpec(tier='classic', service='self', custom=False, pickup=False,
                                    discount=0, payment_plan='advance', mx_variant=None))
    fallback = (r'\b(?:shall|should|may|can) i send(?: you)? (?:the |a )?(?:whatsapp )?payment '
                r'(?:request|link|interface|qr(?: code)?|scanner)\b[^?]*\?')
    for direct, native in ((True, False), (False, True), (False, False)):
        body = review_payload(_Run(), quote, None, native=native, direct=direct)['text']['body']
        assert re.search(fallback, body.lower()), body
