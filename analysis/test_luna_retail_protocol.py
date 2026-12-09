import unittest

from luna_retail_protocol import STOP, language_prompt, parse_simulator_reply, simulator_prompt


class LunaRetailProtocolTests(unittest.TestCase):
    def test_simulator_uses_only_visible_turns(self):
        prompt = simulator_prompt({"reason": "cancel A17"}, [
            {"role": "system", "content": "private instructions"},
            {"role": "tool", "content": "private result"},
            {"role": "assistant", "content": "How can I help?", "raw_data": "private usage"},
        ])
        self.assertIn("How can I help?", prompt)
        self.assertIn('return exactly {"role":"user","content":"###STOP###"}', prompt)
        self.assertNotIn("private", prompt)

    def test_fixed_opening_withholds_verification_fields_until_after_greeting(self):
        scenario = {
            "reason_for_call": "Return the chair",
            "known_info": "Pat Lee, postal code 12345",
            "unknown_info": "No email",
        }
        greeting = {"role": "assistant", "content": "Hi! How can I help you today?"}
        prompt = simulator_prompt(scenario, [greeting])
        self.assertIn("Return the chair", prompt)
        self.assertNotIn("12345", prompt)
        self.assertIn("Treat examples and placeholder values as examples.", prompt)
        self.assertNotIn("No email", prompt)
        prompt = simulator_prompt(scenario, [
            greeting,
            {"role": "user", "content": "I'd like to return the chair."},
            {"role": "assistant", "content": "What's your name and ZIP code?"},
        ])
        self.assertIn("Pat Lee, postal code 12345", prompt)

    def test_simulator_checks_role_and_stop_marker(self):
        self.assertEqual(parse_simulator_reply('{"role":"user","content":"Cancel A17."}'), "Cancel A17.")
        self.assertEqual(parse_simulator_reply('{"role":"user","content":"###STOP###"}'), STOP)
        for content in (
            '[]', '{"role":"assistant","content":"yes"}',
            '{"role":"user","content":"Thanks ###STOP###"}',
            '{"role":"user","content":""}',
        ):
            with self.subTest(content=content), self.assertRaises(ValueError):
                parse_simulator_reply(content)

    def test_language_prompt_preserves_assertions_without_metadata(self):
        prompt = language_prompt(["Confirm A17."], [
            {"role": "assistant", "content": "I canceled A17.", "raw_data": {"model": "hidden"}},
        ])
        self.assertIn("Confirm A17.", prompt)
        self.assertIn("I canceled A17.", prompt)
        self.assertNotIn("hidden", prompt)
