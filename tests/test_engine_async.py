import unittest
from unittest.mock import MagicMock, patch, call
from core.saddle_engine import SaddleEngine
import tempfile
import os
import io
import json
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

    @patch('core.saddle_engine.requests.post')
    def test_submit_ocr_task_sync_fallback(self, mock_post):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"code": 0, "data": {}}
        mock_post.return_value = mock_response

        with patch('builtins.open', unittest.mock.mock_open(read_data=b'fake_data')):
            with self.assertRaises(Exception) as cm:
                self.engine.submit_async_task("dummy.jpg")

        self.assertIn("Failed to get Job ID", str(cm.exception))

    @patch('core.saddle_engine.requests.post')
    def test_submit_ocr_task_http_error(self, mock_post):
        mock_response = MagicMock()
        mock_response.status_code = 500
        mock_response.text = "server error"
        mock_post.return_value = mock_response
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
        mock_time.side_effect = [0, 0, 301]
        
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

    def test_add_image_to_doc_success_and_failure(self):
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
        with patch('builtins.print') as mock_print:
            self.engine.log("hello")
        mock_print.assert_called()

    @patch('core.saddle_engine.requests.post')
    def test_submit_ocr_task_api_error(self, mock_post):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"code": 1, "msg": "bad"}
        mock_post.return_value = mock_response
        with patch('builtins.open', unittest.mock.mock_open(read_data=b'fake_data')):
            with self.assertRaises(Exception) as cm:
                self.engine.submit_async_task("dummy.jpg")
        self.assertIn("API Error", str(cm.exception))

    @patch('core.saddle_engine.requests.post')
    def test_submit_ocr_task_error_code(self, mock_post):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"error_code": 2, "error_msg": "nope"}
        mock_post.return_value = mock_response
        with patch('builtins.open', unittest.mock.mock_open(read_data=b'fake_data')):
            with self.assertRaises(Exception) as cm:
                self.engine.submit_async_task("dummy.jpg")
        self.assertIn("API Error", str(cm.exception))

    def test_prepare_upload_file_unknown_mime(self):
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

if __name__ == '__main__':
    unittest.main()
