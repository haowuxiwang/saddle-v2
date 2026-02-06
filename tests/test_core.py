import unittest
import os
import json
import tempfile
import requests
from unittest.mock import MagicMock, patch
from core.config_manager import ConfigManager
from core.layout_engine import LayoutEngine
from docx import Document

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
        
    def test_call_ocr_api_mock(self):
        self.mock_config.api_url = ""
        result = self.engine.call_ocr_api("unused.jpg")
        self.assertIn("PaddleOCR Convert Result", result)

    def test_call_ocr_api_missing_file(self):
        with self.assertRaises(FileNotFoundError):
            self.engine.call_ocr_api(os.path.join(self.test_dir.name, "missing.jpg"))

    @patch('core.layout_engine.requests.post')
    def test_call_ocr_api_request_error(self, mock_post):
        mock_post.side_effect = requests.exceptions.RequestException("boom")
        img_path = os.path.join(self.test_dir.name, "test.jpg")
        with open(img_path, "wb") as f:
            f.write(b"dummy")
        with self.assertRaises(Exception):
            self.engine.call_ocr_api(img_path)

    @patch('core.layout_engine.requests.post')
    def test_call_ocr_api_invalid_json(self, mock_post):
        mock_response = MagicMock()
        mock_response.json.side_effect = ValueError("bad")
        mock_response.status_code = 200
        mock_post.return_value = mock_response
        img_path = os.path.join(self.test_dir.name, "test.jpg")
        with open(img_path, "wb") as f:
            f.write(b"dummy")
        with self.assertRaises(Exception):
            self.engine.call_ocr_api(img_path)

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

    def test_parse_markdown_table_no_pipes(self):
        table_lines = [
            "A|B",
            "|---|---|",
            "1|2"
        ]
        rows = self.engine._parse_markdown_table(table_lines)
        self.assertEqual(rows[0], ["A", "B"])
        self.assertEqual(rows[1], ["1", "2"])

    @patch('core.layout_engine.LayoutEngine.call_ocr_api')
    def test_convert_to_word(self, mock_api):
        mock_api.return_value = "# Title\n| Col1 | Col2 |\n|---|---|\n| Val1 | Val2 |\nAfter"
        
        img_path = os.path.join(self.test_dir.name, "test.jpg")
        with open(img_path, "wb") as f:
            f.write(b"dummy")
            
        output_path = os.path.join(self.test_dir.name, "output.docx")
        
        self.engine.convert_to_word(img_path, output_path)
        self.assertTrue(os.path.exists(output_path))
        
    @patch('core.layout_engine.LayoutEngine.call_ocr_api')
    def test_convert_to_word_image_fallback(self, mock_api):
        mock_api.return_value = "![x](http://example.com/image.png)\nLine"
        img_path = os.path.join(self.test_dir.name, "test.jpg")
        with open(img_path, "wb") as f:
            f.write(b"dummy")
        output_path = os.path.join(self.test_dir.name, "output_image.docx")
        with patch.object(self.engine, "_add_image_to_word", side_effect=Exception("fail")):
            self.engine.convert_to_word(img_path, output_path)
        self.assertTrue(os.path.exists(output_path))

    @patch('core.layout_engine.LayoutEngine.call_ocr_api')
    def test_convert_to_excel(self, mock_api):
        mock_api.return_value = "| Col1 | Col2 |\n|---|---|\n| Val1 | Val2 |\nText"
        
        img_path = os.path.join(self.test_dir.name, "test.jpg")
        with open(img_path, "wb") as f:
            f.write(b"dummy")
            
        output_path = os.path.join(self.test_dir.name, "output.xlsx")
        
        self.engine.convert_to_excel(img_path, output_path)
        self.assertTrue(os.path.exists(output_path))

    def test_process_normal_line_headings(self):
        doc = Document()
        self.engine._process_normal_line_to_word(doc, "## Subtitle")
        self.engine._process_normal_line_to_word(doc, "### Subsubtitle")
        self.assertTrue(len(doc.paragraphs) >= 2)

    @patch('core.layout_engine.requests.get')
    def test_add_image_to_word(self, mock_get):
        mock_response = MagicMock()
        mock_response.content = b"fake"
        mock_response.raise_for_status.return_value = None
        mock_get.return_value = mock_response
        doc = Document()
        with patch.object(doc, "add_picture") as mock_add:
            self.engine._add_image_to_word(doc, "http://example.com/image.png")
            mock_add.assert_called()

    def test_process_table_no_rows(self):
        doc = Document()
        self.engine._process_table_to_word(doc, ["|---|---|"])
        self.assertTrue(True)

    def test_process_table_no_cols(self):
        doc = Document()
        with patch.object(self.engine, "_parse_markdown_table", return_value=[[]]):
            self.engine._process_table_to_word(doc, ["| |"])
        self.assertTrue(True)

    @patch('core.layout_engine.LayoutEngine.call_ocr_api')
    def test_convert_to_excel_no_table(self, mock_api):
        mock_api.return_value = "No tables here"
        img_path = os.path.join(self.test_dir.name, "test.jpg")
        with open(img_path, "wb") as f:
            f.write(b"dummy")
        output_path = os.path.join(self.test_dir.name, "output_empty.xlsx")
        self.engine.convert_to_excel(img_path, output_path)
        self.assertTrue(os.path.exists(output_path))

if __name__ == '__main__':
    unittest.main()
