import unittest
import os
import json
import tempfile
from unittest.mock import MagicMock, patch
from core.config_manager import ConfigManager

class TestConfigManager(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.TemporaryDirectory()
        self.config_path = os.path.join(self.test_dir.name, "test_config.json")
        
    def tearDown(self):
        self.test_dir.cleanup()

    def test_load_default(self):
        cm = ConfigManager(self.config_path)
        self.assertEqual(cm.config, {})

    def test_save_and_load(self):
        cm = ConfigManager(self.config_path)
        cm.set("api_url", "http://test.com")
        cm.set("api_token", "12345")
        cm.save_config()
        
        # Reload
        cm2 = ConfigManager(self.config_path)
        self.assertEqual(cm2.api_url, "http://test.com")
        self.assertEqual(cm2.api_token, "12345")

    def test_property_accessors(self):
        cm = ConfigManager(self.config_path)
        cm.api_url = "http://api"
        cm.api_token = "token"
        cm.model_name = "model"
        cm.custom_output_enabled = True
        cm.custom_output_dir = "/tmp/out"
        self.assertEqual(cm.api_url, "http://api")
        self.assertEqual(cm.api_token, "token")
        self.assertEqual(cm.model_name, "model")
        self.assertTrue(cm.custom_output_enabled)
        self.assertEqual(cm.custom_output_dir, "/tmp/out")

    def test_load_invalid_json(self):
        with open(self.config_path, "w", encoding="utf-8") as f:
            f.write("{invalid")
        cm = ConfigManager(self.config_path)
        self.assertEqual(cm.config, {})

    @patch("core.config_manager.open", side_effect=OSError("fail"))
    def test_save_config_error(self, _mock_open):
        cm = ConfigManager(self.config_path)
        cm.set("api_url", "http://test.com")
        cm.save_config()

if __name__ == '__main__':
    unittest.main()
