import unittest

from parcels import api, repo


class TrackingTest(unittest.TestCase):
    def setUp(self):
        repo.reset()

    def test_register_and_deliver(self):
        self.assertTrue(api.handle_register({"track": "RU1", "recipient": "r1"})["ok"])
        r = api.handle_status({"track": "RU1", "status": "delivered"})
        self.assertTrue(r["ok"])

    def test_unknown_status(self):
        api.handle_register({"track": "RU2", "recipient": "r2"})
        self.assertFalse(api.handle_status({"track": "RU2", "status": "lost"})["ok"])
