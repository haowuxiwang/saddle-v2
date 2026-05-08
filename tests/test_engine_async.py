import unittest
from unittest.mock import MagicMock, patch, call
from core.saddle_engine import SaddleEngine
import tempfile
import os
import io
import json
import sys
import types
from PIL import Image
from docx import Document

class TestSaddleEngineAsync(unittest.TestCase):
    def setUp(self):
        self.mock_config = MagicMock()
        self.mock_config.api_url = "http://test-api"
        self.mock_config.api_token = "test-token"
        self.mock_config.model_name = "PaddleOCR-VL-1.5"
        self.engine = SaddleEngine(self.mock_config)
        self.engine.set_log_callback(MagicMock())

    @patch('core.saddle_engine.requests.post')
    def test_submit_ocr_task_success(self, mock_post):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "code": 0,
            "data": {"jobId": "12345"}
        }
        mock_post.return_value = mock_response

        with patch('builtins.open', unittest.mock.mock_open(read_data=b'fake_data')):
            job_id = self.engine.submit_async_task("dummy.jpg")

        self.assertEqual(job_id, "12345")

        args, kwargs = mock_post.call_args
        self.assertIn('data', kwargs)
        data = kwargs['data']
        self.assertIn('model', data)
        self.assertEqual(data['model'], "PaddleOCR-VL-1.5")
        self.assertIn('headers', kwargs)
        self.assertEqual(kwargs['headers']['Authorization'], "token test-token")
        self.assertIn('files', kwargs)
        self.assertIn('file', kwargs['files'])

    def test_prepare_upload_file_image(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            img_path = os.path.join(temp_dir, "test.png")
            img = Image.new("RGB", (10, 10), color="white")
            img.save(img_path, format="PNG")
            upload_name, data, mime_type = self.engine._prepare_upload_file(img_path)
            self.assertTrue(upload_name.endswith(".png") or upload_name.endswith(".jpg"))
            self.assertTrue(len(data) > 0)
            self.assertTrue(mime_type.startswith("image/"))

    def test_prepare_upload_file_non_image(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            txt_path = os.path.join(temp_dir, "note.txt")
            with open(txt_path, "w", encoding="utf-8") as f:
                f.write("hello")
            upload_name, data, mime_type = self.engine._prepare_upload_file(txt_path)
            self.assertEqual(upload_name, "note.txt")
            self.assertEqual(data, b"hello")
            self.assertIn("text/", mime_type)

    def test_prepare_upload_file_unknown_mime_fallback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            bin_path = os.path.join(temp_dir, "note.unknown")
            with open(bin_path, "wb") as f:
                f.write(b"bin")
            upload_name, data, mime_type = self.engine._prepare_upload_file(bin_path)
            self.assertEqual(upload_name, "note.unknown")
            self.assertEqual(data, b"bin")
            self.assertEqual(mime_type, "application/octet-stream")

    def test_prepare_upload_file_resize_and_convert(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            img_path = os.path.join(temp_dir, "big.png")
            img = Image.new("RGBA", (200, 200), color=(255, 0, 0, 128))
            img.save(img_path, format="PNG")
            self.engine.max_image_side = 50
            upload_name, data, mime_type = self.engine._prepare_upload_file(img_path)
            self.assertTrue(upload_name.endswith(".png") or upload_name.endswith(".jpg"))
            self.assertTrue(len(data) > 0)
            self.assertTrue(mime_type.startswith("image/"))

    def test_prepare_upload_image_downscale_and_filter(self):
        img = Image.new("RGBA", (200, 200), color=(255, 0, 0, 128))
        self.engine.max_image_side = 50
        self.engine.min_image_side = 10
        upload_name, data, mime_type = self.engine._prepare_upload_image(img, "x.png", pdf_mode=False)
        self.assertTrue(upload_name.endswith(".jpg"))
        self.assertTrue(len(data) > 0)
        self.assertEqual(mime_type, "image/jpeg")

    def test_prepare_upload_image_large_size_second_pass(self):
        class FakeBuf(io.BytesIO):
            def getvalue(self):
                return b"x" * (9 * 1024 * 1024 + 10)
        img = Image.new("RGB", (50, 50), color="white")
        with patch('core.saddle_engine.io.BytesIO', side_effect=lambda: FakeBuf()):
            upload_name, data, mime_type = self.engine._prepare_upload_image(img, "x.png", pdf_mode=False)
        self.assertTrue(upload_name.endswith(".jpg"))
        self.assertTrue(len(data) > 0)
        self.assertEqual(mime_type, "image/jpeg")

    @patch('core.saddle_engine.requests.post')
    def test_submit_ocr_task_with_runtime_config(self, mock_post):
        self.engine.set_runtime_config("http://runtime-api", "runtime-token", "Runtime-Model")
        
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"code": 0, "data": {"jobId": "12345"}}
        mock_post.return_value = mock_response

        with patch('builtins.open', unittest.mock.mock_open(read_data=b'fake_data')):
            self.engine.submit_async_task("dummy.jpg")

        args, kwargs = mock_post.call_args
        self.assertEqual(args[0], "http://runtime-api")
        data = kwargs['data']
        self.assertEqual(data['model'], "Runtime-Model")
        self.assertEqual(kwargs['headers']['Authorization'], "token runtime-token")

    @patch('core.saddle_engine.time.sleep')
    @patch('core.saddle_engine.requests.post')
    def test_submit_ocr_task_sync_fallback(self, mock_post, mock_sleep):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"code": 0, "data": {}}
        mock_post.return_value = mock_response
        self.engine.retry_max_attempts = 2
        with patch('builtins.open', unittest.mock.mock_open(read_data=b'fake_data')):
            with self.assertRaises(Exception) as cm:
                self.engine.submit_async_task("dummy.jpg")

        self.assertIn("Failed to get Job ID", str(cm.exception))

    @patch('core.saddle_engine.time.sleep')
    @patch('core.saddle_engine.requests.post')
    def test_submit_ocr_task_http_error(self, mock_post, mock_sleep):
        mock_response = MagicMock()
        mock_response.status_code = 500
        mock_response.text = "server error"
        mock_post.return_value = mock_response
        self.engine.retry_max_attempts = 2
        with patch('builtins.open', unittest.mock.mock_open(read_data=b'fake_data')):
            with self.assertRaises(Exception) as cm:
                self.engine.submit_async_task("dummy.jpg")
        self.assertIn("HTTP Error 500", str(cm.exception))

    def test_set_runtime_config_getters(self):
        self.engine.set_runtime_config("http://runtime-api", "runtime-token", "Runtime-Model")
        self.assertEqual(self.engine._get_api_url(), "http://runtime-api")
        self.assertEqual(self.engine._get_api_token(), "runtime-token")
        self.assertEqual(self.engine._get_model_name(), "Runtime-Model")

    @patch('core.saddle_engine.requests.get')
    @patch('core.saddle_engine.time.sleep')
    def test_poll_ocr_task_success(self, mock_sleep, mock_get):
        mock_resp_pending = MagicMock()
        mock_resp_pending.status_code = 200
        mock_resp_pending.json.return_value = {"data": {"state": "PENDING"}}
        
        mock_resp_success = MagicMock()
        mock_resp_success.status_code = 200
        mock_resp_success.json.return_value = {
            "data": {
                "state": "done",
                "resultUrl": {"jsonUrl": "https://example.com/result.jsonl"}
            }
        }
        
        mock_get.side_effect = [mock_resp_pending, mock_resp_success]

        result = self.engine.poll_async_task("12345")
        
        self.assertEqual(result["data"]["state"], "done")
        self.assertEqual(mock_sleep.call_count, 1)

    @patch('core.saddle_engine.time.time')
    @patch('core.saddle_engine.time.sleep')
    @patch('core.saddle_engine.requests.get')
    def test_poll_ocr_task_progress_callback(self, mock_get, mock_sleep, mock_time):
        mock_resp_pending = MagicMock()
        mock_resp_pending.status_code = 200
        mock_resp_pending.json.return_value = {"data": {"state": "PENDING"}}
        mock_resp_success = MagicMock()
        mock_resp_success.status_code = 200
        mock_resp_success.json.return_value = {"data": {"state": "SUCCESS"}}
        mock_get.side_effect = [mock_resp_pending, mock_resp_success]
        mock_time.side_effect = [0, 5, 5, 5, 5, 5, 5, 5]
        progress = MagicMock()
        result = self.engine.poll_async_task("job-1", progress_callback=progress)
        self.assertEqual(result["data"]["state"], "SUCCESS")
        self.assertTrue(progress.called)
        self.assertEqual(progress.call_args_list[-1], call(100))

    @patch('core.saddle_engine.requests.get')
    def test_poll_ocr_task_failed(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "data": {"state": "FAILED", "msg": "Processing failed"}
        }
        mock_get.return_value = mock_resp

        with self.assertRaises(Exception) as cm:
            self.engine.poll_async_task("12345")
        
        self.assertIn("Job Failed: Processing failed", str(cm.exception))

    @patch('core.saddle_engine.time.time')
    @patch('core.saddle_engine.time.sleep')
    @patch('core.saddle_engine.requests.get')
    def test_poll_ocr_task_timeout(self, mock_get, mock_sleep, mock_time):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"data": {"state": "PENDING"}}
        mock_get.return_value = mock_resp
        mock_time.side_effect = [0, 0, 301, 301]

        with self.assertRaises(Exception) as cm:
            self.engine.poll_async_task("12345")

        self.assertIn("Polling timed out", str(cm.exception))

    @patch('core.saddle_engine.time.time')
    @patch('core.saddle_engine.time.sleep')
    @patch('core.saddle_engine.requests.get')
    def test_poll_ocr_task_unknown_state(self, mock_get, mock_sleep, mock_time):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"data": {"state": "MAYBE"}}
        mock_get.return_value = mock_resp
        mock_time.side_effect = [0, 0, 0, 301]
        with self.assertRaises(Exception) as cm:
            self.engine.poll_async_task("12345")
        self.assertIn("Polling timed out", str(cm.exception))

    def test_run_with_result_url_txt(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            input_path = os.path.join(temp_dir, "input.jpg")
            with open(input_path, "wb") as f:
                f.write(b"fake")
            output_dir = os.path.join(temp_dir, "out")
            self.engine.submit_async_task = MagicMock(return_value="job-1")
            self.engine.poll_async_task = MagicMock(return_value={
                "data": {"resultUrl": {"jsonUrl": "http://example.com/result.jsonl"}}
            })
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.json.return_value = [
                {"layoutParsingResults": [{"markdown": {"text": "hello"}}]}
            ]
            with patch('core.saddle_engine.requests.get', return_value=mock_resp):
                self.engine.run(input_path, output_dir, "Txt")
            output_path = os.path.join(output_dir, "input_converted.txt")
            self.assertTrue(os.path.exists(output_path))

    def test_run_with_result_url_json_word(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            input_path = os.path.join(temp_dir, "input.jpg")
            with open(input_path, "wb") as f:
                f.write(b"fake")
            output_dir = os.path.join(temp_dir, "out")
            self.engine.submit_async_task = MagicMock(return_value="job-1")
            self.engine.poll_async_task = MagicMock(return_value={
                "data": {"resultUrl": {"jsonUrl": "http://example.com/result.json"}}
            })
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.json.return_value = {"layoutParsingResults": [{"markdown": {"text": "Hello"}}]}
            with patch('core.saddle_engine.requests.get', return_value=mock_resp):
                self.engine.run(input_path, output_dir, "Word")
            output_path = os.path.join(output_dir, "input.docx")
            self.assertTrue(os.path.exists(output_path))

    def test_run_with_result_url_string_txt(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            input_path = os.path.join(temp_dir, "input.jpg")
            with open(input_path, "wb") as f:
                f.write(b"fake")
            output_dir = os.path.join(temp_dir, "out")
            self.engine.submit_async_task = MagicMock(return_value="job-1")
            self.engine.poll_async_task = MagicMock(return_value={
                "data": {"resultUrl": "http://example.com/result.json"}
            })
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.json.return_value = {"layoutParsingResults": [{"markdown": {"text": "Hello"}}]}
            with patch('core.saddle_engine.requests.get', return_value=mock_resp):
                self.engine.run(input_path, output_dir, "Txt")
            output_path = os.path.join(output_dir, "input_converted.txt")
            self.assertTrue(os.path.exists(output_path))

    def test_run_result_url_download_failure_fallback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            input_path = os.path.join(temp_dir, "input.jpg")
            with open(input_path, "wb") as f:
                f.write(b"fake")
            output_dir = os.path.join(temp_dir, "out")
            self.engine.submit_async_task = MagicMock(return_value="job-1")
            self.engine.poll_async_task = MagicMock(return_value={
                "data": {
                    "resultUrl": {"jsonUrl": "http://example.com/result.json"},
                    "result": {"layoutParsingResults": [{"markdown": {"text": "Fallback"}}]}
                }
            })
            mock_resp = MagicMock()
            mock_resp.status_code = 500
            with patch('core.saddle_engine.requests.get', return_value=mock_resp):
                self.engine.run(input_path, output_dir, "Txt")
            output_path = os.path.join(output_dir, "input_converted.txt")
            with open(output_path, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("Fallback", content)

    def test_run_result_list_merging(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            input_path = os.path.join(temp_dir, "input.jpg")
            with open(input_path, "wb") as f:
                f.write(b"fake")
            output_dir = os.path.join(temp_dir, "out")
            self.engine.submit_async_task = MagicMock(return_value="job-1")
            self.engine.poll_async_task = MagicMock(return_value={
                "result": [
                    {"layoutParsingResults": [{"markdown": {"text": "A"}}]},
                    {"data": {"layoutParsingResults": [{"markdown": {"text": "B"}}]}},
                    {"result": {"layoutParsingResults": [{"markdown": {"text": "C"}}]}}
                ]
            })
            self.engine.run(input_path, output_dir, "Txt")
            output_path = os.path.join(output_dir, "input_converted.txt")
            with open(output_path, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("A", content)
            self.assertIn("B", content)
            self.assertIn("C", content)

    def test_convert_to_word_markdown_and_html(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.docx")
            html_text = "<div style='text-align:center'>Title</div><table><tr><td colspan='2' align='center'>A</td><td>B</td></tr></table>"
            markdown = "Line 1\n|A|B|\n|---|---|\n|1|2|\n![](http://example.com/img.png)"
            result = {
                "layoutParsingResults": [
                    {"markdown": {"text": markdown}},
                    {"markdown": {"text": html_text}}
                ]
            }
            img = Image.new("RGB", (10, 10), color="white")
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            img_bytes = buf.getvalue()
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.iter_content.return_value = [img_bytes]
            with patch('core.saddle_engine.requests.get', return_value=mock_resp):
                self.engine.convert_to_word(result, output_path)
            self.assertTrue(os.path.exists(output_path))

    def test_convert_to_excel_markdown_and_html(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.xlsx")
            html_text = "<div style='text-align:center'>Title</div><table><tr><td colspan='2' align='center'>A</td><td>B</td></tr></table>"
            markdown = "Line 1\n|A|B|\n|---|---|\n|1|2|"
            result = {
                "layoutParsingResults": [
                    {"markdown": {"text": markdown}},
                    {"markdown": {"text": html_text}}
                ]
            }
            self.engine.convert_to_excel(result, output_path)
            self.assertTrue(os.path.exists(output_path))

    def test_convert_to_excel_skips_invalid_items(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.xlsx")
            result = {"layoutParsingResults": ["bad"]}
            self.engine.convert_to_excel(result, output_path)
            self.assertTrue(os.path.exists(output_path))

    def test_convert_to_txt_fallback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.txt")
            self.engine.convert_to_txt({"a": 1}, output_path)
            with open(output_path, "r", encoding="utf-8") as f:
                data = f.read()
            self.assertIn("{'a': 1}", data)

    def test_convert_to_txt_write_error(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.txt")
            with patch('builtins.open', side_effect=OSError("fail")):
                with self.assertRaises(Exception) as cm:
                    self.engine.convert_to_txt({"layoutParsingResults": []}, output_path)
            self.assertIn("Failed to save TXT", str(cm.exception))

    def test_html_helpers(self):
        html_text = "<div style='text-align:center'>Title</div><table><tr><th colspan='2' align='center'>A</th><td>B</td></tr></table><br/>Tail"
        blocks = self.engine._iter_html_blocks(html_text)
        self.assertTrue(blocks)
        rows, max_cols, col_widths = self.engine._parse_html_excel_rows(html_text)
        self.assertTrue(rows)
        table_rows, max_cols2, weights = self.engine._parse_html_table("<tr><td colspan='2'>X</td><td>Y</td></tr>")
        self.assertEqual(max_cols2, 3)
        self.assertEqual(self.engine._get_colspan("colspan='3'"), 3)
        self.assertEqual(self.engine._get_alignment("text-align:center"), "center")
        self.assertEqual(self.engine._get_alignment("align='center'"), "center")
        self.assertEqual(self.engine._get_alignment(""), "left")
        self.assertEqual(self.engine._calc_col_index_from_row([{"colspan": 2}, {"colspan": 1}], 1), 2)
        self.assertEqual(self.engine._html_to_lines("<p>A</p><div>B</div>"), ["A", "B"])
        self.assertEqual(self.engine._strip_html("<b> X </b>"), "X")

    def test_html_blocks_text_prefix_suffix(self):
        html_text = "Head<div style='text-align:center'>Title</div>Tail"
        blocks = self.engine._iter_html_blocks(html_text)
        self.assertEqual(blocks[0][0], "text")
        self.assertEqual(blocks[-1][0], "text")

    def test_parse_html_excel_rows_text_only(self):
        rows, max_cols, col_widths = self.engine._parse_html_excel_rows("Just text")
        self.assertTrue(rows)
        self.assertEqual(max_cols, 2)
        self.assertTrue(col_widths)

    def test_add_image_to_doc_success_and_failure_extra(self):
        doc = Document()
        img = Image.new("RGB", (10, 10), color="white")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        img_bytes = buf.getvalue()
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.iter_content.return_value = [img_bytes]
        with patch('core.saddle_engine.requests.get', return_value=mock_resp):
            self.engine._add_image_to_doc(doc, "http://example.com/img.png")
        with patch('core.saddle_engine.requests.get', side_effect=Exception("fail")):
            self.engine._add_image_to_doc(doc, "http://example.com/fail.png")
        self.assertIn("Image", doc.paragraphs[-1].text)

    def test_add_table_to_doc(self):
        doc = Document()
        table_lines = ["|A|B|", "|---|---|", "|1|2|", "|3|4|5|"]
        self.engine._add_table_to_doc(doc, table_lines)
        self.assertEqual(len(doc.tables), 1)

    def test_log_without_callback(self):
        self.engine.set_log_callback(None)
        with patch('core.saddle_engine.logger') as mock_logger:
            self.engine.log("hello")
        mock_logger.info.assert_called()

    @patch('core.saddle_engine.time.sleep')
    @patch('core.saddle_engine.requests.post')
    def test_submit_ocr_task_api_error(self, mock_post, mock_sleep):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"code": 1, "msg": "bad"}
        mock_post.return_value = mock_response
        self.engine.retry_max_attempts = 2
        with patch('builtins.open', unittest.mock.mock_open(read_data=b'fake_data')):
            with self.assertRaises(Exception) as cm:
                self.engine.submit_async_task("dummy.jpg")
        self.assertIn("API Error", str(cm.exception))

    @patch('core.saddle_engine.time.sleep')
    @patch('core.saddle_engine.requests.post')
    def test_submit_ocr_task_error_code(self, mock_post, mock_sleep):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"error_code": 2, "error_msg": "nope"}
        mock_post.return_value = mock_response
        self.engine.retry_max_attempts = 2
        with patch('builtins.open', unittest.mock.mock_open(read_data=b'fake_data')):
            with self.assertRaises(Exception) as cm:
                self.engine.submit_async_task("dummy.jpg")
        self.assertIn("API Error", str(cm.exception))

    def test_prepare_upload_file_unknown_mime_guess_type(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            bin_path = os.path.join(temp_dir, "data.bin")
            with open(bin_path, "wb") as f:
                f.write(b"123")
            upload_name, data, mime_type = self.engine._prepare_upload_file(bin_path)
            self.assertEqual(upload_name, "data.bin")
            self.assertEqual(data, b"123")
            self.assertEqual(mime_type, "application/octet-stream")

    @patch('core.saddle_engine.requests.get')
    @patch('core.saddle_engine.time.sleep')
    @patch('core.saddle_engine.time.time', return_value=0)
    def test_poll_ocr_task_http_error_then_success(self, _mock_time, mock_sleep, mock_get):
        bad_resp = MagicMock()
        bad_resp.status_code = 500
        ok_resp = MagicMock()
        ok_resp.status_code = 200
        ok_resp.json.return_value = {"data": {"state": "SUCCESS"}}
        mock_get.side_effect = [bad_resp, ok_resp]
        progress = MagicMock()
        result = self.engine.poll_async_task("job-1", progress_callback=progress)
        self.assertEqual(result["data"]["state"], "SUCCESS")
        self.assertTrue(progress.called)

    def test_run_result_url_jsonl_fallback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            input_path = os.path.join(temp_dir, "input.jpg")
            with open(input_path, "wb") as f:
                f.write(b"fake")
            output_dir = os.path.join(temp_dir, "out")
            self.engine.submit_async_task = MagicMock(return_value="job-1")
            self.engine.poll_async_task = MagicMock(return_value={
                "data": {"resultUrl": {"jsonUrl": "http://example.com/result.jsonl"}}
            })
            lines = [
                json.dumps({"layoutParsingResults": [{"markdown": {"text": "A"}}]}),
                json.dumps({"layoutParsingResults": [{"markdown": {"text": "B"}}]})
            ]
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.text = "\n".join(lines)
            mock_resp.json.side_effect = json.JSONDecodeError("bad", "x", 0)
            with patch('core.saddle_engine.requests.get', return_value=mock_resp):
                self.engine.run(input_path, output_dir, "Txt")
            output_path = os.path.join(output_dir, "input_converted.txt")
            with open(output_path, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("A", content)
            self.assertIn("B", content)

    def test_run_output_dir_already_exists(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            input_path = os.path.join(temp_dir, "input.jpg")
            with open(input_path, "wb") as f:
                f.write(b"fake")
            output_dir = os.path.join(temp_dir, "out")
            os.makedirs(output_dir, exist_ok=True)
            self.engine.submit_async_task = MagicMock(return_value="job-1")
            self.engine.poll_async_task = MagicMock(return_value={
                "result": {"layoutParsingResults": [{"markdown": {"text": "OK"}}]}
            })
            self.engine.run(input_path, output_dir, "Txt")
            output_path = os.path.join(output_dir, "input_converted.txt")
            self.assertTrue(os.path.exists(output_path))

    def test_run_fallback_without_layout_results(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            input_path = os.path.join(temp_dir, "input.jpg")
            with open(input_path, "wb") as f:
                f.write(b"fake")
            output_dir = os.path.join(temp_dir, "out")
            self.engine.submit_async_task = MagicMock(return_value="job-1")
            self.engine.poll_async_task = MagicMock(return_value={"result": {"foo": "bar"}})
            self.engine.run(input_path, output_dir, "Txt")
            output_path = os.path.join(output_dir, "input_converted.txt")
            with open(output_path, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("foo", content)

    def test_convert_to_word_fallback_empty(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.docx")
            self.engine.convert_to_word({}, output_path)
            self.assertTrue(os.path.exists(output_path))

    def test_convert_to_excel_fallback_empty(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.xlsx")
            self.engine.convert_to_excel({}, output_path)
            self.assertTrue(os.path.exists(output_path))

    def test_convert_to_txt_with_layout_results(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.txt")
            result = {"layoutParsingResults": [{"markdown": {"text": "hello"}}]}
            self.engine.convert_to_txt(result, output_path)
            with open(output_path, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("hello", content)

    def test_add_html_to_doc_text_and_title(self):
        doc = Document()
        html_text = "<div style='text-align:center'>Title</div><p>Text</p>"
        self.engine._add_html_to_doc(doc, html_text)
        self.assertTrue(doc.paragraphs)

    def test_add_html_to_doc_table(self):
        doc = Document()
        html_text = "<table><tr><td colspan='2' align='center'>A</td><td>B</td></tr></table>"
        self.engine._add_html_to_doc(doc, html_text)
        self.assertTrue(doc.tables)

    def test_get_colspan_invalid(self):
        self.assertEqual(self.engine._get_colspan("colspan='x'"), 1)

    def test_add_table_to_doc_no_rows(self):
        doc = Document()
        table_lines = ["|---|---|"]
        self.engine._add_table_to_doc(doc, table_lines)
        self.assertEqual(len(doc.tables), 0)

    def test_convert_to_word_skips_invalid_items(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.docx")
            result = {"layoutParsingResults": ["bad", {"markdown": {"text": ""}}]}
            self.engine.convert_to_word(result, output_path)
            self.assertTrue(os.path.exists(output_path))

    def test_enhance_pdf_image_and_prepare_upload_image_pdf_mode(self):
        img = Image.new("RGB", (20, 20), color="white")
        self.engine.min_image_side = 10
        self.engine.max_image_side = 30
        enhanced = self.engine._enhance_pdf_image(img)
        self.assertEqual(enhanced.mode, "L")
        upload_name, data, mime_type = self.engine._prepare_upload_image(img, "sample", pdf_mode=True)
        self.assertTrue(upload_name.endswith(".jpg"))
        self.assertTrue(len(data) > 0)
        self.assertEqual(mime_type, "image/jpeg")

    def test_layout_helpers_and_structure(self):
        line1 = {"label": "text", "content": "Header", "bbox": [10, 5, 200, 20], "order": 0}
        title = {"label": "text", "content": "Report Title", "bbox": [200, 50, 500, 80], "order": 1}
        body1 = {"label": "text", "content": "Line A", "bbox": [40, 120, 200, 140], "order": 2}
        body2 = {"label": "text", "content": "Line B", "bbox": [40, 142, 200, 162], "order": 3}
        table = {"label": "table", "content": ["|A|B|", "|---|---|", "|1|2|"], "bbox": [40, 200, 500, 260], "order": 4}
        entries = [self.engine._build_layout_entry(b) for b in [line1, title, body1, body2, table]]
        lines = self.engine._layout_entries_to_lines(entries, 600)
        self.assertTrue(lines)
        line_items = self.engine._layout_entries_to_line_items(entries, 600)
        median_height = self.engine._median_height(line_items)
        self.assertTrue(median_height > 0)
        header_keys, footer_keys = self.engine._collect_header_footer_keys([{"lines": line_items, "height": 800}])
        blocks = self.engine._layout_entries_to_structured_items(entries, 600, (header_keys, footer_keys), False)
        self.assertTrue(any(b["type"] == "paragraph" for b in blocks))
        self.assertTrue(any(b["type"] == "table" for b in blocks))
        self.assertTrue(any(b["type"] == "title" for b in blocks))

    def test_header_footer_filter_in_txt(self):
        pruned_page = {
            "parsing_res_list": [
                {"block_label": "text", "block_content": "Company Header", "block_bbox": [10, 5, 300, 20], "block_order": 0},
                {"block_label": "text", "block_content": "Body Line 1", "block_bbox": [10, 120, 300, 140], "block_order": 1},
                {"block_label": "text", "block_content": "Company Header", "block_bbox": [10, 5, 300, 20], "block_order": 2},
                {"block_label": "text", "block_content": "Body Line 2", "block_bbox": [10, 160, 300, 180], "block_order": 3}
            ],
            "width": 600
        }
        result = {
            "layoutParsingResults": [
                {"markdown": {"text": ""}, "prunedResult": pruned_page},
                {"markdown": {"text": ""}, "prunedResult": pruned_page}
            ]
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.txt")
            self.engine.convert_to_txt(result, output_path)
            with open(output_path, "r", encoding="utf-8") as f:
                text = f.read()
            self.assertIn("Body Line 1", text)
            self.assertNotIn("Company Header", text)

    def test_add_layout_text_to_doc_fallback(self):
        doc = Document()
        pruned = {
            "parsing_res_list": [
                {"block_label": "title", "block_content": "Title", "block_order": 0},
                {"block_label": "text", "block_content": "Paragraph", "block_order": 1}
            ]
        }
        info = self.engine._add_layout_text_to_doc(doc, pruned, prefer_html_table=False, header_footer_keys=(set(), set()))
        self.assertTrue(info.get("text_set"))
        self.assertTrue(doc.paragraphs)

    def test_table_content_to_lines_variants(self):
        html = "<table><tr><td>A</td><td>B</td></tr></table>"
        lines = self.engine._table_content_to_lines(html)
        self.assertTrue(lines)
        lines2 = self.engine._table_content_to_lines(["a", "b"])
        self.assertEqual(lines2, ["a", "b"])
        lines3 = self.engine._table_content_to_lines("x")
        self.assertEqual(lines3, ["x"])
        self.assertEqual(self.engine._table_content_to_lines(None), [])

    def test_add_html_table_block(self):
        doc = Document()
        html = "<tr><td colspan='2'>A</td><td>B</td></tr>"
        self.engine._add_html_table_block(doc, html)
        self.assertEqual(len(doc.tables), 1)

    def test_bbox_and_merge_helpers(self):
        a = [0, 0, 10, 10]
        b = [5, 5, 15, 15]
        c = [20, 20, 30, 30]
        self.assertTrue(self.engine._bbox_overlap(a, b))
        self.assertFalse(self.engine._bbox_overlap(a, c))
        merged = self.engine._merge_line_texts([{"text": "Hello-"}, {"text": "World"}])
        self.assertEqual(merged, "HelloWorld")

    def test_extract_result_data_variants(self):
        full_result = {"data": {"result": {"layoutParsingResults": [{"markdown": {"text": "A"}}]}}}
        result = self.engine._extract_result_data(full_result)
        self.assertIn("layoutParsingResults", result)
        full_result2 = {"result": [{"layoutParsingResults": [{"markdown": {"text": "B"}}]}]}
        result2 = self.engine._extract_result_data(full_result2)
        self.assertIn("layoutParsingResults", result2)
        full_result3 = {"data": {"resultUrl": "http://example.com/result.json"}}
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"layoutParsingResults": [{"markdown": {"text": "C"}}]}
        with patch('core.saddle_engine.requests.get', return_value=mock_resp):
            result3 = self.engine._extract_result_data(full_result3)
        self.assertIn("layoutParsingResults", result3)

    def test_extract_pdf_native_result_and_render_pages(self):
        try:
            import fitz
        except Exception:
            self.skipTest("pymupdf unavailable")
        with tempfile.TemporaryDirectory() as temp_dir:
            pdf_path = os.path.join(temp_dir, "sample.pdf")
            doc = fitz.open()
            page = doc.new_page()
            page.insert_text((72, 72), "Hello PDF")
            doc.save(pdf_path)
            doc.close()
            self.engine.pdf_text_min_chars = 1
            self.engine.pdf_text_min_avg_chars = 1
            result = self.engine._extract_pdf_native_result(pdf_path)
            self.assertIn("layoutParsingResults", result)
            pages = self.engine._render_pdf_pages(pdf_path)
            self.assertTrue(pages)

    def test_ocr_pdf_pages_with_mocked_api(self):
        img = Image.new("RGB", (40, 40), color="white")
        self.engine._render_pdf_pages = MagicMock(return_value=[img, img])
        self.engine._submit_async_task_bytes = MagicMock(side_effect=["job-1", "job-2"])
        page_result = {"layoutParsingResults": [{"markdown": {"text": "OK"}}]}
        self.engine.poll_async_task = MagicMock(return_value={"result": page_result})
        self.engine._extract_result_data = MagicMock(return_value=page_result)
        result = self.engine._ocr_pdf_pages("dummy.pdf", progress_callback=MagicMock())
        self.assertEqual(len(result["layoutParsingResults"]), 2)

    def test_prepare_upload_file_image_open_fail_and_is_pdf(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = os.path.join(temp_dir, "file.bin")
            with open(path, "wb") as f:
                f.write(b"abc")
            with patch('core.saddle_engine.Image.open', side_effect=Exception("fail")):
                name, data, mime = self.engine._prepare_upload_file(path)
            self.assertEqual(name, "file.bin")
            self.assertEqual(data, b"abc")
            self.assertTrue(self.engine._is_pdf("x.pdf"))
            self.assertFalse(self.engine._is_pdf("x.jpg"))

    @patch('core.saddle_engine.requests.post')
    @patch('core.saddle_engine.time.sleep')
    def test_submit_async_task_bytes_retry_then_success(self, mock_sleep, mock_post):
        bad_resp = MagicMock()
        bad_resp.status_code = 500
        bad_resp.text = "server"
        ok_resp = MagicMock()
        ok_resp.status_code = 200
        ok_resp.json.return_value = {"code": 0, "data": {"jobId": "j1"}}
        mock_post.side_effect = [bad_resp, ok_resp]
        job_id = self.engine._submit_async_task_bytes("a.jpg", b"1", "image/jpeg")
        self.assertEqual(job_id, "j1")
        self.assertTrue(mock_sleep.called)

    @patch('core.saddle_engine.requests.get')
    @patch('core.saddle_engine.time.sleep')
    def test_poll_ocr_task_http_errors_exceed_limit(self, mock_sleep, mock_get):
        bad_resp = MagicMock()
        bad_resp.status_code = 500
        mock_get.return_value = bad_resp
        self.engine.poll_error_limit = 2
        with self.assertRaises(Exception):
            self.engine.poll_async_task("job-1")

    @patch('core.saddle_engine.requests.get')
    @patch('core.saddle_engine.time.sleep')
    def test_poll_ocr_task_exception_retries(self, mock_sleep, mock_get):
        mock_get.side_effect = Exception("boom")
        self.engine.poll_error_limit = 2
        with self.assertRaises(Exception):
            self.engine.poll_async_task("job-1")

    def test_run_pdf_native_result(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            input_path = os.path.join(temp_dir, "sample.pdf")
            with open(input_path, "wb") as f:
                f.write(b"%PDF-1.4")
            output_dir = os.path.join(temp_dir, "out")
            result = {"layoutParsingResults": [{"markdown": {"text": "Hello"}}]}
            self.engine._extract_pdf_native_result = MagicMock(return_value=result)
            self.engine.run(input_path, output_dir, "Txt")
            output_path = os.path.join(output_dir, "sample_converted.txt")
            self.assertTrue(os.path.exists(output_path))

    def test_run_pdf_triggers_ocr_on_low_coverage(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            input_path = os.path.join(temp_dir, "sample.pdf")
            with open(input_path, "wb") as f:
                f.write(b"%PDF-1.4")
            output_dir = os.path.join(temp_dir, "out")
            native = {
                "layoutParsingResults": [
                    {
                        "markdown": {"text": "Hello"},
                        "prunedResult": {
                            "parsing_res_list": [{"block_bbox": [0, 0, 10, 100]}],
                            "width": 100,
                            "height": 1000
                        }
                    }
                ]
            }
            ocr = {"layoutParsingResults": [{"markdown": {"text": "OCR"}}]}
            self.engine._extract_pdf_native_result = MagicMock(return_value=native)
            self.engine._ocr_pdf_pages = MagicMock(return_value=ocr)
            self.engine.run(input_path, output_dir, "Txt")
            self.assertTrue(self.engine._ocr_pdf_pages.called)

    def test_convert_to_txt_html_only(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.txt")
            html = "<div>Text</div><table><tr><td>A</td></tr></table>"
            result = {"layoutParsingResults": [{"markdown": {"text": html}}]}
            self.engine.convert_to_txt(result, output_path)
            with open(output_path, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("Text", content)

    def test_convert_to_word_with_pruned_html(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.docx")
            html = "<table><tr><td>A</td><td>B</td></tr></table>"
            pruned = {
                "parsing_res_list": [
                    {"block_label": "text", "block_content": "Line", "block_bbox": [10, 100, 200, 120], "block_order": 0}
                ],
                "width": 600
            }
            result = {"layoutParsingResults": [{"markdown": {"text": html}, "prunedResult": pruned}]}
            self.engine.convert_to_word(result, output_path)
            self.assertTrue(os.path.exists(output_path))

    def test_add_table_block_to_doc_html(self):
        doc = Document()
        html = "<table><tr><td>A</td></tr></table>"
        self.engine._add_table_block_to_doc(doc, html)
        self.assertTrue(doc.tables)

    def test_saddle_engine_coverage_exercise(self):
        self.engine.set_runtime_config("http://api", "token", "model")
        self.assertEqual(self.engine._get_api_url(), "http://api")
        self.assertEqual(self.engine._get_api_token(), "token")
        self.assertEqual(self.engine._get_model_name(), "model")
        img = Image.new("RGBA", (5, 5), color=(255, 0, 0, 128))
        self.engine.min_image_side = 20
        self.engine.max_image_side = 10

        class DummyBuffer:
            call_count = 0
            def __init__(self):
                DummyBuffer.call_count += 1
                self._idx = DummyBuffer.call_count
                self._data = b""
            def write(self, b):
                self._data += b
                return len(b)
            def getvalue(self):
                if self._idx == 1:
                    return b"x" * (10 * 1024 * 1024)
                return b"x" * 1024

        with patch('core.saddle_engine.io.BytesIO', DummyBuffer):
            self.engine._prepare_upload_image(img, "base", pdf_mode=False)

        with tempfile.TemporaryDirectory() as temp_dir:
            img_path = os.path.join(temp_dir, "img.png")
            img.save(img_path, format="PNG")
            self.engine._prepare_upload_file(img_path)

        bad_resp = MagicMock()
        bad_resp.status_code = 429
        bad_resp.text = "retry"
        ok_resp = MagicMock()
        ok_resp.status_code = 200
        ok_resp.json.return_value = {"code": 0, "data": {"jobId": "jid"}}
        with patch('core.saddle_engine.requests.post', side_effect=[bad_resp, ok_resp]):
            with patch('core.saddle_engine.time.sleep'):
                job_id = self.engine._submit_async_task_bytes("a.jpg", b"1", "image/jpeg")
        self.assertEqual(job_id, "jid")

        with patch.object(self.engine, "_prepare_upload_file", return_value=("a.jpg", b"1", "image/jpeg")):
            with patch.object(self.engine, "_submit_async_task_bytes", return_value="jid2"):
                self.assertEqual(self.engine.submit_async_task("x.jpg"), "jid2")

        resp_bad = MagicMock()
        resp_bad.status_code = 404
        resp_bad.text = "no"
        resp_bad.json.return_value = {}
        resp_ok = MagicMock()
        resp_ok.status_code = 200
        resp_ok.json.return_value = {"data": {"state": "SUCCESS"}}
        with patch('core.saddle_engine.requests.get', side_effect=[resp_bad, resp_ok]):
            with patch('core.saddle_engine.time.sleep'):
                with patch('core.saddle_engine.time.time', side_effect=[0, 0, 0, 0, 0, 0]):
                    result = self.engine.poll_async_task("job-1")
        self.assertEqual(result["data"]["state"], "SUCCESS")

        jsonl_resp = MagicMock()
        jsonl_resp.status_code = 200
        jsonl_resp.text = "\n".join([
            json.dumps({"layoutParsingResults": [{"markdown": {"text": "A"}}]}),
            json.dumps({"layoutParsingResults": [{"markdown": {"text": "B"}}]})
        ])
        jsonl_resp.json.side_effect = json.JSONDecodeError("bad", "x", 0)
        with patch('core.saddle_engine.requests.get', return_value=jsonl_resp):
            result_data = self.engine._extract_result_data({"data": {"resultUrl": {"jsonUrl": "http://x"}}})
        self.assertIn("layoutParsingResults", result_data)

        try:
            import fitz
        except Exception:
            fitz = None
        if fitz:
            with tempfile.TemporaryDirectory() as temp_dir:
                pdf_path = os.path.join(temp_dir, "min.pdf")
                doc = fitz.open()
                page = doc.new_page()
                page.insert_text((72, 72), "x")
                doc.save(pdf_path)
                doc.close()
                self.engine.pdf_text_min_chars = 1000
                self.engine.pdf_text_min_avg_chars = 1000
                self.assertIsNone(self.engine._extract_pdf_native_result(pdf_path))

        pages = self.engine._render_pdf_pages("missing.pdf")
        self.assertEqual(pages, [])

        self.engine._render_pdf_pages = MagicMock(return_value=[])
        with self.assertRaises(Exception):
            self.engine._ocr_pdf_pages("missing.pdf")

        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.docx")
            img2 = Image.new("RGB", (10, 10), color="white")
            buf = io.BytesIO()
            img2.save(buf, format="PNG")
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.iter_content.return_value = [buf.getvalue()]
            markdown = "![](http://x)\n|A|B|\n|---|---|\n|1|2|\nLine"
            result = {"layoutParsingResults": [{"markdown": {"text": markdown}}]}
            with patch('core.saddle_engine.requests.get', return_value=mock_resp):
                self.engine.convert_to_word(result, output_path)
            self.assertTrue(os.path.exists(output_path))

        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.xlsx")
            result = {"layoutParsingResults": [{"markdown": {"text": "A\n|A|B|\n|---|---|\n|1|2|"}}]}
            self.engine.convert_to_excel(result, output_path)
            self.assertTrue(os.path.exists(output_path))

        doc = Document()
        entries = [self.engine._build_layout_entry({"label": "text", "content": "A", "bbox": [0, 0, 10, 10], "order": 0})]
        self.engine._add_text_line_to_doc(doc, entries, 10, text_set=set())
        self.engine._add_paragraph_to_doc(doc, "P")
        self.engine._add_title_to_doc(doc, "T")

        self.assertEqual(self.engine._html_table_to_markdown_lines(""), [])
        rows, cols, weights = self.engine._parse_html_table("<tr><td rowspan='2'>A</td><td>B</td></tr><tr><td>C</td></tr>")
        self.assertTrue(rows)

    def test_convert_to_txt_with_pruned_headers_and_tables(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.txt")
            page1 = {
                "markdown": {"text": ""},
                "prunedResult": {
                    "parsing_res_list": [
                        {"block_label": "text", "block_content": "Header", "block_bbox": [0, 0, 100, 10], "block_order": 0},
                        {"block_label": "title", "block_content": "主标题", "block_bbox": [10, 30, 180, 46], "block_order": 1},
                        {"block_label": "text", "block_content": ["正文", "一"], "block_bbox": [10, 60, 180, 75], "block_order": 2},
                        {"block_label": "text", "block_content": "内容二", "block_bbox": [10, 80, 180, 95], "block_order": 3},
                        {"block_label": "table", "block_content": "<table><tr><td>A</td></tr></table>", "block_bbox": [10, 100, 180, 140], "block_order": 4},
                        {"block_label": "text", "block_content": "Footer", "block_bbox": [0, 190, 100, 200], "block_order": 5}
                    ],
                    "width": 200
                }
            }
            page2 = {
                "markdown": {"text": ""},
                "prunedResult": {
                    "parsing_res_list": [
                        {"block_label": "text", "block_content": "Header", "block_bbox": [0, 0, 100, 10], "block_order": 0},
                        {"block_label": "text", "block_content": "正文三", "block_bbox": [10, 60, 180, 75], "block_order": 1},
                        {"block_label": "text", "block_content": "Footer", "block_bbox": [0, 190, 100, 200], "block_order": 2}
                    ],
                    "width": 200
                }
            }
            page3 = {
                "markdown": {"text": "<div style='text-align:center'>标题</div><table><tr><td>X</td></tr></table><p>段落</p>"}
            }
            result = {"layoutParsingResults": [page1, page2, page3]}
            self.engine.convert_to_txt(result, output_path)
            with open(output_path, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("主标题", content)
            self.assertIn("正文", content)
            self.assertIn("内容二", content)
            self.assertIn("| A |", content)
            self.assertIn("段落", content)
            self.assertNotIn("Header", content)
            self.assertNotIn("Footer", content)

    def test_layout_entry_helpers_and_structured_items(self):
        entries = [
            self.engine._build_layout_entry({"label": "text", "content": "A", "bbox": [0, 10, 40, 20], "order": 1, "index": 0}),
            self.engine._build_layout_entry({"label": "text", "content": "B", "bbox": [50, 10, 90, 20], "order": 2, "index": 1}),
            self.engine._build_layout_entry({"label": "text", "content": "C", "bbox": [0, 40, 60, 50], "order": 3, "index": 2}),
            self.engine._build_layout_entry({"label": "table", "content": "T", "bbox": [0, 30, 120, 70], "order": 4, "index": 3})
        ]
        table_entries = [entries[-1]]
        filtered = self.engine._filter_entries_by_tables(entries[:-1], table_entries)
        self.assertTrue(all(e["label"] == "text" for e in filtered))
        line_items = self.engine._layout_entries_to_line_items(filtered, 120)
        median = self.engine._median_height(line_items)
        blocks = self.engine._layout_entries_to_structured_items(filtered, 120, (set(), set()), False)
        self.assertTrue(median > 0)
        self.assertTrue(blocks)
        self.assertTrue(self.engine._bbox_overlap([0, 0, 10, 10], [5, 5, 12, 12]))
        self.assertFalse(self.engine._bbox_overlap([0, 0, 10, 10], [20, 20, 30, 30]))
        lines = self.engine._layout_entries_to_lines(filtered, 120)
        self.assertTrue(lines)

    def test_html_helpers_and_excel_parsing(self):
        html_text = "<div style='text-align:center'>题目</div>正文<table><tr><td align='center'>A</td><td colspan='2'>B</td></tr><tr><td rowspan='2'>C</td><td>D</td><td>E</td></tr><tr><td>F</td><td>G</td></tr></table>"
        blocks = self.engine._iter_html_blocks(html_text)
        self.assertTrue(blocks)
        lines = self.engine._html_to_lines("<p>一</p><p>二</p>")
        self.assertEqual(lines, ["一", "二"])
        rows, max_cols, col_widths = self.engine._parse_html_excel_rows(html_text)
        self.assertTrue(rows)
        self.assertTrue(max_cols >= 2)
        self.assertTrue(col_widths)
        md_lines = self.engine._html_table_to_markdown_lines("<tr><td>A</td><td>B</td></tr>")
        self.assertTrue(md_lines)
        rows2, cols2, weights = self.engine._parse_html_table("<tr><td colspan='2'>X</td></tr>")
        self.assertTrue(rows2)
        self.assertEqual(cols2, 2)
        self.assertEqual(self.engine._get_colspan("colspan='3'"), 3)
        self.assertEqual(self.engine._get_rowspan("rowspan='2'"), 2)
        self.assertEqual(self.engine._get_alignment("text-align:center"), "center")
        self.assertEqual(self.engine._get_alignment(""), "left")
        self.assertEqual(self.engine._calc_col_index_from_row([{"colspan": 2}, {"colspan": 3}], 1), 2)

    def test_add_html_and_table_helpers(self):
        doc = Document()
        html_text = "<div style='text-align:center'>标题</div><table><tr><td>A</td></tr></table><p>段落</p>"
        self.engine._add_html_to_doc(doc, html_text)
        self.engine._add_html_tables_to_doc(doc, html_text)
        self.assertTrue(doc.paragraphs)
        self.assertTrue(doc.tables)
        lines = self.engine._table_content_to_lines("<table><tr><td>A</td></tr></table>")
        self.assertTrue(lines)
        lines2 = self.engine._table_content_to_lines(["A", "B"])
        self.assertEqual(lines2, ["A", "B"])
        lines3 = self.engine._table_content_to_lines("  ")
        self.assertEqual(lines3, [])

    def test_convert_to_word_and_excel_fallbacks(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            word_path = os.path.join(temp_dir, "fallback.docx")
            excel_path = os.path.join(temp_dir, "fallback.xlsx")
            self.engine.convert_to_word({"layoutParsingResults": []}, word_path)
            self.engine.convert_to_excel({"layoutParsingResults": []}, excel_path)
            self.assertTrue(os.path.exists(word_path))
            self.assertTrue(os.path.exists(excel_path))

    def test_add_image_to_doc_success_and_failure(self):
        doc = Document()
        img = Image.new("RGB", (10, 10), color="white")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        img_bytes = buf.getvalue()
        ok_resp = MagicMock()
        ok_resp.status_code = 200
        ok_resp.iter_content.return_value = [img_bytes]
        with patch('core.saddle_engine.requests.get', return_value=ok_resp):
            self.engine._add_image_to_doc(doc, "http://example.com/a.png")
        with patch('core.saddle_engine.requests.get', side_effect=Exception("fail")):
            self.engine._add_image_to_doc(doc, "http://example.com/b.png")
        texts = [p.text for p in doc.paragraphs if p.text]
        self.assertTrue(any("Image" in t for t in texts))

    def test_submit_async_task_failure_paths(self):
        self.engine.retry_max_attempts = 2
        bad_resp = MagicMock()
        bad_resp.status_code = 500
        bad_resp.text = "err"
        with patch('core.saddle_engine.requests.post', return_value=bad_resp):
            with patch('core.saddle_engine.time.sleep'):
                with self.assertRaises(Exception):
                    self.engine._submit_async_task_bytes("a.jpg", b"1", "image/jpeg")
        resp = MagicMock()
        resp.status_code = 400
        resp.text = "bad"
        with patch('core.saddle_engine.requests.post', return_value=resp):
            with patch('core.saddle_engine.time.sleep'):
                with self.assertRaises(Exception):
                    self.engine._submit_async_task_bytes("a.jpg", b"1", "image/jpeg")
        with patch.object(self.engine, "_prepare_upload_file", side_effect=Exception("boom")):
            with self.assertRaises(Exception):
                self.engine.submit_async_task("x.jpg")

    def test_poll_async_task_unknown_and_timeout(self):
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {"data": {"state": "WEIRD"}}
        self.engine.poll_timeout_seconds = 1
        self.engine.poll_interval_seconds = 0
        times = iter([0, 0, 0, 0, 2, 2, 2])
        def fake_time():
            try:
                return next(times)
            except StopIteration:
                return 2
        with patch('core.saddle_engine.requests.get', return_value=resp):
            with patch('core.saddle_engine.time.sleep'):
                with patch('core.saddle_engine.time.time', side_effect=fake_time):
                    with self.assertRaises(Exception):
                        self.engine.poll_async_task("job-1")

    def test_poll_async_task_success_progress(self):
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {"data": {"state": "SUCCESS"}}
        calls = []
        with patch('core.saddle_engine.requests.get', return_value=resp):
            result = self.engine.poll_async_task("job-1", progress_callback=lambda p: calls.append(p))
        self.assertEqual(result["data"]["state"], "SUCCESS")
        self.assertIn(100, calls)

    def test_run_non_pdf_formats(self):
        result = {"layoutParsingResults": [{"markdown": {"text": "Line"}}]}
        with tempfile.TemporaryDirectory() as temp_dir:
            input_path = os.path.join(temp_dir, "a.jpg")
            with open(input_path, "wb") as f:
                f.write(b"x")
            with patch.object(self.engine, "submit_async_task", return_value="jid"):
                with patch.object(self.engine, "poll_async_task", return_value={"data": {"result": result}}):
                    with patch.object(self.engine, "_extract_result_data", return_value=result):
                        self.engine.run(input_path, temp_dir, "Word")
                        self.engine.run(input_path, temp_dir, "Excel")
                        self.engine.run(input_path, temp_dir, "Txt")
            self.assertTrue(os.path.exists(os.path.join(temp_dir, "a.docx")))
            self.assertTrue(os.path.exists(os.path.join(temp_dir, "a.xlsx")))
            self.assertTrue(os.path.exists(os.path.join(temp_dir, "a_converted.txt")))

    def test_extract_result_data_more_variants(self):
        json_resp = MagicMock()
        json_resp.status_code = 200
        json_resp.json.return_value = {"layoutParsingResults": [{"markdown": {"text": "OK"}}]}
        with patch('core.saddle_engine.requests.get', return_value=json_resp):
            full = {"data": {"resultUrl": {"jsonUrl": " `http://x` "}}}
            result = self.engine._extract_result_data(full)
        self.assertIn("layoutParsingResults", result)
        bad_resp = MagicMock()
        bad_resp.status_code = 404
        bad_resp.text = "nope"
        with patch('core.saddle_engine.requests.get', return_value=bad_resp):
            full = {"data": {"resultUrl": {"jsonUrl": "http://x"}}}
            result2 = self.engine._extract_result_data(full)
        self.assertIn("layoutParsingResults", result2)
        merged = self.engine._extract_result_data([
            {"layoutParsingResults": [{"markdown": {"text": "A"}}]},
            {"data": {"layoutParsingResults": [{"markdown": {"text": "B"}}]}},
            {"result": {"layoutParsingResults": [{"markdown": {"text": "C"}}]}}
        ])
        self.assertEqual(len(merged["layoutParsingResults"]), 3)

    def test_extract_pdf_native_result_with_mock_fitz(self):
        class FakePage:
            rect = type("R", (), {"width": 200})()
            def get_text(self, mode):
                return [
                    [1, 2, 3, 4],
                    [0, 0, 10, 10, ""],
                    [0, 0, 10, 10, "Hi"]
                ]
        class FakeDoc:
            def __len__(self):
                return 1
            def load_page(self, _idx):
                return FakePage()
            def close(self):
                return None
        class FakeFitz:
            def open(self, _path):
                return FakeDoc()
        with patch.dict("sys.modules", {"fitz": FakeFitz()}):
            self.engine.pdf_text_min_chars = 1
            self.engine.pdf_text_min_avg_chars = 1
            result = self.engine._extract_pdf_native_result("x.pdf")
            self.assertIn("layoutParsingResults", result)
            self.engine.pdf_text_min_chars = 1000
            self.engine.pdf_text_min_avg_chars = 1000
            self.assertIsNone(self.engine._extract_pdf_native_result("x.pdf"))

    def test_extract_pdf_native_result_import_fail(self):
        original_import = __import__
        def fake_import(name, *args, **kwargs):
            if name == "fitz":
                raise ImportError("no")
            return original_import(name, *args, **kwargs)
        with patch('builtins.__import__', side_effect=fake_import):
            self.assertIsNone(self.engine._extract_pdf_native_result("x.pdf"))

    def test_render_pdf_pages_open_fail(self):
        class FakeFitz:
            def open(self, _path):
                raise Exception("bad")
        with patch.dict("sys.modules", {"fitz": FakeFitz()}):
            pages = self.engine._render_pdf_pages("x.pdf")
        self.assertEqual(pages, [])

    def test_ocr_pdf_pages_progress(self):
        img = Image.new("RGB", (10, 10), color="white")
        self.engine._render_pdf_pages = MagicMock(return_value=[img, img])
        self.engine._submit_async_task_bytes = MagicMock(return_value="jid")
        self.engine.poll_async_task = MagicMock(return_value={"result": {"layoutParsingResults": [{"markdown": {"text": "X"}}]}})
        self.engine._extract_result_data = MagicMock(return_value={"layoutParsingResults": [{"markdown": {"text": "X"}}]})
        calls = []
        result = self.engine._ocr_pdf_pages("x.pdf", progress_callback=lambda p: calls.append(p))
        self.assertEqual(len(result["layoutParsingResults"]), 2)
        self.assertTrue(calls)

    def test_add_text_line_to_doc_dedup_and_empty(self):
        doc = Document()
        entries = [
            self.engine._build_layout_entry({"label": "text", "content": "A", "bbox": [0, 0, 10, 10], "order": 1, "index": 0})
        ]
        text_set = set()
        line = self.engine._add_text_line_to_doc(doc, entries, 5, text_set=text_set)
        self.assertTrue(line)
        line2 = self.engine._add_text_line_to_doc(doc, entries, 5, text_set=text_set)
        self.assertEqual(line2, "")
        self.assertEqual(self.engine._add_text_line_to_doc(doc, [], 5, text_set=set()), "")

    def test_parse_html_table_edge_cases(self):
        self.assertEqual(self.engine._get_colspan("colspan='x'"), 1)
        self.assertEqual(self.engine._get_rowspan("rowspan='x'"), 1)
        empty = self.engine._html_table_to_markdown_lines("")
        self.assertEqual(empty, [])
        rows, cols, weights = self.engine._parse_html_table("<tr><td rowspan='2'>A</td><td>B</td></tr><tr><td>C</td></tr>")
        self.assertTrue(rows)
        self.assertEqual(cols, 2)
        lines = self.engine._table_content_to_lines("<div>Only</div>")
        self.assertEqual(lines, ["Only"])

    def test_prepare_upload_file_unknown_mime(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = os.path.join(temp_dir, "file")
            with open(path, "wb") as f:
                f.write(b"abc")
            with patch('core.saddle_engine.mimetypes.guess_type', return_value=(None, None)):
                name, data, mime = self.engine._prepare_upload_file(path)
            self.assertEqual(name, "file")
            self.assertEqual(data, b"abc")
            self.assertEqual(mime, "application/octet-stream")

    def test_submit_async_task_success_path(self):
        with patch.object(self.engine, "_prepare_upload_file", return_value=("a.jpg", b"1", "image/jpeg")):
            with patch.object(self.engine, "_submit_async_task_bytes", return_value="jid"):
                job_id = self.engine.submit_async_task("a.jpg")
        self.assertEqual(job_id, "jid")

    def test_submit_async_task_bytes_api_error_and_missing_job(self):
        bad_resp = MagicMock()
        bad_resp.status_code = 200
        bad_resp.json.return_value = {"code": 1, "error_code": 1, "msg": "bad"}
        ok_resp = MagicMock()
        ok_resp.status_code = 200
        ok_resp.json.return_value = {"code": 0, "data": {}}
        self.engine.retry_max_attempts = 1
        with patch('core.saddle_engine.requests.post', return_value=bad_resp):
            with self.assertRaises(Exception):
                self.engine._submit_async_task_bytes("a.jpg", b"1", "image/jpeg")
        with patch('core.saddle_engine.requests.post', return_value=ok_resp):
            with self.assertRaises(Exception):
                self.engine._submit_async_task_bytes("a.jpg", b"1", "image/jpeg")

    def test_poll_async_task_http_paths(self):
        resp_500 = MagicMock()
        resp_500.status_code = 500
        resp_500.text = "e"
        resp_404 = MagicMock()
        resp_404.status_code = 404
        resp_404.text = "e2"
        resp_ok = MagicMock()
        resp_ok.status_code = 200
        resp_ok.json.return_value = {"data": {"state": "SUCCESS"}}
        self.engine.poll_error_limit = 5
        times = iter([0, 0, 0, 0, 0, 0, 0, 0])
        def fake_time():
            try:
                return next(times)
            except StopIteration:
                return 0
        with patch('core.saddle_engine.requests.get', side_effect=[resp_500, resp_404, resp_ok]):
            with patch('core.saddle_engine.time.sleep'):
                with patch('core.saddle_engine.time.time', side_effect=fake_time):
                    result = self.engine.poll_async_task("job-1")
        self.assertEqual(result["data"]["state"], "SUCCESS")

    def test_extract_result_data_warning_exception(self):
        def raise_get(*_args, **_kwargs):
            raise Exception("no")
        full = {"data": {"resultUrl": {"jsonUrl": "http://x"}, "result": {"layoutParsingResults": [{"markdown": {"text": "A"}}]}}}
        with patch('core.saddle_engine.requests.get', side_effect=raise_get):
            result = self.engine._extract_result_data(full)
        self.assertIn("layoutParsingResults", result)

    def test_title_and_merge_helpers(self):
        line = {"text": "A" * 70, "h": 10, "x1": 0, "x2": 100}
        self.assertFalse(self.engine._is_title_line(line, 10, 200))
        line2 = {"text": "标题", "h": 20, "x1": 40, "x2": 60}
        self.assertTrue(self.engine._is_title_line(line2, 10, 100))
        merged = self.engine._merge_line_texts([{"text": "A-"}, {"text": "B"}])
        self.assertEqual(merged, "AB")
        merged2 = self.engine._merge_line_texts([{"text": "中"}, {"text": "文"}])
        self.assertEqual(merged2, "中文")

    def test_collect_header_footer_keys_empty(self):
        header, footer = self.engine._collect_header_footer_keys([{"lines": [], "height": 0}, {}])
        self.assertEqual(header, set())
        self.assertEqual(footer, set())

    def test_add_table_block_list_and_empty_html_table(self):
        doc = Document()
        self.engine._add_table_block_to_doc(doc, ["A|B", "---|---", "1|2"])
        self.engine._add_html_table_block(doc, "")
        self.assertTrue(doc.tables)

    def test_submit_async_task_full_flow_with_image(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            img_path = os.path.join(temp_dir, "img.png")
            img = Image.new("RGBA", (200, 100), color=(255, 0, 0, 128))
            img.save(img_path, format="PNG")
            self.engine.max_image_side = 50
            self.engine.min_image_side = 20
            class DummyBuffer:
                call_count = 0
                def __init__(self):
                    DummyBuffer.call_count += 1
                    self._idx = DummyBuffer.call_count
                    self._data = b""
                def write(self, b):
                    self._data += b
                    return len(b)
                def getvalue(self):
                    if self._idx == 1:
                        return b"x" * (10 * 1024 * 1024)
                    return b"x" * 1024
            ok_resp = MagicMock()
            ok_resp.status_code = 200
            ok_resp.json.return_value = {"code": 0, "data": {"jobId": "jid"}}
            with patch('core.saddle_engine.io.BytesIO', DummyBuffer):
                with patch('core.saddle_engine.requests.post', return_value=ok_resp):
                    job_id = self.engine.submit_async_task(img_path)
            self.assertEqual(job_id, "jid")

    def test_poll_async_task_processing_state(self):
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {"data": {"state": "PROCESSING"}}
        self.engine.poll_timeout_seconds = 1
        self.engine.poll_interval_seconds = 0
        times = iter([0, 0, 0, 2, 2, 2])
        def fake_time():
            try:
                return next(times)
            except StopIteration:
                return 2
        with patch('core.saddle_engine.requests.get', return_value=resp):
            with patch('core.saddle_engine.time.sleep'):
                with patch('core.saddle_engine.time.time', side_effect=fake_time):
                    with self.assertRaises(Exception):
                        self.engine.poll_async_task("job-1")

    def test_run_pdf_ocr_fallback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            pdf_path = os.path.join(temp_dir, "a.pdf")
            with open(pdf_path, "wb") as f:
                f.write(b"%PDF-1.4")
            result = {"layoutParsingResults": [{"markdown": {"text": "Line"}}]}
            with patch.object(self.engine, "_extract_pdf_native_result", return_value=None):
                with patch.object(self.engine, "_ocr_pdf_pages", return_value=result):
                    self.engine.run(pdf_path, temp_dir, "Txt")
            self.assertTrue(os.path.exists(os.path.join(temp_dir, "a_converted.txt")))

    def test_extract_result_data_jsonl_path(self):
        jsonl_resp = MagicMock()
        jsonl_resp.status_code = 200
        jsonl_resp.text = "\n".join([
            json.dumps({"layoutParsingResults": [{"markdown": {"text": "A"}}]}),
            json.dumps({"layoutParsingResults": [{"markdown": {"text": "B"}}]})
        ])
        jsonl_resp.json.side_effect = json.JSONDecodeError("bad", "x", 0)
        with patch('core.saddle_engine.requests.get', return_value=jsonl_resp):
            result = self.engine._extract_result_data({"data": {"resultUrl": {"jsonUrl": "http://x"}}})
        self.assertEqual(len(result["layoutParsingResults"]), 2)

    def test_add_layout_text_to_doc_branches(self):
        doc = Document()
        pruned = {
            "parsing_res_list": [
                {"block_label": "title", "block_content": "标题", "block_bbox": [0, 0, 100, 20], "block_order": 0},
                {"block_label": "text", "block_content": "正文", "block_bbox": [0, 30, 100, 45], "block_order": 1},
                {"block_label": "table", "block_content": "<table><tr><td>A</td></tr></table>", "block_bbox": [0, 60, 100, 90], "block_order": 2},
                {"block_label": "table", "block_content": "X", "block_order": 3}
            ],
            "width": 120
        }
        info = self.engine._add_layout_text_to_doc(doc, pruned, prefer_html_table=True, header_footer_keys=(set(), set()))
        self.assertTrue(info["has_table"])

    def test_convert_to_word_pruned_plain_markdown(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.docx")
            pruned = {
                "parsing_res_list": [
                    {"block_label": "text", "block_content": "正文", "block_bbox": [0, 30, 100, 45], "block_order": 1}
                ],
                "width": 120
            }
            result = {"layoutParsingResults": [{"markdown": {"text": "正文\n重复"}, "prunedResult": pruned}]}
            self.engine.convert_to_word(result, output_path)
            self.assertTrue(os.path.exists(output_path))

    def test_html_table_markdown_padding_and_table_lines(self):
        html = "<tr><td colspan='2'>A</td><td>B</td></tr>"
        lines = self.engine._html_table_to_markdown_lines(html)
        self.assertTrue(lines)
        none_lines = self.engine._table_content_to_lines(None)
        self.assertEqual(none_lines, [])

    def test_parse_html_table_pending_cells(self):
        html = "<tr><td rowspan='2'>A</td><td>B</td></tr><tr><td>C</td></tr>"
        rows, cols, weights = self.engine._parse_html_table(html)
        self.assertEqual(cols, 2)
        self.assertTrue(rows)

    def test_extract_result_data_json_url_non_200_fallback(self):
        resp = MagicMock()
        resp.status_code = 500
        resp.text = "bad"
        with patch('core.saddle_engine.requests.get', return_value=resp):
            result = self.engine._extract_result_data({
                "data": {
                    "resultUrl": {"jsonUrl": "http://x"},
                    "result": {"layoutParsingResults": [{"markdown": {"text": "fallback"}}]}
                }
            })
        self.assertEqual(result["layoutParsingResults"][0]["markdown"]["text"], "fallback")

    def test_extract_result_data_list_merge_variants(self):
        result = self.engine._extract_result_data([
            {"layoutParsingResults": [{"markdown": {"text": "a"}}]},
            {"data": {"layoutParsingResults": [{"markdown": {"text": "b"}}]}},
            {"result": {"layoutParsingResults": [{"markdown": {"text": "c"}}]}}
        ])
        self.assertEqual(len(result["layoutParsingResults"]), 3)

    def test_extract_pdf_native_result_small_text_returns_none(self):
        class DummyDoc:
            def __init__(self, page):
                self._page = page
            def __len__(self):
                return 1
            def load_page(self, idx):
                return self._page
            def close(self):
                return None
        page = types.SimpleNamespace(
            get_text=lambda mode: [(0, 0, 10, 10, "a")],
            rect=types.SimpleNamespace(width=300)
        )
        doc = DummyDoc(page)
        mock_fitz = types.SimpleNamespace(open=lambda path: doc)
        with patch.dict('sys.modules', {'fitz': mock_fitz}):
            self.engine.pdf_text_min_chars = 10
            self.engine.pdf_text_min_avg_chars = 10
            result = self.engine._extract_pdf_native_result("x.pdf")
        self.assertIsNone(result)

    def test_prepare_upload_image_pdf_mode_resize(self):
        img = Image.new("RGBA", (5, 5), color=(255, 0, 0, 128))
        self.engine.min_image_side = 20
        self.engine.max_image_side = 10
        name, data, mime = self.engine._prepare_upload_image(img, "base", pdf_mode=True)
        self.assertTrue(name.endswith(".jpg"))
        self.assertEqual(mime, "image/jpeg")
        self.assertTrue(data)

    def test_prepare_upload_file_image_success(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            img_path = os.path.join(temp_dir, "img.png")
            img = Image.new("RGB", (10, 10), color=(0, 0, 0))
            img.save(img_path, format="PNG")
            name, data, mime = self.engine._prepare_upload_file(img_path)
        self.assertTrue(name.endswith(".jpg"))
        self.assertEqual(mime, "image/jpeg")
        self.assertTrue(data)

    def test_convert_to_txt_no_parsing_results(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.txt")
            self.engine.convert_to_txt({"foo": "bar"}, output_path)
            with open(output_path, "r", encoding="utf-8") as f:
                content = f.read()
        self.assertIn("foo", content)

    def test_convert_to_word_no_parsing_results(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.docx")
            self.engine.convert_to_word({}, output_path)
            self.assertTrue(os.path.exists(output_path))

    def test_html_helpers_and_blocks(self):
        html_text = "前文<div style='text-align:center'>标题</div><table><tr><td>A</td></tr></table>后文"
        blocks = self.engine._iter_html_blocks(html_text)
        self.assertEqual(blocks[0][0], "text")
        self.assertEqual(blocks[1][0], "title")
        self.assertEqual(blocks[2][0], "table")
        lines = self.engine._html_to_lines("<p>A</p><br>B")
        self.assertEqual(lines, ["A", "B"])
        table_lines = self.engine._html_table_to_markdown_lines("<tr><td colspan='2'>A</td></tr>")
        self.assertTrue(table_lines)

    def test_add_html_to_doc_and_tables(self):
        doc = Document()
        html_text = "<div style='text-align:center'>标题</div><p>正文</p><table><tr><td>A</td></tr></table>"
        self.engine._add_html_to_doc(doc, html_text)
        self.engine._add_html_tables_to_doc(doc, html_text)
        self.assertTrue(doc.paragraphs)
        self.assertTrue(doc.tables)

    def test_table_content_to_lines_html(self):
        html_text = "<div style='text-align:center'>T</div><table><tr><td>A</td></tr></table>"
        lines = self.engine._table_content_to_lines(html_text)
        self.assertTrue(lines)

    def test_add_image_and_table_to_doc(self):
        doc = Document()
        img = Image.new("RGB", (10, 10), color=(255, 0, 0))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        img_bytes = buf.getvalue()
        resp = MagicMock()
        resp.status_code = 200
        resp.iter_content = lambda chunk: [img_bytes]
        with patch('core.saddle_engine.requests.get', return_value=resp):
            self.engine._add_image_to_doc(doc, "http://x")
        self.engine._add_table_to_doc(doc, ["| A | B |", "| - | - |", "| 1 | 2 |"])
        self.assertTrue(doc.tables)

    def test_submit_async_task_bytes_json_exception_retry(self):
        bad_resp = MagicMock()
        bad_resp.status_code = 200
        bad_resp.json.side_effect = ValueError("bad json")
        ok_resp = MagicMock()
        ok_resp.status_code = 200
        ok_resp.json.return_value = {"code": 0, "data": {"jobId": "jid"}}
        self.engine.retry_max_attempts = 2
        with patch('core.saddle_engine.requests.post', side_effect=[bad_resp, ok_resp]):
            with patch('core.saddle_engine.time.sleep'):
                job_id = self.engine._submit_async_task_bytes("a.jpg", b"1", "image/jpeg")
        self.assertEqual(job_id, "jid")

    def test_run_non_pdf_word_format(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            img_path = os.path.join(temp_dir, "img.jpg")
            with open(img_path, "wb") as f:
                f.write(b"data")
            output_dir = os.path.join(temp_dir, "out")
            full_result = {"data": {"result": {"layoutParsingResults": [{"markdown": {"text": "hello"}}]}}}
            with patch.object(self.engine, "submit_async_task", return_value="jid"):
                with patch.object(self.engine, "poll_async_task", return_value=full_result):
                    self.engine.run(img_path, output_dir, "Word")
            output_path = os.path.join(output_dir, "img.docx")
            self.assertTrue(os.path.exists(output_path))

    def test_run_pdf_ocr_fallback_txt(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            pdf_path = os.path.join(temp_dir, "file.pdf")
            with open(pdf_path, "wb") as f:
                f.write(b"%PDF")
            output_dir = os.path.join(temp_dir, "out")
            result = {"layoutParsingResults": [{"markdown": {"text": "line"}}]}
            with patch.object(self.engine, "_extract_pdf_native_result", return_value=None):
                with patch.object(self.engine, "_ocr_pdf_pages", return_value=result):
                    self.engine.run(pdf_path, output_dir, "Txt")
            output_path = os.path.join(output_dir, "file_converted.txt")
            self.assertTrue(os.path.exists(output_path))

    def test_poll_async_task_http_error_then_success(self):
        self.engine.poll_timeout_seconds = 2
        self.engine.poll_interval_seconds = 0
        resp_bad = MagicMock()
        resp_bad.status_code = 500
        resp_bad.text = "err"
        resp_ok = MagicMock()
        resp_ok.status_code = 200
        resp_ok.json.return_value = {"data": {"state": "SUCCESS"}}
        progress = MagicMock()
        with patch('core.saddle_engine.requests.get', side_effect=[resp_bad, resp_ok]):
            with patch('core.saddle_engine.time.sleep'):
                result = self.engine.poll_async_task("jid", progress_callback=progress)
        self.assertIn("data", result)

    def test_poll_async_task_failed_state(self):
        self.engine.poll_timeout_seconds = 2
        self.engine.poll_interval_seconds = 0
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {"data": {"state": "FAILED", "msg": "bad"}}
        with patch('core.saddle_engine.requests.get', return_value=resp):
            with patch('core.saddle_engine.time.sleep'):
                with self.assertRaises(Exception):
                    self.engine.poll_async_task("jid")

    def test_extract_pdf_native_result_open_fail(self):
        class DummyFitz:
            def open(self, path):
                raise Exception("open fail")
        with patch.dict('sys.modules', {'fitz': DummyFitz()}):
            result = self.engine._extract_pdf_native_result("x.pdf")
        self.assertIsNone(result)

    def test_render_pdf_pages_success(self):
        class DummyPix:
            def __init__(self, width, height):
                self.width = width
                self.height = height
                self.samples = b"\x00" * (width * height * 3)
        class DummyPage:
            def get_pixmap(self, matrix=None, alpha=False):
                return DummyPix(10, 10)
        class DummyDoc:
            def __len__(self):
                return 1
            def load_page(self, idx):
                return DummyPage()
            def close(self):
                return None
        mock_fitz = types.SimpleNamespace(open=lambda path: DummyDoc(), Matrix=lambda a, b: None)
        with patch.dict('sys.modules', {'fitz': mock_fitz}):
            pages = self.engine._render_pdf_pages("x.pdf")
        self.assertEqual(len(pages), 1)

    def test_ocr_pdf_pages_empty_raises(self):
        with patch.object(self.engine, "_render_pdf_pages", return_value=[]):
            with self.assertRaises(Exception):
                self.engine._ocr_pdf_pages("x.pdf")

    def test_convert_to_excel_empty_parsing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.xlsx")
            self.engine.convert_to_excel({"layoutParsingResults": []}, output_path)
            self.assertTrue(os.path.exists(output_path))

    def test_convert_to_txt_html_table_blocks(self):
        pruned = {
            "parsing_res_list": [
                {"block_label": "table", "block_content": "<table><tr><td>A</td></tr></table>", "block_bbox": [0, 0, 50, 50], "block_order": 0},
                {"block_label": "text", "block_content": "正文", "block_bbox": [0, 60, 50, 80], "block_order": 1}
            ],
            "width": 100
        }
        result = {"layoutParsingResults": [{"markdown": {"text": "<table><tr><td>A</td></tr></table>"}, "prunedResult": pruned}]}
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.txt")
            self.engine.convert_to_txt(result, output_path)
            with open(output_path, "r", encoding="utf-8") as f:
                content = f.read()
        self.assertIn("| A |", content)

    def test_submit_async_task_and_prepare_upload_file(self):
        with patch.object(self.engine, "_prepare_upload_file", return_value=("x.jpg", b"1", "image/jpeg")):
            with patch.object(self.engine, "_submit_async_task_bytes", return_value="jid"):
                job_id = self.engine.submit_async_task("dummy.jpg")
        self.assertEqual(job_id, "jid")

    def test_submit_async_task_bytes_http_retry(self):
        self.engine.retry_max_attempts = 2
        resp_retry = MagicMock()
        resp_retry.status_code = 429
        resp_retry.text = "retry"
        resp_ok = MagicMock()
        resp_ok.status_code = 200
        resp_ok.json.return_value = {"code": 0, "data": {"jobId": "jid"}}
        with patch('core.saddle_engine.requests.post', side_effect=[resp_retry, resp_ok]):
            with patch('core.saddle_engine.time.sleep'):
                job_id = self.engine._submit_async_task_bytes("a.jpg", b"1", "image/jpeg")
        self.assertEqual(job_id, "jid")

    def test_poll_async_task_http_error_limit(self):
        self.engine.poll_timeout_seconds = 1
        self.engine.poll_interval_seconds = 0
        self.engine.poll_error_limit = 1
        resp_bad = MagicMock()
        resp_bad.status_code = 500
        resp_bad.text = "err"
        with patch('core.saddle_engine.requests.get', return_value=resp_bad):
            with patch('core.saddle_engine.time.sleep'):
                with self.assertRaises(Exception):
                    self.engine.poll_async_task("jid")

    def test_extract_result_data_json_lines(self):
        jsonl_resp = MagicMock()
        jsonl_resp.status_code = 200
        jsonl_resp.json.side_effect = json.JSONDecodeError("bad", "x", 0)
        jsonl_resp.text = '{"layoutParsingResults":[{"markdown":{"text":"a"}}]}\n{"layoutParsingResults":[{"markdown":{"text":"b"}}]}'
        with patch('core.saddle_engine.requests.get', return_value=jsonl_resp):
            result = self.engine._extract_result_data({"data": {"resultUrl": {"jsonUrl": "http://x"}}})
        self.assertEqual(len(result["layoutParsingResults"]), 2)

    def test_extract_result_data_missing_layout_parsing(self):
        result = self.engine._extract_result_data({"data": {"resultUrl": None, "result": None}})
        self.assertIn("layoutParsingResults", result)

    def test_extract_pdf_native_result_success(self):
        page = types.SimpleNamespace(
            get_text=lambda mode: [(0, 0, 10, 10, "A"), (0, 20, 10, 30, "B")],
            rect=types.SimpleNamespace(width=300)
        )
        class DummyDoc:
            def __len__(self):
                return 1
            def load_page(self, idx):
                return page
            def close(self):
                return None
        mock_fitz = types.SimpleNamespace(open=lambda path: DummyDoc())
        with patch.dict('sys.modules', {'fitz': mock_fitz}):
            self.engine.pdf_text_min_chars = 1
            self.engine.pdf_text_min_avg_chars = 1
            result = self.engine._extract_pdf_native_result("x.pdf")
        self.assertIn("layoutParsingResults", result)

    def test_render_pdf_pages_import_error(self):
        with patch.dict('sys.modules', {'fitz': None}):
            pages = self.engine._render_pdf_pages("x.pdf")
        self.assertEqual(pages, [])

    def test_render_pdf_pages_close_error(self):
        class DummyPix:
            def __init__(self, width, height):
                self.width = width
                self.height = height
                self.samples = b"\x00" * (width * height * 3)
        class DummyPage:
            def get_pixmap(self, matrix=None, alpha=False):
                return DummyPix(5, 5)
        class DummyDoc:
            def __len__(self):
                return 1
            def load_page(self, idx):
                return DummyPage()
            def close(self):
                raise Exception("close fail")
        mock_fitz = types.SimpleNamespace(open=lambda path: DummyDoc(), Matrix=lambda a, b: None)
        with patch.dict('sys.modules', {'fitz': mock_fitz}):
            pages = self.engine._render_pdf_pages("x.pdf")
        self.assertEqual(len(pages), 1)

    def test_layout_helpers_and_blocks_extra(self):
        self.engine.set_runtime_config("http://api", "token", "model")
        self.assertTrue(self.engine._is_pdf("a.PDF"))
        self.assertEqual(self.engine._get_model_name(), "model")
        entry = self.engine._build_layout_entry({"label": "text", "content": "A", "bbox": [0, 0, 10, 10], "order": "bad", "index": 0})
        self.assertTrue(entry["has_bbox"])
        layout_entries, fallback_entries = self.engine._extract_layout_entries({
            "parsing_res_list": [
                "bad",
                {"block_label": "text", "block_content": "", "block_bbox": [0, 0, 1, 1], "block_order": 0},
                {"block_label": "text", "block_content": "X", "block_bbox": [0, 0, 10, 10], "block_order": 1}
            ]
        })
        self.assertTrue(layout_entries)
        self.assertFalse(fallback_entries)
        self.assertEqual(self.engine._normalize_block_text(["A", "B"]), "A B")
        self.assertFalse(self.engine._bbox_overlap(None, None))
        self.assertEqual(self.engine._filter_entries_by_tables(layout_entries, []), layout_entries)
        line_items = self.engine._layout_entries_to_line_items(layout_entries, 100)
        self.assertTrue(line_items)
        self.assertEqual(self.engine._median_height([]), 12)
        self.assertFalse(self.engine._is_title_line({"text": "A" * 70, "h": 10, "x1": 0, "x2": 100}, 10, 200))
        merged = self.engine._merge_line_texts([{"text": "A-"}, {"text": "B"}])
        self.assertEqual(merged, "AB")

    def test_layout_structured_items_with_headers(self):
        entries = [
            self.engine._build_layout_entry({"label": "text", "content": "Header", "bbox": [0, 0, 50, 10], "order": 0, "index": 0}),
            self.engine._build_layout_entry({"label": "text", "content": "Body", "bbox": [0, 20, 50, 30], "order": 1, "index": 1}),
            self.engine._build_layout_entry({"label": "table", "content": "| A |", "bbox": [0, 40, 50, 60], "order": 2, "index": 2})
        ]
        blocks = self.engine._layout_entries_to_structured_items(entries, 100, ({"header"}, set()), False)
        self.assertTrue(blocks)

    def test_build_header_footer_keys_empty(self):
        keys = self.engine._build_header_footer_keys([{"prunedResult": {"parsing_res_list": []}}])
        self.assertEqual(keys, (set(), set()))

    def test_add_layout_text_to_doc_empty(self):
        doc = Document()
        info = self.engine._add_layout_text_to_doc(doc, {"parsing_res_list": []})
        self.assertFalse(info["has_table"])

    def test_add_html_table_block_and_table_lines(self):
        doc = Document()
        self.engine._add_html_table_block(doc, "<tr><td colspan='2' align='center'>A</td><td>B</td></tr>")
        self.engine._add_table_to_doc(doc, ["| A | B |", "| - | - |", "| 1 | 2 |"])
        self.assertTrue(doc.tables)

    def test_convert_to_word_pruned_html_text_block(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.docx")
            html_text = "Prefix<div style='text-align:center'>标题</div>Tail<table><tr><td>A</td></tr></table>"
            pruned = {
                "parsing_res_list": [
                    {"block_label": "text", "block_content": "Prefix", "block_bbox": [0, 0, 60, 12], "block_order": 0}
                ],
                "width": 200
            }
            result = {"layoutParsingResults": [{"markdown": {"text": html_text}, "prunedResult": pruned}]}
            self.engine.convert_to_word(result, output_path)
            self.assertTrue(os.path.exists(output_path))

    def test_convert_to_word_pruned_markdown_skips_table_and_image(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.docx")
            markdown = "![](http://x)\n|A|B|\n|---|---|\n|1|2|\nLine"
            pruned = {
                "parsing_res_list": [
                    {"block_label": "text", "block_content": "Line", "block_bbox": [0, 10, 80, 24], "block_order": 0}
                ],
                "width": 120
            }
            result = {"layoutParsingResults": [{"markdown": {"text": markdown}, "prunedResult": pruned}]}
            self.engine.convert_to_word(result, output_path)
            self.assertTrue(os.path.exists(output_path))

    def test_ocr_pdf_pages_progress_callback_invoked(self):
        img = Image.new("RGB", (20, 20), color="white")
        self.engine._render_pdf_pages = MagicMock(return_value=[img])
        self.engine._submit_async_task_bytes = MagicMock(return_value="jid")
        def poll(job_id, progress_callback=None):
            if progress_callback:
                progress_callback(50)
            return {"result": {"layoutParsingResults": [{"markdown": {"text": "X"}}]}}
        self.engine.poll_async_task = MagicMock(side_effect=poll)
        self.engine._extract_result_data = MagicMock(return_value={"layoutParsingResults": [{"markdown": {"text": "X"}}]})
        calls = []
        result = self.engine._ocr_pdf_pages("x.pdf", progress_callback=lambda p: calls.append(p))
        self.assertTrue(result["layoutParsingResults"])
        self.assertIn(90, calls)

    def test_normalize_block_text_and_merge_empty(self):
        self.assertEqual(self.engine._normalize_block_text(None), "")
        self.assertEqual(self.engine._normalize_block_text(["A", "B"]), "A B")
        merged = self.engine._merge_line_texts([{"text": ""}, {"text": "A"}])
        self.assertEqual(merged, "A")

    def test_filter_entries_by_tables_no_bbox(self):
        entries = [
            {"label": "text", "bbox": None},
            {"label": "text", "bbox": [0, 0, 10, 10]}
        ]
        table_entries = [{"label": "table", "bbox": [0, 0, 10, 10]}]
        filtered = self.engine._filter_entries_by_tables(entries, table_entries)
        self.assertEqual(len(filtered), 1)
        self.assertIsNone(filtered[0]["bbox"])

    def test_collect_header_footer_keys_edge_cases(self):
        pages = [
            {"lines": [], "height": 100},
            {"lines": [{"text": "", "y1": 0, "y2": 1, "x1": 0, "x2": 1, "h": 1}], "height": 100},
            {"lines": [{"text": "   ", "y1": 0, "y2": 1, "x1": 0, "x2": 1, "h": 1}], "height": 100},
            {"lines": [{"text": "A" * 81, "y1": 0, "y2": 1, "x1": 0, "x2": 1, "h": 1}], "height": 100},
            {"lines": [{"text": "Head", "y1": 0, "y2": 1, "x1": 0, "x2": 1, "h": 1}], "height": 0}
        ]
        header, footer = self.engine._collect_header_footer_keys(pages)
        self.assertEqual(header, set())
        self.assertEqual(footer, set())

    def test_parse_html_table_pending_and_extend(self):
        html_pending = "<tr><td>A</td><td rowspan='2'>B</td><td>C</td></tr><tr><td>D</td><td>E</td></tr>"
        rows, cols, weights = self.engine._parse_html_table(html_pending)
        self.assertEqual(cols, 3)
        self.assertTrue(rows)
        html_pending_end = "<tr><td>A</td><td>B</td><td rowspan='2'>C</td></tr><tr><td>D</td><td>E</td></tr>"
        rows2, cols2, _ = self.engine._parse_html_table(html_pending_end)
        self.assertEqual(cols2, 3)
        self.assertTrue(rows2)
        html_extend = "<tr><td>A</td><td>B</td><td>C</td></tr><tr><td>Only</td></tr>"
        rows3, cols3, _ = self.engine._parse_html_table(html_extend)
        self.assertEqual(cols3, 3)
        self.assertTrue(rows3)

    def test_add_paragraph_title_empty_and_table_lines_blank(self):
        doc = Document()
        self.engine._add_paragraph_to_doc(doc, "")
        self.engine._add_title_to_doc(doc, "")
        self.engine._add_table_to_doc(doc, ["|||"])
        self.assertEqual(len(doc.tables), 0)

    def test_prepare_upload_image_resizes_and_large_file(self):
        img = Image.new("RGBA", (4000, 2000), color=(255, 0, 0, 128))
        self.engine.max_image_side = 1000
        class DummyBuffer:
            call_count = 0
            def __init__(self):
                DummyBuffer.call_count += 1
                self._idx = DummyBuffer.call_count
                self._data = b""
            def write(self, b):
                self._data += b
                return len(b)
            def getvalue(self):
                if self._idx == 1:
                    return b"x" * (10 * 1024 * 1024)
                return b"x" * 1024
        with patch('core.saddle_engine.io.BytesIO', DummyBuffer):
            upload_name, data, mime_type = self.engine._prepare_upload_image(img, "base", pdf_mode=False)
        self.assertTrue(upload_name.endswith(".jpg"))
        self.assertTrue(len(data) > 0)
        self.assertEqual(mime_type, "image/jpeg")

    @patch('core.saddle_engine.requests.get')
    def test_extract_result_data_jsonl_fallback(self, mock_get):
        resp = MagicMock()
        resp.status_code = 200
        resp.json.side_effect = json.JSONDecodeError("bad", "doc", 0)
        resp.text = "\n".join([
            json.dumps({"layoutParsingResults": [{"markdown": {"text": "A"}}]}),
            json.dumps({"data": {"layoutParsingResults": [{"markdown": {"text": "B"}}]}})
        ])
        mock_get.return_value = resp
        full_result = {"data": {"resultUrl": {"jsonUrl": "http://x"}}}
        result = self.engine._extract_result_data(full_result)
        self.assertEqual(len(result["layoutParsingResults"]), 2)

    def test_convert_to_txt_pruned_layout_and_html(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.txt")
            markdown = "<table><tr><td>A</td></tr></table><div>Line</div>"
            result = {
                "layoutParsingResults": [
                    {
                        "markdown": {"text": markdown},
                        "prunedResult": {
                            "parsing_res_list": [{"block_label": "text", "block_content": "X", "block_bbox": [0, 0, 10, 10]}],
                            "width": 100
                        }
                    }
                ]
            }
            layout_entries = [{"x2": 50}]
            blocks = [{"type": "table", "content": ["|A|"]}, {"type": "text", "text": "Hello"}]
            with patch.object(self.engine, "_build_header_footer_keys", return_value=(set(), set())):
                with patch.object(self.engine, "_extract_layout_entries", return_value=(layout_entries, [{"text": "Fallback"}])):
                    with patch.object(self.engine, "_layout_entries_to_structured_items", return_value=blocks):
                        with patch.object(self.engine, "_table_content_to_lines", return_value=["|A|"]):
                            with patch.object(self.engine, "_html_table_to_markdown_lines", return_value=["|A|"]):
                                with patch.object(self.engine, "_iter_html_blocks", return_value=[("table", "<table></table>")]):
                                    self.engine.convert_to_txt(result, output_path)
            with open(output_path, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("Hello", content)
            self.assertIn("Fallback", content)

    def test_convert_to_txt_html_blocks_fallback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.txt")
            markdown = "<table><tr><td>A</td></tr></table><div>Line</div>"
            result = {"layoutParsingResults": [{"markdown": {"text": markdown}}]}
            with patch.object(self.engine, "_iter_html_blocks", return_value=[("table", "<table></table>"), ("text", "<div>Line</div>")]):
                with patch.object(self.engine, "_html_table_to_markdown_lines", return_value=["|A|"]):
                    with patch.object(self.engine, "_html_to_lines", return_value=["Line"]):
                        self.engine.convert_to_txt(result, output_path)
            with open(output_path, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("Line", content)

    def test_convert_to_word_pruned_html_non_table_text(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.docx")
            markdown = "<div>Line</div>"
            pruned = {"parsing_res_list": [{"block_label": "text", "block_content": "X", "block_bbox": [0, 0, 10, 10], "block_order": 0}], "width": 100}
            result = {"layoutParsingResults": [{"markdown": {"text": markdown}, "prunedResult": pruned}]}
            with patch.object(self.engine, "_add_layout_text_to_doc", return_value={"text_set": set()}):
                with patch.object(self.engine, "_iter_html_blocks", return_value=[("text", "<div>Line</div>")]):
                    with patch.object(self.engine, "_html_to_lines", return_value=["Line"]):
                        self.engine.convert_to_word(result, output_path)
            self.assertTrue(os.path.exists(output_path))

    def test_render_pdf_pages_exception_and_close(self):
        class FakeDoc:
            def __len__(self):
                return 1
            def load_page(self, idx):
                raise Exception("boom")
            def close(self):
                raise Exception("close")
        fake_fitz = types.SimpleNamespace()
        fake_fitz.open = MagicMock(return_value=FakeDoc())
        fake_fitz.Matrix = MagicMock(return_value=MagicMock())
        with patch.dict(sys.modules, {"fitz": fake_fitz}):
            pages = self.engine._render_pdf_pages("x.pdf")
        self.assertEqual(pages, [])

    def test_ocr_pdf_pages_progress_callback_none(self):
        img = Image.new("RGB", (20, 20), color="white")
        self.engine._render_pdf_pages = MagicMock(return_value=[img])
        self.engine._submit_async_task_bytes = MagicMock(return_value="jid")
        def poll(job_id, progress_callback=None):
            if progress_callback:
                progress_callback(50)
            return {"result": {"layoutParsingResults": [{"markdown": {"text": "X"}}]}}
        self.engine.poll_async_task = MagicMock(side_effect=poll)
        self.engine._extract_result_data = MagicMock(return_value={"layoutParsingResults": [{"markdown": {"text": "X"}}]})
        result = self.engine._ocr_pdf_pages("x.pdf", progress_callback=None)
        self.assertTrue(result["layoutParsingResults"])

    def test_add_layout_text_to_doc_table_blocks(self):
        doc = Document()
        pruned = {"parsing_res_list": [{"block_label": "table", "block_content": ["|A|"], "block_bbox": [0, 0, 10, 10], "block_order": 0}], "width": 100}
        with patch.object(self.engine, "_layout_entries_to_structured_items", return_value=[{"type": "table", "content": ["|A|"]}]):
            with patch.object(self.engine, "_add_table_block_to_doc") as add_table:
                info = self.engine._add_layout_text_to_doc(doc, pruned, prefer_html_table=False, header_footer_keys=(set(), set()))
        self.assertTrue(info["has_table"])
        self.assertTrue(add_table.called)

    def test_add_layout_text_to_doc_fallback_table(self):
        doc = Document()
        pruned = {"parsing_res_list": [{"block_label": "table", "block_content": ["|A|"], "block_order": None}], "width": 100}
        with patch.object(self.engine, "_add_table_block_to_doc") as add_table:
            info = self.engine._add_layout_text_to_doc(doc, pruned, prefer_html_table=False, header_footer_keys=(set(), set()))
        self.assertTrue(info["has_table"])
        self.assertTrue(add_table.called)

    def test_layout_entries_to_line_items_empty_and_blank(self):
        with patch.object(self.engine, "_group_layout_entries", return_value=[[], [{"x": 0, "x2": 10, "y": 0, "y1": 0, "y2": 10}]]):
            with patch.object(self.engine, "_build_text_line", return_value=""):
                items = self.engine._layout_entries_to_line_items([{"x": 0, "x2": 10, "y": 0, "y1": 0, "y2": 10}], 100)
        self.assertEqual(items, [])

    def test_merge_line_texts_chinese_spacing(self):
        merged = self.engine._merge_line_texts([{"text": "中"}, {"text": "文"}])
        self.assertEqual(merged, "中文")

    def test_layout_entries_to_line_items_empty(self):
        items = self.engine._layout_entries_to_line_items([], 100)
        self.assertEqual(items, [])

    def test_build_text_line_skips_empty_text(self):
        entries = [
            {"x": 0, "order_sort": 0, "index": 0, "text": ""},
            {"x": 0, "order_sort": 1, "index": 1, "text": "A"}
        ]
        line = self.engine._build_text_line(entries, 10)
        self.assertEqual(line, "A")

    def test_layout_entries_to_lines_empty(self):
        lines = self.engine._layout_entries_to_lines([], 100)
        self.assertEqual(lines, [])

    def test_structured_items_form_lines_separate(self):
        entries = [
            self.engine._build_layout_entry({"label": "text", "content": "1. Question one?", "bbox": [10, 10, 200, 24], "order": 0, "index": 0}),
            self.engine._build_layout_entry({"label": "text", "content": "a. Option A", "bbox": [10, 28, 200, 40], "order": 1, "index": 1})
        ]
        blocks = self.engine._layout_entries_to_structured_items(entries, 300, (set(), set()), False)
        paragraphs = [b for b in blocks if b.get("type") == "paragraph"]
        self.assertEqual(len(paragraphs), 2)

    def test_add_html_table_block_overflow_cells(self):
        doc = Document()
        rows = [[{"text": "A", "colspan": 1, "align": "left"}, {"text": "B", "colspan": 1, "align": "left"}]]
        with patch.object(self.engine, "_parse_html_table", return_value=(rows, 1, [1])):
            self.engine._add_html_table_block(doc, "<table></table>")
        self.assertTrue(doc.tables)

    def test_layout_entries_to_structured_items_gap_break(self):
        entries = [{"label": "text", "text": "A", "x": 0, "x2": 10, "y": 0, "y1": 0, "y2": 10}]
        line_items = [
            {"text": "A", "x1": 0, "x2": 10, "y1": 0, "y2": 10, "h": 10},
            {"text": "B", "x1": 0, "x2": 10, "y1": 30, "y2": 40, "h": 10}
        ]
        with patch.object(self.engine, "_layout_entries_to_line_items", return_value=line_items):
            with patch.object(self.engine, "_median_height", return_value=10):
                with patch.object(self.engine, "_is_title_line", return_value=False):
                    blocks = self.engine._layout_entries_to_structured_items(entries, 200, header_footer_keys=(set(), set()))
        self.assertTrue(any(b["type"] == "paragraph" for b in blocks))

    def test_build_header_footer_keys_table_only(self):
        parsing_results = [{
            "prunedResult": {
                "parsing_res_list": [
                    {"block_label": "table", "block_content": "T", "block_bbox": [0, 0, 10, 10]}
                ],
                "width": 100
            }
        }]
        header, footer = self.engine._build_header_footer_keys(parsing_results)
        self.assertEqual(header, set())
        self.assertEqual(footer, set())

    def test_collect_header_footer_keys_height_zero(self):
        pages = [{"lines": [{"text": "A", "y2": 0}], "height": 0}]
        header, footer = self.engine._collect_header_footer_keys(pages)
        self.assertEqual(header, set())
        self.assertEqual(footer, set())

    def test_convert_to_word_skips_blank_lines(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.docx")
            markdown = "Line\n\nNext"
            result = {"layoutParsingResults": [{"markdown": {"text": markdown}}]}
            self.engine.convert_to_word(result, output_path)
            self.assertTrue(os.path.exists(output_path))

    def test_render_pdf_pages_import_fail(self):
        original_import = __import__
        def fake_import(name, *args, **kwargs):
            if name == "fitz":
                raise ImportError("no")
            return original_import(name, *args, **kwargs)
        with patch('builtins.__import__', side_effect=fake_import):
            pages = self.engine._render_pdf_pages("x.pdf")
        self.assertEqual(pages, [])

    @patch('core.saddle_engine.requests.post')
    def test_submit_async_task_bytes_retry_then_success_alt(self, mock_post):
        resp_500 = MagicMock()
        resp_500.status_code = 500
        resp_500.text = "err"
        resp_ok = MagicMock()
        resp_ok.status_code = 200
        resp_ok.json.return_value = {"code": 0, "data": {"jobId": "j1"}}
        mock_post.side_effect = [resp_500, resp_ok]
        with patch('core.saddle_engine.time.sleep'):
            job_id = self.engine._submit_async_task_bytes("a.jpg", b"x", "image/jpeg")
        self.assertEqual(job_id, "j1")

    @patch('core.saddle_engine.time.sleep')
    @patch('core.saddle_engine.requests.post')
    def test_submit_async_task_bytes_api_error(self, mock_post, mock_sleep):
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {"code": 1, "error_code": 1, "msg": "bad"}
        mock_post.return_value = resp
        self.engine.retry_max_attempts = 2
        with self.assertRaises(Exception):
            self.engine._submit_async_task_bytes("a.jpg", b"x", "image/jpeg")

    @patch('core.saddle_engine.time.sleep')
    @patch('core.saddle_engine.requests.post')
    def test_submit_async_task_bytes_missing_job_id(self, mock_post, mock_sleep):
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {"code": 0, "data": {}}
        mock_post.return_value = resp
        self.engine.retry_max_attempts = 2
        with self.assertRaises(Exception):
            self.engine._submit_async_task_bytes("a.jpg", b"x", "image/jpeg")

    def test_prepare_upload_image_pdf_mode_and_resize(self):
        img = Image.new("RGBA", (10, 10), color=(255, 0, 0, 128))
        self.engine.min_image_side = 40
        self.engine.max_image_side = 30
        upload_name, data, mime_type = self.engine._prepare_upload_image(img, "x.png", pdf_mode=True)
        self.assertTrue(upload_name.endswith(".jpg"))
        self.assertTrue(len(data) > 0)
        self.assertEqual(mime_type, "image/jpeg")

    def test_prepare_upload_image_large_reencode(self):
        img = Image.new("RGB", (10, 10), color=(255, 255, 255))
        calls = {"count": 0}
        def fake_save(self, buf, format=None, **kwargs):
            calls["count"] += 1
            if calls["count"] == 1:
                buf.write(b"x" * (10 * 1024 * 1024))
            else:
                buf.write(b"x" * 1024)
        with patch.object(Image.Image, "save", new=fake_save):
            upload_name, data, mime_type = self.engine._prepare_upload_image(img, "x.png", pdf_mode=False)
        self.assertTrue(upload_name.endswith(".jpg"))
        self.assertTrue(len(data) > 0)
        self.assertEqual(mime_type, "image/jpeg")

    def test_extract_result_data_json_lines_embedded(self):
        resp = MagicMock()
        resp.status_code = 200
        resp.text = json.dumps({"layoutParsingResults": [{"markdown": {"text": "A"}}]}) + "\n" + json.dumps({"data": {"layoutParsingResults": [{"markdown": {"text": "B"}}]}})
        resp.json.side_effect = json.JSONDecodeError("bad", "x", 1)
        with patch('core.saddle_engine.requests.get', return_value=resp):
            result = self.engine._extract_result_data({"data": {"resultUrl": {"jsonUrl": "http://x"}}})
        self.assertEqual(len(result["layoutParsingResults"]), 2)

    def test_extract_result_data_fallback_raw(self):
        result = self.engine._extract_result_data({"data": {"resultUrl": {"jsonUrl": ""}}, "foo": "bar"})
        self.assertIn("layoutParsingResults", result)

    def test_box_table_and_line_helpers(self):
        lines = ["│ A │ B │", "┼───┼───┼", "│ 1 │ 2 │"]
        md = self.engine._box_table_lines_to_markdown(lines)
        self.assertTrue(md)
        self.assertTrue(self.engine._is_box_drawing_line("┌─┐"))
        self.assertFalse(self.engine._is_box_drawing_line("abc"))
        line = {"text": "", "x1": 0, "x2": 200, "h": 3}
        self.assertTrue(self.engine._is_box_line_item(line, 10, 200))

    def test_split_columns_and_dedup(self):
        line_items = [
            {"text": "A", "x1": 10, "x2": 50, "y1": 0, "y2": 10, "h": 10},
            {"text": "B", "x1": 200, "x2": 240, "y1": 0, "y2": 10, "h": 10},
            {"text": "A", "x1": 11, "x2": 51, "y1": 2, "y2": 12, "h": 10},
            {"text": "C", "x1": 210, "x2": 250, "y1": 20, "y2": 30, "h": 10},
            {"text": "D", "x1": 12, "x2": 52, "y1": 20, "y2": 30, "h": 10},
            {"text": "E", "x1": 220, "x2": 260, "y1": 40, "y2": 50, "h": 10},
        ]
        columns = self.engine._split_columns(line_items, 300)
        self.assertTrue(len(columns) >= 2)
        deduped = self.engine._dedup_line_items(line_items)
        self.assertTrue(len(deduped) < len(line_items))

    def test_form_line_and_paragraph_break(self):
        self.assertTrue(self.engine._is_form_line("1. Question?"))
        self.assertTrue(self.engine._is_form_line("____"))
        prev = {"text": "A", "x1": 0, "y1": 0, "y2": 10}
        line = {"text": "B", "x1": 0, "y1": 30, "y2": 40}
        self.assertTrue(self.engine._should_break_paragraph(prev, line, 10))

    def test_convert_to_word_box_table_and_image(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.docx")
            markdown = "┌─┐\n│A│\n└─┘\n![](http://x)\nLine"
            result = {"layoutParsingResults": [{"markdown": {"text": markdown}}]}
            with patch.object(self.engine, "_add_image_to_doc"):
                self.engine.convert_to_word(result, output_path)
            self.assertTrue(os.path.exists(output_path))

    def test_extract_pdf_native_result_with_blocks(self):
        class FakePage:
            def __init__(self, blocks):
                self._blocks = blocks
            def get_text(self, mode):
                return self._blocks
        class FakeDoc:
            def __init__(self, blocks):
                self._blocks = blocks
            def __len__(self):
                return 1
            def load_page(self, idx):
                return FakePage(self._blocks)
            def close(self):
                return None
        fake_fitz = types.SimpleNamespace(open=lambda path: FakeDoc([
            (0, 0, 50, 10, "Hello"),
            (0, 12, 50, 22, "World")
        ]))
        with patch.dict(sys.modules, {"fitz": fake_fitz}):
            self.engine.pdf_text_min_chars = 0
            self.engine.pdf_text_min_avg_chars = 0
            result = self.engine._extract_pdf_native_result("x.pdf")
        self.assertTrue(result["layoutParsingResults"])

    def test_render_pdf_pages_success_pixmap(self):
        class FakePixmap:
            width = 2
            height = 2
            samples = b"\xff\xff\xff" * 4
        class FakePage:
            def get_pixmap(self, matrix=None, alpha=False):
                return FakePixmap()
        class FakeDoc:
            def __len__(self):
                return 1
            def load_page(self, idx):
                return FakePage()
            def close(self):
                return None
        fake_fitz = types.SimpleNamespace(open=lambda path: FakeDoc(), Matrix=lambda x, y: (x, y))
        with patch.dict(sys.modules, {"fitz": fake_fitz}):
            pages = self.engine._render_pdf_pages("x.pdf")
        self.assertEqual(len(pages), 1)

    def test_ocr_pdf_pages_success(self):
        pages = [Image.new("RGB", (2, 2)), Image.new("RGB", (2, 2))]
        page_result = {"layoutParsingResults": [{"markdown": {"text": "A"}}]}
        with patch.object(self.engine, "_render_pdf_pages", return_value=pages):
            with patch.object(self.engine, "_prepare_upload_image", return_value=("x.jpg", b"x", "image/jpeg")):
                with patch.object(self.engine, "_submit_async_task_bytes", return_value="job"):
                    with patch.object(self.engine, "poll_async_task", return_value={"result": page_result}):
                        with patch.object(self.engine, "_extract_result_data", return_value=page_result):
                            merged = self.engine._ocr_pdf_pages("x.pdf")
        self.assertEqual(len(merged["layoutParsingResults"]), 2)

    def test_pdf_text_coverage_and_merge(self):
        pruned_low = {"height": 100, "parsing_res_list": [{"block_bbox": [0, 0, 10, 40]}]}
        pruned_high = {"height": 100, "parsing_res_list": [{"block_bbox": [0, 0, 10, 90]}]}
        native = {"layoutParsingResults": [{"prunedResult": pruned_low}, {"prunedResult": pruned_high}]}
        ocr = {"layoutParsingResults": [{"id": "o1"}, {"id": "o2"}]}
        self.engine.pdf_text_coverage_threshold = 0.78
        self.assertTrue(self.engine._should_ocr_pdf_pages(native))
        merged = self.engine._merge_pdf_results(native, ocr)
        self.assertEqual(merged["layoutParsingResults"][0]["id"], "o1")

    def test_run_non_pdf_txt(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            result_data = {"layoutParsingResults": [{"markdown": {"text": "Line"}}]}
            with patch("os.path.getsize", return_value=1024):
                with patch.object(self.engine, "submit_async_task", return_value="job"):
                    with patch.object(self.engine, "poll_async_task", return_value={"result": result_data}):
                        with patch.object(self.engine, "_extract_result_data", return_value=result_data):
                            out = self.engine.run("x.jpg", temp_dir, "Txt")
            self.assertTrue(os.path.exists(out["output_path"]))

    def test_run_pdf_with_ocr_merge(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            native = {"layoutParsingResults": [{"prunedResult": {"parsing_res_list": [{"block_bbox": [0, 0, 10, 40], "block_content": "A"}], "height": 100}, "markdown": {"text": "A"}}]}
            ocr = {"layoutParsingResults": [{"markdown": {"text": "B"}}]}
            merged = {"layoutParsingResults": [{"markdown": {"text": "B"}}]}
            with patch("os.path.getsize", return_value=1024):
                with patch.object(self.engine, "_extract_pdf_native_result", return_value=native):
                    with patch.object(self.engine, "_should_ocr_pdf_pages", return_value=True):
                        with patch.object(self.engine, "_ocr_pdf_pages", return_value=ocr):
                            with patch.object(self.engine, "_merge_pdf_results", return_value=merged):
                                out = self.engine.run("x.pdf", temp_dir, "Txt")
            self.assertTrue(os.path.exists(out["output_path"]))

    def test_convert_to_txt_with_pruned_layout(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.txt")
            pruned = {
                "parsing_res_list": [
                    {"block_label": "text", "block_content": "Q1?", "block_bbox": [0, 0, 100, 10], "block_order": 0},
                    {"block_label": "table", "block_content": "<table><tr><td>A</td></tr></table>", "block_bbox": [0, 20, 100, 60], "block_order": 1}
                ],
                "width": 120,
                "height": 200
            }
            result = {"layoutParsingResults": [{"markdown": {"text": "<table><tr><td>A</td></tr></table><div>Tail</div>"}, "prunedResult": pruned}]}
            self.engine.convert_to_txt(result, output_path)
            with open(output_path, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("Q1?", content)

    def test_layout_entries_box_table_blocks(self):
        entries = [
            self.engine._build_layout_entry({"label": "text", "content": "┌─┐", "bbox": [0, 0, 100, 10], "order": 0, "index": 0}),
            self.engine._build_layout_entry({"label": "text", "content": "│A│", "bbox": [0, 12, 100, 22], "order": 1, "index": 1}),
            self.engine._build_layout_entry({"label": "text", "content": "└─┘", "bbox": [0, 24, 100, 34], "order": 2, "index": 2})
        ]
        blocks = self.engine._layout_entries_to_structured_items(entries, 120, (set(), set()), False)
        self.assertTrue(any(b["type"] == "table" for b in blocks))

    def test_submit_async_task_uses_prepare(self):
        with patch.object(self.engine, "_prepare_upload_file", return_value=("a.jpg", b"x", "image/jpeg")) as prep:
            with patch.object(self.engine, "_submit_async_task_bytes", return_value="job") as submit:
                job_id = self.engine.submit_async_task("x.jpg")
        self.assertEqual(job_id, "job")
        prep.assert_called_once()
        submit.assert_called_once()

    def test_prepare_upload_image_upscale_non_pdf(self):
        img = Image.new("RGBA", (10, 10), color=(255, 0, 0, 128))
        self.engine.min_image_side = 40
        self.engine.max_image_side = 200
        upload_name, data, mime_type = self.engine._prepare_upload_image(img, "x.png", pdf_mode=False)
        self.assertTrue(upload_name.endswith(".jpg"))
        self.assertTrue(len(data) > 0)
        self.assertEqual(mime_type, "image/jpeg")

    def test_prepare_upload_image_downscale_non_pdf(self):
        img = Image.new("RGB", (200, 200), color=(255, 255, 255))
        self.engine.min_image_side = 10
        self.engine.max_image_side = 50
        upload_name, data, mime_type = self.engine._prepare_upload_image(img, "x.png", pdf_mode=False)
        self.assertTrue(upload_name.endswith(".jpg"))
        self.assertTrue(len(data) > 0)
        self.assertEqual(mime_type, "image/jpeg")

    def test_prepare_upload_file_image_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            img_path = os.path.join(temp_dir, "img.png")
            Image.new("RGB", (2, 2), color=(255, 255, 255)).save(img_path)
            with patch.object(self.engine, "_prepare_upload_image", return_value=("img.jpg", b"x", "image/jpeg")):
                name, data, mime = self.engine._prepare_upload_file(img_path)
        self.assertEqual(name, "img.jpg")
        self.assertEqual(data, b"x")
        self.assertEqual(mime, "image/jpeg")

    def test_extract_pdf_native_result_below_threshold(self):
        class FakePage:
            def __init__(self):
                self.rect = types.SimpleNamespace(width=100, height=100)
            def get_text(self, mode):
                return [(0, 0, 10, 10, "A")]
        class FakeDoc:
            def __len__(self):
                return 1
            def load_page(self, idx):
                return FakePage()
            def close(self):
                return None
        fake_fitz = types.SimpleNamespace(open=lambda path: FakeDoc())
        with patch.dict(sys.modules, {"fitz": fake_fitz}):
            self.engine.pdf_text_min_chars = 1000
            self.engine.pdf_text_min_avg_chars = 1000
            result = self.engine._extract_pdf_native_result("x.pdf")
        self.assertIsNone(result)

    def test_add_image_to_doc_success(self):
        class DummyParagraph:
            def __init__(self):
                self.alignment = None
        class DummyDoc:
            def __init__(self):
                self.paragraphs = []
            def add_picture(self, path, width=None):
                self.paragraphs.append(DummyParagraph())
        resp = MagicMock()
        resp.status_code = 200
        resp.iter_content.return_value = [b"x"]
        with patch('core.saddle_engine.requests.get', return_value=resp):
            doc = DummyDoc()
            self.engine._add_image_to_doc(doc, "http://x")
        self.assertEqual(len(doc.paragraphs), 1)
        self.assertEqual(doc.paragraphs[0].alignment, 1)

    def test_add_image_to_doc_failure(self):
        class DummyDoc:
            def __init__(self):
                self.paragraphs = []
            def add_paragraph(self, text):
                self.paragraphs.append(text)
        with patch('core.saddle_engine.requests.get', side_effect=Exception("x")):
            doc = DummyDoc()
            self.engine._add_image_to_doc(doc, "http://x")
        self.assertTrue(doc.paragraphs)

    def test_add_html_to_doc_with_blocks(self):
        doc = Document()
        html_text = "<div>Title</div><table><tr><td>A</td></tr></table><div>Body</div>"
        self.engine._add_html_to_doc(doc, html_text)
        self.assertTrue(len(doc.paragraphs) >= 2)

    def test_html_table_to_markdown_lines_padding(self):
        rows = [
            [{"text": "A", "colspan": 1, "rowspan": 1, "align": "left", "skip": False}]
        ]
        with patch.object(self.engine, "_parse_html_table", return_value=(rows, 2, [1, 1])):
            lines = self.engine._html_table_to_markdown_lines("<table></table>")
        self.assertTrue(lines)

    def test_html_table_to_markdown_lines_skip(self):
        rows = [
            [{"text": "", "colspan": 2, "rowspan": 1, "align": "left", "skip": True}, {"text": "A", "colspan": 1, "rowspan": 1, "align": "left", "skip": False}]
        ]
        with patch.object(self.engine, "_parse_html_table", return_value=(rows, 3, [1, 1, 1])):
            lines = self.engine._html_table_to_markdown_lines("<table></table>")
        self.assertTrue(lines)

    def test_parse_html_table_span_blocked(self):
        html_text = "<table><tr><td>A</td><td rowspan='2'>B</td></tr><tr><td colspan='2'>C</td></tr></table>"
        rows, max_cols, _ = self.engine._parse_html_table(html_text)
        self.assertTrue(max_cols >= 2)
        self.assertTrue(rows)

    def test_get_colspan_and_rowspan_invalid(self):
        self.assertEqual(self.engine._get_colspan('colspan="x"'), 1)
        self.assertEqual(self.engine._get_rowspan('rowspan="x"'), 1)

    def test_get_colspan_and_rowspan_exception(self):
        with patch('core.saddle_engine.int', side_effect=ValueError("x")):
            self.assertEqual(self.engine._get_colspan('colspan="2"'), 1)
        with patch('core.saddle_engine.int', side_effect=ValueError("x")):
            self.assertEqual(self.engine._get_rowspan('rowspan="2"'), 1)

    def test_get_alignment_center_and_left(self):
        self.assertEqual(self.engine._get_alignment('style="text-align: center"'), "center")
        self.assertEqual(self.engine._get_alignment('align="center"'), "center")
        self.assertEqual(self.engine._get_alignment(""), "left")

    def test_calc_col_index_from_row(self):
        row_cells = [{"colspan": 2}, {"colspan": 3}, {"colspan": 1}]
        self.assertEqual(self.engine._calc_col_index_from_row(row_cells, 2), 5)

    def test_add_html_table_block_skip_and_runs(self):
        class DummyRun:
            def __init__(self):
                self.font = types.SimpleNamespace(size=None)
        class DummyParagraph:
            def __init__(self):
                self.alignment = None
                self.runs = []
            def add_run(self, text):
                run = DummyRun()
                self.runs.append(run)
                return run
        class DummyCell:
            def __init__(self):
                self.text = ""
                self.paragraphs = [DummyParagraph()]
            def merge(self, other):
                return self
        class DummyTable:
            def __init__(self, rows, cols):
                self.columns = [types.SimpleNamespace(width=None) for _ in range(cols)]
                self._cells = [[DummyCell() for _ in range(cols)] for _ in range(rows)]
                self.style = None
                self.autofit = False
            def cell(self, r, c):
                return self._cells[r][c]
        class DummyDoc:
            def add_table(self, rows, cols):
                return DummyTable(rows, cols)
        table_rows = [[
            {"text": "", "colspan": 1, "rowspan": 1, "align": "left", "skip": True},
            {"text": "A", "colspan": 1, "rowspan": 1, "align": "center", "skip": False}
        ]]
        with patch.object(self.engine, "_parse_html_table", return_value=(table_rows, 2, [1, 1])):
            self.engine._add_html_table_block(DummyDoc(), "<table></table>")

    def test_add_table_to_doc_empty_rows(self):
        doc = Document()
        self.engine._add_table_to_doc(doc, ["|||"])
        self.assertEqual(len(doc.tables), 0)

    def test_table_content_to_lines_html_fallback(self):
        lines = self.engine._table_content_to_lines("<div>Only text</div>")
        self.assertEqual(lines, ["Only text"])

    def test_run_non_pdf_word_excel(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            result_data = {"layoutParsingResults": [{"markdown": {"text": "Line"}}]}
            with patch("os.path.getsize", return_value=1024):
                with patch.object(self.engine, "submit_async_task", return_value="job"):
                    with patch.object(self.engine, "poll_async_task", return_value={"result": result_data}):
                        with patch.object(self.engine, "_extract_result_data", return_value=result_data):
                            out_word = self.engine.run("x.jpg", temp_dir, "Word")
                            out_excel = self.engine.run("x.jpg", temp_dir, "Excel")
            self.assertTrue(os.path.exists(out_word["output_path"]))
            self.assertTrue(os.path.exists(out_excel["output_path"]))

    def test_run_pdf_no_native(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            ocr = {"layoutParsingResults": [{"markdown": {"text": "B"}}]}
            with patch("os.path.getsize", return_value=1024):
                with patch.object(self.engine, "_extract_pdf_native_result", return_value=None):
                    with patch.object(self.engine, "_ocr_pdf_pages", return_value=ocr):
                        out = self.engine.run("x.pdf", temp_dir, "Txt")
            self.assertTrue(os.path.exists(out["output_path"]))

    def test_order_line_items_columns(self):
        line_items = []
        for i in range(6):
            line_items.append({"text": f"L{i}", "x1": 10, "x2": 40, "y1": i * 10, "y2": i * 10 + 8, "h": 8})
        for i in range(6):
            line_items.append({"text": f"R{i}", "x1": 200, "x2": 240, "y1": i * 10, "y2": i * 10 + 8, "h": 8})
        ordered = self.engine._order_line_items(line_items, 300)
        self.assertEqual(len(ordered), len(line_items))

    def test_extract_result_data_json_lines_invalid_lines(self):
        resp = MagicMock()
        resp.status_code = 200
        resp.json.side_effect = json.JSONDecodeError("x", "y", 1)
        resp.text = '{"layoutParsingResults":[{"markdown":{"text":"A"}}]}\ninvalid\n'
        with patch('core.saddle_engine.requests.get', return_value=resp):
            full = {"data": {"resultUrl": {"jsonUrl": "http://x"}}}
            data = self.engine._extract_result_data(full)
        self.assertIn("layoutParsingResults", data)
        self.assertEqual(len(data["layoutParsingResults"]), 1)

    def test_extract_result_data_embedded_result_fields(self):
        data = self.engine._extract_result_data({"result": {"layoutParsingResults": []}})
        self.assertIn("layoutParsingResults", data)
        data = self.engine._extract_result_data({"data": {"layoutParsingResults": []}})
        self.assertIn("layoutParsingResults", data)

    def test_render_pdf_pages_import_error_raise(self):
        real_import = __import__
        def raise_on_fitz(name, globals=None, locals=None, fromlist=(), level=0):
            if name == "fitz":
                raise ImportError("x")
            return real_import(name, globals, locals, fromlist, level)
        with patch('builtins.__import__', side_effect=raise_on_fitz):
            pages = self.engine._render_pdf_pages("x.pdf")
        self.assertEqual(pages, [])

    def test_render_pdf_pages_open_failure(self):
        class FakeFitz:
            def open(self, path):
                raise Exception("x")
        with patch.dict(sys.modules, {"fitz": FakeFitz()}):
            pages = self.engine._render_pdf_pages("x.pdf")
        self.assertEqual(pages, [])

    def test_ocr_pdf_pages_empty_merged(self):
        pages = [Image.new("RGB", (2, 2))]
        with patch.object(self.engine, "_render_pdf_pages", return_value=pages):
            with patch.object(self.engine, "_prepare_upload_image", return_value=("x.jpg", b"x", "image/jpeg")):
                with patch.object(self.engine, "_submit_async_task_bytes", return_value="job"):
                    with patch.object(self.engine, "poll_async_task", return_value={"data": {"state": "SUCCESS"}}):
                        with patch.object(self.engine, "_extract_result_data", return_value={"layoutParsingResults": []}):
                            with self.assertRaises(Exception):
                                self.engine._ocr_pdf_pages("x.pdf")

    def test_get_pdf_text_coverage_branches(self):
        self.assertEqual(self.engine._get_pdf_text_coverage(None), 0.0)
        self.assertEqual(self.engine._get_pdf_text_coverage({"height": 0}), 0.0)
        self.assertEqual(self.engine._get_pdf_text_coverage({"height": 100, "parsing_res_list": [{"block_bbox": [0, 0, 1]}]}), 0.0)
        coverage = self.engine._get_pdf_text_coverage({"height": 100, "parsing_res_list": [{"block_bbox": [0, 0, 10, 50]}]})
        self.assertTrue(0.4 < coverage < 0.6)

    def test_should_ocr_pdf_pages_false_high_coverage(self):
        native = {"layoutParsingResults": [{"prunedResult": {"height": 100, "parsing_res_list": [{"block_bbox": [0, 0, 10, 90]}]}}]}
        self.engine.pdf_text_coverage_threshold = 0.5
        self.assertFalse(self.engine._should_ocr_pdf_pages(native))

    def test_convert_to_txt_markdown_filters(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.txt")
            markdown = "A\n| --- |\n![](http://x)\nA\n"
            result = {"layoutParsingResults": [{"markdown": {"text": markdown}}]}
            self.engine.convert_to_txt(result, output_path)
            with open(output_path, "r", encoding="utf-8") as f:
                content = f.read()
        self.assertEqual(content.strip(), "A")

    def test_convert_to_txt_layout_entries_dedup(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "out.txt")
            pruned = {"parsing_res_list": [{"block_label": "text", "block_content": "X", "block_bbox": [0, 0, 10, 10]}], "width": 100}
            result = {"layoutParsingResults": ["bad", {"markdown": {"text": "<table></table>"}, "prunedResult": pruned}]}
            blocks = [{"type": "table", "content": ["A"]}, {"type": "text", "text": "B"}, {"type": "text", "text": "B"}]
            fake_entry = {"x2": 10, "y": 5, "x": 0, "h": 10, "y1": 0, "y2": 10, "label": "text", "text": "X", "content": "X", "bbox": [0, 0, 10, 10], "order": 0, "order_sort": 0.0, "index": 0, "has_bbox": True}
            with patch.object(self.engine, "_extract_layout_entries", return_value=([fake_entry], [])):
                with patch.object(self.engine, "_layout_entries_to_structured_items", return_value=blocks):
                    with patch.object(self.engine, "_table_content_to_lines", return_value=["T", "T"]):
                        with patch.object(self.engine, "_iter_html_blocks", return_value=[("table", "<table></table>")]):
                            with patch.object(self.engine, "_html_table_to_markdown_lines", return_value=["H", "H"]):
                                self.engine.convert_to_txt(result, output_path)
            with open(output_path, "r", encoding="utf-8") as f:
                content = f.read()
        self.assertIn("B", content)

    def test_layout_entries_line_frame_detection(self):
        raw_blocks = [
            {"label": "text", "content": "______", "bbox": [0, 0, 600, 2], "order": 0, "index": 0},
            {"label": "text", "content": "", "bbox": [0, 10, 700, 12], "order": 1, "index": 1}
        ]
        entries = [self.engine._build_layout_entry(b) for b in raw_blocks]
        items = self.engine._layout_entries_to_line_items(entries, 1000)
        self.assertTrue(any(i.get("line_frame") for i in items))

    def test_get_title_level_variants(self):
        median = 10
        self.assertEqual(self.engine._get_title_level({"text": "A" * 81}, median, 100), 0)
        self.assertEqual(self.engine._get_title_level({"text": "T", "h": 18, "x1": 10, "x2": 90}, median, 100), 1)
        self.assertEqual(self.engine._get_title_level({"text": "T", "h": 14, "x1": 40, "x2": 60}, median, 100), 1)
        self.assertEqual(self.engine._get_title_level({"text": "T", "h": 12, "x1": 25, "x2": 75}, median, 100), 2)
        self.assertEqual(self.engine._get_title_level({"text": "T", "h": 12, "x1": 40, "x2": 60}, median, 100), 2)
        self.assertEqual(self.engine._get_title_level({"text": "T", "h": 11, "x1": 0, "x2": 10}, median, 100), 4)

    def test_form_line_and_paragraph_break_branches(self):
        self.assertFalse(self.engine._is_form_line(""))
        self.assertTrue(self.engine._is_form_line("____"))
        self.assertTrue(self.engine._is_form_line("□"))
        self.assertTrue(self.engine._is_form_line("Question:"))
        self.assertTrue(self.engine._is_form_line("Why?"))
        self.assertTrue(self.engine._is_form_line("1. Item"))
        self.assertTrue(self.engine._is_form_line("IV. Item"))
        prev_line = {"y1": 0, "y2": 10, "x1": 0, "text": "Q:"}
        line = {"y1": 12, "y2": 20, "x1": 0, "text": "Answer"}
        self.assertTrue(self.engine._should_break_paragraph(prev_line, line, 10))

    def test_layout_entries_to_structured_items_box_lines(self):
        entries = [{"label": "text", "text": "----", "x1": 0, "x2": 100, "y1": 0, "y2": 2, "h": 2, "order_sort": 0}]
        line_items = [
            {"text": "----", "x1": 0, "x2": 100, "y1": 0, "y2": 2, "h": 2},
            {"text": "After", "x1": 0, "x2": 50, "y1": 10, "y2": 20, "h": 10}
        ]
        with patch.object(self.engine, "_layout_entries_to_line_items", return_value=line_items):
            with patch.object(self.engine, "_is_box_line_item", side_effect=[True, False]):
                with patch.object(self.engine, "_box_table_lines_to_markdown", return_value=[]):
                    blocks = self.engine._layout_entries_to_structured_items(entries, 120, (set(), set()), False)
        self.assertTrue(any(b["type"] == "paragraph" for b in blocks))

    def test_layout_entries_to_structured_items_box_lines_tail(self):
        entries = [{"label": "text", "text": "----", "x1": 0, "x2": 100, "y1": 0, "y2": 2, "h": 2, "order_sort": 0}]
        line_items = [{"text": "----", "x1": 0, "x2": 100, "y1": 0, "y2": 2, "h": 2}]
        with patch.object(self.engine, "_layout_entries_to_line_items", return_value=line_items):
            with patch.object(self.engine, "_is_box_line_item", return_value=True):
                with patch.object(self.engine, "_box_table_lines_to_markdown", return_value=[]):
                    blocks = self.engine._layout_entries_to_structured_items(entries, 120, (set(), set()), False)
        self.assertTrue(any(b["type"] == "paragraph" for b in blocks))

    def test_dedup_line_items_branches(self):
        items = [
            {"text": "", "line_frame": True, "y1": 0, "h": 2},
            {"text": "A", "y1": 10, "h": 10},
            {"text": "A", "y1": 12, "h": 10}
        ]
        out = self.engine._dedup_line_items(items)
        self.assertEqual(len(out), 2)

    def test_split_columns_returns_single(self):
        line_items = []
        for i in range(6):
            line_items.append({"x1": i * 10, "x2": i * 10 + 20, "y1": i * 10, "y2": i * 10 + 5, "h": 5})
        cols = self.engine._split_columns(line_items, 1000)
        self.assertEqual(len(cols), 1)

    def test_split_columns_cross_count(self):
        line_items = [
            {"x1": 0, "x2": 40, "y1": 0, "y2": 10, "h": 10},
            {"x1": 60, "x2": 100, "y1": 0, "y2": 10, "h": 10},
            {"x1": 30, "x2": 70, "y1": 20, "y2": 30, "h": 10},
            {"x1": 0, "x2": 40, "y1": 40, "y2": 50, "h": 10},
            {"x1": 60, "x2": 100, "y1": 40, "y2": 50, "h": 10},
            {"x1": 0, "x2": 40, "y1": 60, "y2": 70, "h": 10}
        ]
        cols = self.engine._split_columns(line_items, 100)
        self.assertEqual(len(cols), 1)

    def test_order_line_items_with_full_width(self):
        items = [
            {"text": "C1", "x1": 0, "x2": 40, "y1": 0, "y2": 10, "h": 10},
            {"text": "C2", "x1": 60, "x2": 100, "y1": 0, "y2": 10, "h": 10},
            {"text": "FW", "x1": 0, "x2": 90, "y1": 5, "y2": 15, "h": 10}
        ]
        ordered = self.engine._order_line_items(items, 100)
        self.assertEqual(len(ordered), 3)

    def test_build_header_footer_keys_empty_layout_entries(self):
        pruned = {"parsing_res_list": [{"block_label": "text", "block_content": "X", "block_bbox": [0, 0, 10, 10]}], "width": 100}
        parsing = [{"prunedResult": pruned}]
        with patch.object(self.engine, "_extract_layout_entries", return_value=([], [])):
            headers, footers = self.engine._build_header_footer_keys(parsing)
        self.assertEqual(headers, set())
        self.assertEqual(footers, set())

if __name__ == '__main__':
    unittest.main()
