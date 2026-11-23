"""Offline image relevance checks. No database, models or provider calls."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS
import unittest

from app.services.customer_pilot_image_selection import (
    ORDER_GUIDE_THUMBNAIL, select_image_candidates,
)


class ImageSelectionTests(unittest.TestCase):
    def setUp(self):
        self.reply = datetime(2026, 9, 29, tzinfo=timezone.utc)
        self.count = 0

    def message(self, text='', *, image=False, customer=True, old=False, url=None):
        self.count += 1
        return NS(id=self.count, content=text, sender_type='customer' if customer else 'ai',
                  message_type='image' if image else 'text', media_url=url,
                  created_at=self.reply + timedelta(seconds=-10 if old else self.count))

    def select(self, rows, quotes=None, last_reply=True):
        return select_image_candidates(rows, quotes or {}, self.reply if last_reply else None, rows[-1].id)

    def test_unquoted_order_guide_is_never_attached(self):
        guide=self.message(image=True, customer=False, old=True, url=ORDER_GUIDE_THUMBNAIL)
        incoming=self.message('Show designs')
        selected, omitted=self.select([guide,incoming])
        self.assertEqual(selected,[]);self.assertEqual(omitted,{guide.id})

    def test_quoted_order_guide_remains_visible(self):
        guide=self.message(image=True, customer=False, old=True, url=ORDER_GUIDE_THUMBNAIL)
        incoming=self.message('What is shown here?')
        selected, omitted=self.select([guide,incoming],{incoming.id:guide})
        self.assertEqual(selected,[guide]);self.assertFalse(omitted)

    def test_old_pictures_omitted_on_clear_nonvisual_continuations(self):
        for text in ('Send payment link please','How much advance?', 'Delivery time?',
                     'How many days?', 'Does it work in ATM?', 'What is the remaining balance?'):
            with self.subTest(text=text):
                old=self.message(image=True,old=True); incoming=self.message(text)
                selected, omitted=self.select([old,incoming])
                self.assertEqual(selected,[]);self.assertEqual(omitted,{old.id})

    def test_ambiguous_references_corrections_and_comparisons_keep_images(self):
        for text in ('yes','How much for this?', 'Same one', 'This is not Amex',
                     'Compare both', 'yeh wala', 'Payment for that design', 'No, delivery first'):
            with self.subTest(text=text):
                old=self.message(image=True,old=True);incoming=self.message(text)
                selected, omitted=self.select([old,incoming])
                self.assertEqual(selected,[old]);self.assertFalse(omitted)

    def test_new_burst_images_survive_payment_question(self):
        old=self.message(image=True,old=True);new=self.message(image=True)
        incoming=self.message('Send payment link')
        selected, omitted=self.select([old,new,incoming])
        self.assertEqual(selected,[new]);self.assertEqual(omitted,{old.id})

    def test_current_late_image_is_kept_even_before_reply_timestamp(self):
        incoming=self.message(image=True,old=True)
        selected, omitted=self.select([incoming])
        self.assertEqual(selected,[incoming]);self.assertFalse(omitted)

    def test_unanswered_image_caption_referencing_old_design_keeps_context(self):
        old=self.message(image=True,old=True)
        new=self.message('Compare with previous design',image=True)
        incoming=self.message('Send payment link')
        selected, omitted=self.select([old,new,incoming])
        self.assertEqual(selected,[new,old]);self.assertFalse(omitted)

    def test_explicit_quote_and_nested_parent_always_kept(self):
        image=self.message(image=True,old=True)
        middle=self.message('This one',old=True)
        incoming=self.message('Send payment link')
        selected, omitted=self.select([middle,incoming],{incoming.id:middle,middle.id:image})
        self.assertEqual(selected,[image]);self.assertFalse(omitted)

    def test_historical_quote_does_not_reattach_irrelevant_old_picture(self):
        image=self.message(image=True,old=True);old=self.message('This one',old=True)
        incoming=self.message('How much advance?')
        selected, omitted=self.select([image,old,incoming],{old.id:image})
        self.assertEqual(selected,[]);self.assertEqual(omitted,{image.id})

    def test_quoted_picture_priority_and_deduplication(self):
        first=self.message(image=True);second=self.message(image=True)
        incoming=self.message('Compare these',old=False)
        selected, omitted=self.select([first,second,incoming],{incoming.id:first})
        self.assertEqual(selected,[first,second]);self.assertFalse(omitted)

    def test_all_customer_pictures_kept_before_first_reply(self):
        old=self.message(image=True,old=True);incoming=self.message('payment')
        selected, omitted=self.select([old,incoming],last_reply=False)
        self.assertEqual(selected,[old]);self.assertFalse(omitted)

    def test_document_candidate_and_provider_chronology_do_not_affect_arrival(self):
        doc=self.message(image=True);doc.message_type='document'
        doc.provider_sent_at=self.reply-timedelta(days=1)
        incoming=self.message('payment link')
        selected, omitted=self.select([doc,incoming])
        self.assertEqual(selected,[doc]);self.assertFalse(omitted)

    # diet.skip_own_images: our catalogue and sample photos are never re-attached unless quoted now.
    OWN = frozenset({'local:pilot-sample-1.jpg', 'https://carboncraft.in/a/mockup.webp'})

    def own_select(self, rows, quotes=None, own=OWN):
        return select_image_candidates(rows, quotes or {}, self.reply, rows[-1].id, own_catalogue=own)

    def test_own_catalogue_and_sample_photos_are_not_reattached(self):
        sample=self.message(image=True, customer=False, old=True, url='local:pilot-sample-1.jpg')
        mockup=self.message(image=True, customer=False, old=True, url='https://carboncraft.in/a/mockup.webp')
        incoming=self.message('How much for this design?')
        selected, omitted=self.own_select([sample,mockup,incoming])
        self.assertEqual(selected,[]);self.assertEqual(omitted,{sample.id,mockup.id})

    def test_flag_off_keeps_todays_selection(self):
        sample=self.message(image=True, customer=False, old=True, url='local:pilot-sample-1.jpg')
        incoming=self.message('How much for this design?')
        selected, omitted=self.own_select([sample,incoming], own=frozenset())
        self.assertEqual(selected,[sample]);self.assertFalse(omitted)

    def test_customer_photos_previews_and_staff_uploads_keep_todays_behaviour(self):
        customer=self.message(image=True, old=True, url='local:pilot-sample-1.jpg')  # same name, but the customer sent it
        preview=self.message(image=True, customer=False, old=True, url='local:pilot-preview-' + 'a' * 32 + '.png')
        staff=self.message(image=True, customer=False, old=True, url='local:0123abcd.jpg')
        incoming=self.message('Is this okay?')
        selected, omitted=self.own_select([customer,preview,staff,incoming])
        self.assertEqual(selected,[staff,preview,customer]);self.assertFalse(omitted)

    def test_quoted_own_sample_is_still_attached(self):
        sample=self.message(image=True, customer=False, old=True, url='local:pilot-sample-1.jpg')
        incoming=self.message('This one in silver?')
        selected, omitted=self.own_select([sample,incoming],{incoming.id:sample})
        self.assertEqual(selected,[sample]);self.assertFalse(omitted)

    def test_own_catalogue_images_cover_the_names_we_send_under(self):
        import hashlib
        from app.services import customer_pilot as live, customer_pilot_media as media
        from app.services.customer_pilot_context import own_catalogue_images
        refs = own_catalogue_images()
        sample = media.samples()[0]
        self.assertEqual(refs['local:' + sample['filename']], {'design_id': sample['id'], 'name': sample['name']})
        item = next(i for i in live.catalogue() if i.get('image_url'))
        cached = 'local:pilot-catalogue-v1-' + hashlib.sha256(item['image_url'].encode()).hexdigest() + '.jpg'
        self.assertEqual(refs[cached]['design_id'], item['id'])        # how customer_pilot_media.catalogue_image stores a send
        self.assertEqual(refs[item['image_url']]['design_id'], item['id'])
        self.assertNotIn(ORDER_GUIDE_THUMBNAIL, refs)


if __name__ == '__main__':
    unittest.main()
