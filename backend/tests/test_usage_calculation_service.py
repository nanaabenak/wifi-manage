import unittest

from app.services.usage_calculation_service import normalize_mac_address


class UsageCalculationServiceTests(unittest.TestCase):
    def test_normalize_mac_address(self) -> None:
        self.assertEqual(normalize_mac_address("AA-BB-CC-DD-EE-FF"), "aabbccddeeff")
        self.assertEqual(normalize_mac_address("aa:bb:cc:dd:ee:ff"), "aabbccddeeff")


if __name__ == "__main__":
    unittest.main()
