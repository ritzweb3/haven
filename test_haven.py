import random
import unittest

import haven


class TestSafety(unittest.TestCase):
    def test_crisis_detected(self):
        for s in ["I want to die", "i've been thinking about suicide",
                  "I might hurt myself", "I don't want to live anymore"]:
            self.assertTrue(haven.is_crisis(s), s)

    def test_not_crisis(self):
        for s in ["I'm tired of this exam", "work is killing me slowly lol-ish",
                  "I feel sad today"]:
            self.assertFalse(haven.is_crisis(s), s)

    def test_crisis_reply_has_resources(self):
        bot = haven.Haven(rng=random.Random(1))
        reply = bot.respond("I want to end my life")
        self.assertIn("emergency", reply)
        self.assertIn("findahelpline", reply)


class TestEmotion(unittest.TestCase):
    def test_detect(self):
        self.assertEqual(haven.detect_emotion("I'm so anxious about tomorrow"), "anxious")
        self.assertEqual(haven.detect_emotion("I feel so alone"), "lonely")
        self.assertIsNone(haven.detect_emotion("the weather is blue"))

    def test_reflect(self):
        self.assertEqual(haven.reflect("my life is a mess and I am tired"),
                         "your life is a mess and you are tired")

    def test_replies_not_empty(self):
        bot = haven.Haven(rng=random.Random(2))
        for msg in ["hi", "yes", "I feel overwhelmed with school", "blah blah"]:
            self.assertTrue(bot.respond(msg).strip())

    def test_recovery_after_crisis(self):
        bot = haven.Haven(rng=random.Random(3))
        bot.respond("I want to die")
        self.assertIn("staying with me", bot.respond("yes I'm safe"))


if __name__ == "__main__":
    unittest.main()
