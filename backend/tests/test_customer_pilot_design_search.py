"""Real approved-library selection, without model/provider/customer effects."""
import pytest
from app.services.customer_pilot import catalogue, context_catalogue


def search(text, **fields):
    return context_catalogue([{'speaker': 'customer', 'text': text, **fields}])


@pytest.mark.parametrize('query', ['Mujhe sher wala card chahiye', 'शेर वाला कार्ड चाहिए',
    'Can I get a lion on my card?', 'Lion sample', 'lion black gold'])
def test_lion_queries_find_actual_lion_subjects_without_substring_false_matches(query):
    rows = search(query)
    assert rows
    assert {'cc-n361', 'cc-n336'} & {r['id'] for r in rows}
    # Millionaires contains the letters "lion" but is not a lion subject.
    assert 'cc-n365' not in {r['id'] for r in rows}
    assert all(r['retrieval'] == 'matching_metadata' for r in rows)


@pytest.mark.parametrize('query', ['Hanumam card', 'बजरंगबली कार्ड', 'Hanumanji sample'])
def test_spelling_and_hindi_alias_find_the_approved_subject(query):
    assert 'cc-n017' in {r['id'] for r in search(query)}


@pytest.mark.parametrize('variant', ['gold', 'centurion', 'forest', 'platinum', 'satellite'])
def test_exact_amex_variant_prefers_the_real_front_back_sample(variant):
    rows = search('American Express ' + variant + ' sample please')
    assert rows[0]['id'] == 'sample-amex-' + variant + '-front-back'
    assert rows[0]['asset_kind'] == 'sample_photo'
    assert rows[0]['view'] == 'front_and_back'


@pytest.mark.parametrize('query', ['Batman wala black gold card hai?', 'My company logo on a black gold card',
    'samurai theme sample', 'मेरे लोगो वाला ब्लैक गोल्ड कार्ड'])
def test_unavailable_subject_does_not_become_unrelated_matching_colour(query):
    assert search(query) == []


@pytest.mark.parametrize('query', ['Hi', 'How do I pay the advance?', 'Payment done', 'Okay',
    'Please call me', 'Our order is late'])
def test_non_design_turn_does_not_restart_browsing(query):
    assert search(query) == []


def test_customer_burst_and_quoted_target_keep_visual_lookup_bounded():
    turns = [{'speaker':'customer', 'text':'sher wala'}, {'speaker':'customer', 'text':'gold mein'}]
    assert context_catalogue(turns)
    quoted = search('this one', reply_to={'text':'Quiet Power', 'image_label':'image_1'})
    assert quoted[0]['id'] == 'cc-n361'
    assert len(quoted) <= 16
    assert len(search('Show me design samples')) <= 16


def test_latest_payment_request_does_not_inherit_old_visual_intent():
    turns = [{'speaker':'customer','text':'sher design'},
        {'speaker':'ai','text':'Here is the image','image_label':'image_1'},
        {'speaker':'customer','text':'Send the payment QR now'}]
    assert context_catalogue(turns) == []


def test_descriptions_and_finish_are_evidence_without_urls_or_prices():
    rows = search('lion silver')
    source = {a['id']:a for a in catalogue()}
    assert rows
    for row in rows:
        assert row['finish'] == source[row['id']]['finish']
        assert row['description'] == source[row['id']].get('description', '')[:220]
        assert 'image_url' not in row and 'website_url' not in row
