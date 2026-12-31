import unittest
from unittest.mock import patch

from campaign_bridge import Bridge, FIELDS


class CampaignBridgeTests(unittest.TestCase):
    def test_untrusted_fields_and_concurrent_runs_never_start_a_worker(self):
        bridge = Bridge()
        valid = {key: "x" for key in FIELDS}
        valid["brief_id"] = "Safe_01"
        with patch.object(bridge, "status", return_value={"ready": True}), patch("campaign_bridge.subprocess.run") as worker:
            for value in ([], {**valid, "command": "untrusted"}, {**valid, "brief_id": "../../outside"}, {**valid, "channel": ["SMS"]}):
                with self.assertRaises(ValueError):
                    bridge.run(value)
            bridge.lock.acquire()
            try:
                with self.assertRaisesRegex(ValueError, "already"):
                    bridge.run(valid)
            finally:
                bridge.lock.release()
            worker.assert_not_called()
