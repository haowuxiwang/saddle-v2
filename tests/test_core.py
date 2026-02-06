import unittest
import os
import json
import tempfile
from unittest.mock import MagicMock, patch
from core.config_manager import ConfigManager
from core.layout_engine import LayoutEngine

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

class TestLayoutEngine(unittest.TestCase):
    def setUp(self):
        self.mock_config = MagicMock()
        self.mock_config.api_url = "http://mock-api"
        self.mock_config.api_token = "mock-token"
        self.engine = LayoutEngine(self.mock_config)
        self.test_dir = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.test_dir.cleanup()

    @patch('core.layout_engine.requests.post')
    def test_call_ocr_api_success(self, mock_post):
        mock_response = MagicMock()
        mock_response.json.return_value = {"markdown": "# Hello\nWorld"}
        mock_response.status_code = 200
        mock_post.return_value = mock_response
        
        # Create dummy image file
        img_path = os.path.join(self.test_dir.name, "test.jpg")
        with open(img_path, "wb") as f:
            f.write(b"dummy")
            
        result = self.engine.call_ocr_api(img_path)
        self.assertEqual(result, "# Hello\nWorld")
        
    def test_parse_markdown_table(self):
        table_lines = [
            "| A | B |",
            "|---|---|",
            "| 1 | 2 |"
        ]
        rows = self.engine._parse_markdown_table(table_lines)
        self.assertEqual(len(rows), 2) # Header + 1 Row (separator skipped)
        self.assertEqual(rows[0], ["A", "B"])
        self.assertEqual(rows[1], ["1", "2"])

    @patch('core.layout_engine.LayoutEngine.call_ocr_api')
    def test_convert_to_word(self, mock_api):
        mock_api.return_value = "# Title\n| Col1 | Col2 |\n|---|---|\n| Val1 | Val2 |"
        
        img_path = os.path.join(self.test_dir.name, "test.jpg")
        with open(img_path, "wb") as f:
            f.write(b"dummy")
            
        output_path = os.path.join(self.test_dir.name, "output.docx")
        
        self.engine.convert_to_word(img_path, output_path)
        self.assertTrue(os.path.exists(output_path))
        
    @patch('core.layout_engine.LayoutEngine.call_ocr_api')
    def test_convert_to_excel(self, mock_api):
        mock_api.return_value = "| Col1 | Col2 |\n|---|---|\n| Val1 | Val2 |"
        
        img_path = os.path.join(self.test_dir.name, "test.jpg")
        with open(img_path, "wb") as f:
            f.write(b"dummy")
            
        output_path = os.path.join(self.test_dir.name, "output.xlsx")
        
        self.engine.convert_to_excel(img_path, output_path)
        self.assertTrue(os.path.exists(output_path))

if __name__ == '__main__':
    unittest.main()
