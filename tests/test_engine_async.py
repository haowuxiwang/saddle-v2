import unittest
from unittest.mock import MagicMock, patch, call
from core.saddle_engine import SaddleEngine

class TestSaddleEngineAsync(unittest.TestCase):
    def setUp(self):
        self.mock_config = MagicMock()
        self.mock_config.api_url = "http://test-api"
        self.mock_config.api_token = "test-token"
        self.mock_config.model_name = "PaddleOCR-VL-1.5"
        self.engine = SaddleEngine(self.mock_config)
        self.engine.set_log_callback(MagicMock()) # Suppress print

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

if __name__ == '__main__':
    unittest.main()
