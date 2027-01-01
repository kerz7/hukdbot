"""Run with: python -m unittest"""
import unittest
from datetime import datetime, timezone

import bot


def deal(title, price=None):
    return {"id": "1", "title": title, "price": price, "price_text": f"£{price}" if price else "",
            "link": "https://www.hotukdeals.com/deals/x-1", "merchant": "", "image": None,
            "time": datetime.now(timezone.utc)}


class Keywords(unittest.TestCase):
    def check(self, line, title, price=None):
        return bot.matches(bot.parse_rule(line), deal(title, price))

    def test_words(self):
        self.assertTrue(self.check("tower", "Princess Smart TOWER Fan"))
        self.assertTrue(self.check("fan tower", "Princess Tower Fans"))
        self.assertFalse(self.check("fan", "Fantastic offer"))

    def test_phrase_exclude_price(self):
        self.assertTrue(self.check('"air fryer"', "Ninja Air Fryer"))
        self.assertFalse(self.check('"air fryer"', "Fryer with air vent"))
        self.assertFalse(self.check("lego -duplo", "LEGO Duplo Train"))
        self.assertTrue(self.check("dyson max:150", "Dyson V8", 150))
        self.assertFalse(self.check("dyson max:150", "Dyson V8", 151))
        self.assertFalse(self.check("dyson max:150", "Dyson V8"))

    def test_ignored_lines(self):
        for line in ("", "# note", "-duplo"):
            self.assertIsNone(bot.parse_rule(line))


class Links(unittest.TestCase):
    def test_product_name(self):
        for title, expected in {
            "Princess White Smart Heating and Cooling Tower Fan, App controlled, 200W - 2 Year Warranty":
                "Princess White Smart Heating and Cooling Tower Fan, App controlled, 200W",
            "KontrolFreek Thumb Grips (Pack of 8) - £0.97 + Free Click & Collect at Currys":
                "KontrolFreek Thumb Grips (Pack of 8)",
            "Tower Slow Cooker, Black - T19065BLK": "Tower Slow Cooker, Black T19065BLK",
            "Hot Wheels Track Set - With Code - Free C&C Only": "Hot Wheels Track Set",
            "£10 Amazon Gift Card": "£10 Amazon Gift Card",
        }.items():
            self.assertEqual(bot.product_name(title), expected)

    def test_long_titles_fit_discord(self):
        for title in ("é£& " * 100, "x" * 400, "日本 " * 150):
            for button in bot.buttons(deal(title, 5.0)):
                self.assertLessEqual(len(button["url"]), 512)


if __name__ == "__main__":
    unittest.main()
