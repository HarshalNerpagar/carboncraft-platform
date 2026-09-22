"""Pure mapping checks; no database, gateway or notifications."""
import unittest
from app.api.website.orders import _map_card_type
from app.models.order import CardType
class CatalogueFinishes(unittest.TestCase):
    def test_body_finish_wins_over_design_name_and_engraving(self):
        for finish, expected in [
            ('Matte black brass with gold engraving', CardType.MATTE_BLACK),
            ('Matte black stainless steel with silver engraving', CardType.MATTE_BLACK),
            ('Brushed gold stainless steel with black engraving', CardType.GOLD),
            ('Brushed silver stainless steel with black engraving', CardType.WEBSITE_DESIGN),
        ]:
            for name in ['The Gold Standard', 'Rose Gold Club', 'Black Panther']:
                with self.subTest(finish=finish,name=name):
                    self.assertEqual(_map_card_type(name,finish), expected)
    def test_legacy_names_still_map(self):
        self.assertEqual(_map_card_type('Rose Gold',None),CardType.ROSE_GOLD)
        self.assertEqual(_map_card_type('Gold',None),CardType.GOLD)
        self.assertEqual(_map_card_type('Glossy',None),CardType.GLOSSY)
