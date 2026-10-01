import pytest
from app.services.customer_pilot_turns import payment_acceptance, closing_ack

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
