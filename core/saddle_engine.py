import requests
import json
import os
import re
import html
import io
import mimetypes
import tempfile
import logging

logger = logging.getLogger(__name__)
from PIL import Image, ImageOps, ImageFilter, ImageEnhance
from docx import Document
from docx.shared import Inches, Pt
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter
import time
import urllib3
from concurrent.futures import ThreadPoolExecutor, as_completed


class SaddleEngine:
    def __init__(self, config_manager):
        self.config = config_manager
        self.log_callback = None
        self.current_api_url = None
        self.current_api_token = None
        self.current_model_name = None
        self.max_image_side = 3000
        self.min_image_side = 1200
        self.poll_timeout_seconds = 180
        self.poll_interval_seconds = 2
        self.poll_progress_cap = 95
        self.poll_error_limit = 6
        self.retry_max_attempts = 8  # 增加到 8 次重试
        self.retry_base_delay = 2.0  # 增加基础延迟到 2 秒
        self.retry_max_delay = 30.0  # 增加最大延迟到 30 秒
        self.submit_timeout_seconds = 120
        self.queue_full_delay = 10.0  # 队列满时的额外延迟
        self.pdf_text_min_chars = 120
        self.pdf_text_min_avg_chars = 40
        self.pdf_render_dpi = 200
        self.pdf_text_coverage_threshold = 0.78
        # 新增：文件大小限制（字节）
        self.max_upload_size = 8 * 1024 * 1024  # 8MB，安全阈值
        self.pdf_force_page_ocr_size = 50 * 1024 * 1024  # 50MB，强制分页处理

    def set_log_callback(self, callback):
        self.log_callback = callback

    def log(self, msg):
        if self.log_callback:
            self.log_callback(msg)
        else:
            logger.info(msg)

    def set_runtime_config(self, api_url, api_token, model_name=None):
        """Allow setting API config from UI at runtime"""
        self.current_api_url = api_url
        self.current_api_token = api_token
        self.current_model_name = model_name

    def _get_api_url(self):
        return self.current_api_url if self.current_api_url else self.config.api_url

    def _get_api_token(self):
        return (
            self.current_api_token if self.current_api_token else self.config.api_token
        )

    def _get_model_name(self):
        return (
            self.current_model_name
            if self.current_model_name
            else self.config.model_name
        )

    def _is_pdf(self, file_path):
        return os.path.splitext(str(file_path))[-1].lower() == ".pdf"

    def submit_async_task(self, file_path):
        """Submit Async OCR Task using Multipart Upload"""
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        self.log(f"Submitting Async Task to {self._get_api_url()}...")
        self.log(f"Model: {self._get_model_name()}")
        try:
            upload_name, file_content, mime_type = self._prepare_upload_file(file_path)
            return self._submit_async_task_bytes(upload_name, file_content, mime_type)
        except Exception as e:
            self.log(f"Submission Failed: {e}")
            raise

    def _submit_async_task_bytes(self, upload_name, file_content, mime_type):
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        url = self._get_api_url()
        token = self._get_api_token()
        model = self._get_model_name()
        self.log(f"Submitting Async Task to {url}...")
        self.log(f"Model: {model}")
        headers = {"Authorization": f"token {token}"}
        data = {"model": model, "lang": "ch"}
        files = {"file": (upload_name, file_content, mime_type)}
        attempt = 0
        last_error = None
        while attempt < self.retry_max_attempts:
            attempt += 1
            try:
                response = requests.post(
                    url,
                    files=files,
                    data=data,
                    headers=headers,
                    verify=False,
                    timeout=self.submit_timeout_seconds,
                )
                if response.status_code in (429, 500, 502, 503, 504):
                    raise Exception(
                        f"HTTP Error {response.status_code}: {response.text}"
                    )
                if response.status_code != 200:
                    raise Exception(
                        f"HTTP Error {response.status_code}: {response.text}"
                    )
                result = response.json()
                if result.get("code") != 0 and result.get("error_code") != 0:
                    msg = result.get("msg") or result.get("error_msg")
                    raise Exception(f"API Error: {msg}")
                job_id = result.get("data", {}).get("jobId") or result.get("jobId")
                if not job_id:
                    raise Exception(f"Failed to get Job ID from response: {result}")
                self.log(f"Task Submitted. Job ID: {job_id}")
                return job_id
            except Exception as e:
                last_error = e
                error_str = str(e)

                # 检查是否是队列满错误（code 10010）
                is_queue_full = "10010" in error_str or "队列已满" in error_str

                if attempt >= self.retry_max_attempts:
                    break

                # 队列满时使用更长的延迟
                if is_queue_full:
                    delay = self.queue_full_delay + (attempt * 5)  # 10s, 15s, 20s...
                    self.log(
                        f"Queue full, waiting {delay:.0f}s before retry {attempt}/{self.retry_max_attempts}"
                    )
                else:
                    delay = min(
                        self.retry_max_delay,
                        self.retry_base_delay * (2 ** (attempt - 1)),
                    )
                    delay += time.time() % 0.5
                    self.log(
                        f"Submit retry {attempt}/{self.retry_max_attempts} in {delay:.1f}s: {e}"
                    )

                time.sleep(delay)
        raise last_error

    def _prepare_upload_image(self, img, base_name, pdf_mode=False):
        img = ImageOps.exif_transpose(img)
        width, height = img.size
        max_side = max(width, height)
        if max_side < self.min_image_side:
            scale = self.min_image_side / float(max_side)
            new_size = (max(1, int(width * scale)), max(1, int(height * scale)))
            img = img.resize(new_size, Image.LANCZOS)
            self.log(f"Image upscaled to {img.size[0]}x{img.size[1]}")
            width, height = img.size
            max_side = max(width, height)
        if max_side > self.max_image_side:
            scale = self.max_image_side / float(max_side)
            new_size = (max(1, int(width * scale)), max(1, int(height * scale)))
            img = img.resize(new_size, Image.LANCZOS)
            self.log(f"Image resized to {img.size[0]}x{img.size[1]}")
        if pdf_mode:
            img = self._enhance_pdf_image(img)
        else:
            if img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            img = ImageOps.autocontrast(img)
            img = img.filter(
                ImageFilter.UnsharpMask(radius=1.2, percent=150, threshold=3)
            )
        output_format = "JPEG"
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")

        # 多级压缩策略，确保不超过上传限制
        quality_levels = [92, 88, 85, 80, 75, 70, 65]
        data = None

        for quality in quality_levels:
            buf = io.BytesIO()
            save_kwargs = {"quality": quality, "optimize": True}
            img.save(buf, format=output_format, **save_kwargs)
            data = buf.getvalue()

            # 如果小于限制，使用这个质量
            if len(data) <= self.max_upload_size:
                if quality < 92:
                    self.log(
                        f"Image compressed to {len(data) / (1024*1024):.2f} MB (quality={quality})"
                    )
                break

            # 如果已经是最低质量还是太大，需要进一步缩小尺寸
            if quality == quality_levels[-1]:
                self.log(
                    f"Image still too large ({len(data) / (1024*1024):.2f} MB), reducing dimensions..."
                )
                # 缩小到 80%
                new_width = int(img.size[0] * 0.8)
                new_height = int(img.size[1] * 0.8)
                img = img.resize((max(1, new_width), max(1, new_height)), Image.LANCZOS)
                self.log(f"Image resized to {img.size[0]}x{img.size[1]}")

                # 重新压缩
                buf = io.BytesIO()
                save_kwargs = {"quality": 75, "optimize": True}
                img.save(buf, format=output_format, **save_kwargs)
                data = buf.getvalue()
                self.log(f"Final size: {len(data) / (1024*1024):.2f} MB")

        ext = ".jpg" if output_format == "JPEG" else f".{output_format.lower()}"
        upload_name = os.path.splitext(os.path.basename(base_name))[0] + ext
        mime_type = (
            "image/jpeg"
            if output_format == "JPEG"
            else f"image/{output_format.lower()}"
        )
        return upload_name, data, mime_type

    def _enhance_pdf_image(self, img):
        gray = img.convert("L")
        gray = ImageOps.autocontrast(gray)
        gray = ImageEnhance.Contrast(gray).enhance(1.4)
        gray = ImageEnhance.Sharpness(gray).enhance(1.3)
        return gray

    def _prepare_upload_file(self, file_path):
        mime_type, _ = mimetypes.guess_type(file_path)
        if mime_type and mime_type.startswith("image/"):
            try:
                with Image.open(file_path) as img:
                    return self._prepare_upload_image(img, file_path, pdf_mode=False)
            except Exception:
                pass
        with open(file_path, "rb") as f:
            data = f.read()
        if not mime_type:
            mime_type = "application/octet-stream"
        return os.path.basename(file_path), data, mime_type

    def poll_async_task(self, job_id, progress_callback=None):
        """Poll for task result"""
        url = f"{self._get_api_url()}/{job_id}"
        token = self._get_api_token()

        headers = {"Authorization": f"token {token}"}

        self.log(f"Polling Job {job_id}...")

        start_time = time.time()
        timeout = self.poll_timeout_seconds
        last_progress = 0
        error_count = 0

        while (time.time() - start_time) < timeout:
            try:
                elapsed = time.time() - start_time
                progress_base = max(1.0, float(timeout))
                simulated_progress = min(
                    self.poll_progress_cap,
                    int((elapsed / progress_base) * self.poll_progress_cap),
                )

                if simulated_progress > last_progress:
                    last_progress = simulated_progress
                    if progress_callback:
                        progress_callback(last_progress)

                response = requests.get(url, headers=headers, verify=False, timeout=30)
                if response.status_code in (429, 500, 502, 503, 504):
                    error_count += 1
                    if error_count >= self.poll_error_limit:
                        raise Exception(
                            f"Polling failed after {error_count} HTTP errors."
                        )
                    delay = min(
                        self.retry_max_delay,
                        self.retry_base_delay * (2 ** max(0, error_count - 1)),
                    )
                    delay += time.time() % 0.5
                    self.log(
                        f"Poll HTTP {response.status_code}. Retry in {delay:.1f}s."
                    )
                    time.sleep(max(self.poll_interval_seconds, delay))
                    continue
                if response.status_code != 200:
                    self.log(f"Poll HTTP Error {response.status_code}. Retrying...")
                    error_count += 1
                    if error_count >= self.poll_error_limit:
                        raise Exception(
                            f"Polling failed after {error_count} HTTP errors."
                        )
                    time.sleep(self.poll_interval_seconds)
                    continue

                result = response.json()
                error_count = 0

                # Check state
                # Structure might be data.state or top-level state
                raw_state = result.get("data", {}).get("state") or result.get("state")
                state = str(raw_state).strip() if raw_state else None

                if state in ["SUCCESS", "done", "DONE", "Success"]:
                    self.log("Job Completed Successfully!")
                    if progress_callback:
                        progress_callback(100)
                    return result  # Return full result
                elif state == "FAILED":
                    msg = (
                        result.get("data", {}).get("msg")
                        or result.get("msg")
                        or "Unknown Error"
                    )
                    raise Exception(f"Job Failed: {msg}")
                elif state in [
                    "PROCESSING",
                    "PENDING",
                    "QUEUING",
                    "running",
                    "RUNNING",
                    "Running",
                ]:
                    self.log(f"State: {state}. Waiting...")
                else:
                    # Use repr() to reveal hidden characters or spaces
                    self.log(
                        f"Unknown State: {repr(raw_state)}. Cleaned: '{state}'. Response: {str(result)[:100]}"
                    )

                time.sleep(self.poll_interval_seconds)

            except Exception as e:
                if "Job Failed" in str(e) or "timed out" in str(e):
                    raise
                self.log(f"Poll Error: {e}")
                error_count += 1
                if error_count >= self.poll_error_limit:
                    raise Exception(f"Polling failed after {error_count} errors.")
                delay = min(
                    self.retry_max_delay,
                    self.retry_base_delay * (2 ** max(0, error_count - 1)),
                )
                delay += time.time() % 0.5
                time.sleep(max(self.poll_interval_seconds, delay))

        raise Exception(f"Polling timed out after {int(timeout)} seconds.")

    def run(self, input_path, output_dir, format_type, progress_callback=None):
        try:
            if not os.path.exists(output_dir):
                os.makedirs(output_dir, exist_ok=True)

            filename = os.path.splitext(os.path.basename(input_path))[0]

            self.log("Starting Async conversion workflow...")

            if progress_callback:
                progress_callback(5)

            if self._is_pdf(input_path):
                file_size = os.path.getsize(input_path)
                self.log(f"PDF detected, size: {file_size / (1024*1024):.1f} MB")

                # 大文件强制分页处理
                if file_size > self.pdf_force_page_ocr_size:
                    self.log(
                        f"Large PDF file (>{self.pdf_force_page_ocr_size/(1024*1024):.0f}MB), using page-by-page OCR..."
                    )
                    result_data = self._ocr_pdf_pages(input_path, progress_callback)
                else:
                    # 尝试原生解析
                    self.log("Attempting native PDF text extraction...")
                    result_data = self._extract_pdf_native_result(input_path)

                    if not result_data:
                        self.log("No native text found, switching to OCR mode...")
                        result_data = self._ocr_pdf_pages(input_path, progress_callback)
                    elif self._should_ocr_pdf_pages(result_data):
                        self.log(
                            "Native PDF text coverage seems incomplete, running OCR pages."
                        )
                        ocr_result = self._ocr_pdf_pages(input_path, progress_callback)
                        result_data = self._merge_pdf_results(result_data, ocr_result)
            else:
                # 图片文件也检查大小
                file_size = os.path.getsize(input_path)
                if file_size > self.max_upload_size:
                    self.log(
                        f"Large image file ({file_size / (1024*1024):.1f} MB), compressing before upload..."
                    )

                job_id = self.submit_async_task(input_path)
                full_result = self.poll_async_task(job_id, progress_callback)
                result_data = self._extract_result_data(full_result)

            output_path = None
            if format_type == "Word":
                output_path = os.path.join(output_dir, f"{filename}.docx")
                self.convert_to_word(result_data, output_path)
            elif format_type == "Excel":
                output_path = os.path.join(output_dir, f"{filename}.xlsx")
                self.convert_to_excel(result_data, output_path)
            elif format_type == "Txt":
                output_path = os.path.join(output_dir, f"{filename}_converted.txt")
                self.convert_to_txt(result_data, output_path)
            else:
                raise ValueError(f"Unsupported format_type: {format_type!r}")

            self.log(f"Success! Saved to {output_path}")
            return {
                "result_data": result_data,
                "output_path": output_path,
                "format_type": format_type,
            }

        except Exception as e:
            self.log(f"Error: {str(e)}")
            raise

    @staticmethod
    def _find_key_recursive(obj, target_key):
        if isinstance(obj, dict):
            if target_key in obj:
                return obj[target_key]
            for v in obj.values():
                result = SaddleEngine._find_key_recursive(v, target_key)
                if result is not None:
                    return result
        elif isinstance(obj, list):
            for item in obj:
                result = SaddleEngine._find_key_recursive(item, target_key)
                if result is not None:
                    return result
        return None

    def _extract_result_data(self, full_result):
        result_data = None
        if isinstance(full_result, dict):
            result_url_obj = full_result.get("data", {}).get(
                "resultUrl"
            ) or full_result.get("resultUrl")
            json_url = None
            if result_url_obj and isinstance(result_url_obj, dict):
                json_url = result_url_obj.get("jsonUrl") or result_url_obj.get("url")
            elif isinstance(result_url_obj, str):
                json_url = result_url_obj
            if json_url:
                json_url = json_url.strip().strip("`").strip().strip('"').strip("'")
                self.log(f"Downloading result from: {json_url[:50]}...")
                try:
                    json_resp = requests.get(json_url, verify=False, timeout=60)
                    if json_resp.status_code == 200:
                        parsed = None
                        try:
                            parsed = json_resp.json()
                        except json.JSONDecodeError:
                            text = json_resp.text.strip()
                            if text:
                                lines = [
                                    line for line in text.split("\n") if line.strip()
                                ]
                                parsed_items = []
                                for line in lines:
                                    try:
                                        parsed_items.append(json.loads(line))
                                    except Exception:
                                        continue
                                if parsed_items:
                                    parsed = parsed_items
                        if parsed is not None:
                            result_data = parsed
                    else:
                        self.log(
                            f"Warning: Failed to download result JSON. HTTP {json_resp.status_code}"
                        )
                except Exception as e:
                    self.log(f"Warning: Error downloading result JSON: {e}")
        if not result_data:
            if isinstance(full_result, dict):
                self.log("No resultUrl found in response, using embedded result.")
                result_data = (
                    full_result.get("data", {}).get("result")
                    or full_result.get("result")
                    or full_result
                )
            else:
                result_data = full_result
        # If result_data is a list (e.g. JSONL), merge layoutParsingResults from all items
        if isinstance(result_data, list):
            merged = {"layoutParsingResults": []}
            for item in result_data:
                if not isinstance(item, dict):
                    continue
                item_results = self._find_key_recursive(item, "layoutParsingResults")
                if item_results and isinstance(item_results, list):
                    merged["layoutParsingResults"].extend(item_results)
            if merged["layoutParsingResults"]:
                return merged

        # Try to find layoutParsingResults using recursive search
        found = self._find_key_recursive(result_data, "layoutParsingResults")
        if found is not None:
            # Found directly — wrap in expected structure
            if isinstance(result_data, dict) and "layoutParsingResults" in result_data:
                return result_data
            # Search in full_result as fallback
            found_full = self._find_key_recursive(full_result, "layoutParsingResults")
            if found_full is not None:
                return {"layoutParsingResults": found_full} if isinstance(found_full, list) else found_full
            return result_data

        # Last resort: search full_result
        found_full = self._find_key_recursive(full_result, "layoutParsingResults")
        if found_full is not None:
            return {"layoutParsingResults": found_full} if isinstance(found_full, list) else found_full

        self.log("Warning: Could not find 'layoutParsingResults', using raw result.")
        return {"layoutParsingResults": [{"markdown": {"text": str(result_data)}}]}

    def _extract_pdf_native_result(self, file_path):
        try:
            import fitz
        except Exception as e:
            self.log(f"PDF native parser unavailable: {e}")
            return None
        doc = None
        try:
            doc = fitz.open(file_path)
        except Exception as e:
            self.log(f"PDF open failed: {e}")
            return None
        try:
            total_chars = 0
            page_results = []
            for page_index in range(len(doc)):
                page = doc.load_page(page_index)
                blocks = page.get_text("blocks") or []
                parsing_res_list = []
                for idx, b in enumerate(blocks):
                    if len(b) < 5:
                        continue
                    x0, y0, x1, y1, text = b[:5]
                    text = str(text).strip()
                    if not text:
                        continue
                    total_chars += len(text)
                    parsing_res_list.append(
                        {
                            "block_label": "text",
                            "block_content": text,
                            "block_bbox": [x0, y0, x1, y1],
                            "block_order": idx,
                        }
                    )
                page_rect = getattr(page, "rect", None)
                page_width = getattr(page_rect, "width", None) or 1200
                page_height = getattr(page_rect, "height", None) or 0
                markdown_text = ""
                if parsing_res_list:
                    entries = []
                    for idx, b in enumerate(parsing_res_list):
                        entry = self._build_layout_entry(
                            {
                                "label": "text",
                                "content": b["block_content"],
                                "bbox": b["block_bbox"],
                                "order": b.get("block_order"),
                                "index": idx,
                            }
                        )
                        if entry.get("has_bbox") and entry.get("text"):
                            entries.append(entry)
                    if entries:
                        lines = self._layout_entries_to_lines(entries, page_width)
                        markdown_text = "\n".join(lines)
                    if not markdown_text:
                        markdown_text = "\n".join(
                            [b["block_content"] for b in parsing_res_list]
                        )
                page_results.append(
                    {
                        "markdown": {"text": markdown_text},
                        "prunedResult": {
                            "parsing_res_list": parsing_res_list,
                            "width": page_width,
                            "height": page_height,
                        },
                    }
                )
        finally:
            if doc:
                try:
                    doc.close()
                except Exception:
                    pass
        if not page_results:
            return None
        avg_chars = total_chars / max(1, len(page_results))
        if (
            total_chars < self.pdf_text_min_chars
            and avg_chars < self.pdf_text_min_avg_chars
        ):
            return None
        return {"layoutParsingResults": page_results}

    def _render_pdf_pages(self, file_path):
        try:
            import fitz
        except Exception as e:
            self.log(f"PDF render unavailable: {e}")
            return []
        pages = []
        doc = None
        try:
            doc = fitz.open(file_path)
            scale = float(self.pdf_render_dpi) / 72.0
            mat = fitz.Matrix(scale, scale)
            for page_index in range(len(doc)):
                page = doc.load_page(page_index)
                pix = page.get_pixmap(matrix=mat, alpha=False)
                img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                pages.append(img)
        except Exception as e:
            self.log(f"PDF render failed: {e}")
        finally:
            if doc:
                try:
                    doc.close()
                except Exception:
                    pass
        return pages

    def _ocr_pdf_pages(self, file_path, progress_callback=None):
        pages = self._render_pdf_pages(file_path)
        if not pages:
            raise Exception("PDF render failed or no pages found.")

        total = len(pages)
        base_name = os.path.splitext(os.path.basename(file_path))[0]
        self.log(f"Processing {total} pages with concurrent workers...")

        def process_page(idx, img):
            page_num = idx + 1
            page_tag = f"{base_name}_page_{page_num}"
            self.log(f"Processing page {page_num}/{total}...")
            upload_name, data, mime_type = self._prepare_upload_image(
                img, page_tag, pdf_mode=True
            )
            job_id = self._submit_async_task_bytes(upload_name, data, mime_type)
            full_result = self.poll_async_task(job_id)
            page_result = self._extract_result_data(full_result)
            return page_num, page_result

        merged = {"layoutParsingResults": []}
        completed_count = 0
        failed_pages = []
        max_workers = min(3, total)

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_map = {
                executor.submit(process_page, idx, img): idx
                for idx, img in enumerate(pages)
            }
            for future in as_completed(future_map):
                completed_count += 1
                if progress_callback:
                    progress_callback(min(90, 5 + int((completed_count / max(1, total)) * 85)))
                try:
                    page_num, page_result = future.result()
                    if page_result and page_result.get("layoutParsingResults"):
                        merged["layoutParsingResults"].extend(
                            page_result["layoutParsingResults"]
                        )
                        self.log(f"Page {page_num}/{total} completed successfully")
                    else:
                        self.log(f"Warning: Page {page_num}/{total} returned empty result")
                except Exception as e:
                    page_idx = future_map[future]
                    failed_pages.append(page_idx + 1)
                    self.log(f"Error processing page {page_idx + 1}/{total}: {e}")

        if failed_pages:
            self.log(f"Warning: {len(failed_pages)} page(s) failed: {failed_pages}")

        if not merged["layoutParsingResults"]:
            raise Exception("PDF OCR returned empty result for all pages.")

        self.log(
            f"Successfully processed {len(merged['layoutParsingResults'])} page(s)"
        )
        return merged

    def _get_pdf_text_coverage(self, pruned_result):
        if not pruned_result:
            return 0.0
        height = pruned_result.get("height") or 0
        if not height:
            return 0.0
        max_y2 = 0.0
        for b in pruned_result.get("parsing_res_list", []):
            if not isinstance(b, dict):
                continue
            bbox = b.get("block_bbox") or b.get("bbox")
            if not bbox or len(bbox) < 4:
                continue
            max_y2 = max(max_y2, float(bbox[3]))
        if max_y2 <= 0:
            return 0.0
        return max(0.0, min(1.0, max_y2 / float(height)))

    def _should_ocr_pdf_pages(self, native_result):
        pages = native_result.get("layoutParsingResults", [])
        for page in pages:
            pruned = page.get("prunedResult") or page.get("pruned_result")
            coverage = self._get_pdf_text_coverage(pruned)
            if coverage and coverage < self.pdf_text_coverage_threshold:
                return True
        return False

    def _merge_pdf_results(self, native_result, ocr_result):
        native_pages = native_result.get("layoutParsingResults", [])
        ocr_pages = ocr_result.get("layoutParsingResults", [])
        if not native_pages:
            return ocr_result
        if not ocr_pages:
            return native_result
        merged_pages = []
        total = max(len(native_pages), len(ocr_pages))
        for idx in range(total):
            native_page = native_pages[idx] if idx < len(native_pages) else None
            ocr_page = ocr_pages[idx] if idx < len(ocr_pages) else None
            if not native_page:
                merged_pages.append(ocr_page)
                continue
            pruned = native_page.get("prunedResult") or native_page.get("pruned_result")
            coverage = self._get_pdf_text_coverage(pruned)
            if ocr_page and coverage and coverage < self.pdf_text_coverage_threshold:
                self.log(
                    f"PDF page {idx + 1} text coverage {coverage:.2f}, using OCR page."
                )
                merged_pages.append(ocr_page)
            else:
                merged_pages.append(native_page)
        return {"layoutParsingResults": merged_pages}

    def convert_to_txt(self, result, output_path):
        self.log("Extracting text...")
        try:
            all_text = []
            parsing_results = result.get("layoutParsingResults", [])
            header_keys, footer_keys = self._build_header_footer_keys(parsing_results)
            if parsing_results:
                for item in parsing_results:
                    if not isinstance(item, dict):
                        continue
                    markdown_text = item.get("markdown", {}).get("text", "")
                    pruned = item.get("prunedResult") or item.get("pruned_result")
                    page_parts = []
                    text_set = set()
                    if pruned and pruned.get("parsing_res_list"):
                        prefer_html_table = (
                            "<table" in markdown_text or "<div" in markdown_text
                        )
                        layout_entries, fallback_entries = self._extract_layout_entries(
                            pruned
                        )
                        if layout_entries:
                            page_width = (
                                pruned.get("width")
                                or max(e["x2"] for e in layout_entries)
                                or 1200
                            )
                            blocks = self._layout_entries_to_structured_items(
                                layout_entries,
                                page_width,
                                (header_keys, footer_keys),
                                prefer_html_table,
                            )
                            for block in blocks:
                                if block["type"] == "table":
                                    for tline in self._table_content_to_lines(
                                        block.get("content")
                                    ):
                                        norm = self._normalize_line_key(tline)
                                        if not norm or norm in text_set:
                                            continue
                                        text_set.add(norm)
                                        page_parts.append(tline)
                                    continue
                                text = block.get("text", "")
                                norm = self._normalize_line_key(text)
                                if not norm or norm in text_set:
                                    continue
                                text_set.add(norm)
                                page_parts.append(text)
                        if prefer_html_table and markdown_text:
                            for btype, content in self._iter_html_blocks(markdown_text):
                                if btype != "table":
                                    continue
                                for tline in self._html_table_to_markdown_lines(
                                    content
                                ):
                                    norm = self._normalize_line_key(tline)
                                    if not norm or norm in text_set:
                                        continue
                                    text_set.add(norm)
                                    page_parts.append(tline)
                        for e in fallback_entries:
                            text = e.get("text", "")
                            norm = self._normalize_line_key(text)
                            if not norm or norm in text_set:
                                continue
                            text_set.add(norm)
                            page_parts.append(text)
                    if markdown_text and not page_parts:
                        if "<table" in markdown_text or "<div" in markdown_text:
                            for btype, content in self._iter_html_blocks(markdown_text):
                                if btype == "table":
                                    for tline in self._html_table_to_markdown_lines(
                                        content
                                    ):
                                        norm = self._normalize_line_key(tline)
                                        if not norm or norm in text_set:
                                            continue
                                        text_set.add(norm)
                                        page_parts.append(tline)
                                    continue
                                for line in self._html_to_lines(content):
                                    norm = self._normalize_line_key(line)
                                    if not norm or norm in text_set:
                                        continue
                                    text_set.add(norm)
                                    page_parts.append(line)
                        else:
                            for line in markdown_text.split("\n"):
                                line = line.strip()
                                if not line:
                                    continue
                                if line.startswith("|") or re.match(
                                    r"!\[.*?\]\((.*?)\)", line
                                ):
                                    continue
                                norm = self._normalize_line_key(line)
                                if norm in text_set:
                                    continue
                                text_set.add(norm)
                                page_parts.append(line)
                    if page_parts:
                        all_text.append("\n".join(page_parts))
            else:
                all_text.append(str(result))

            full_text = "\n\n--- Page Break ---\n\n".join(all_text)

            with open(output_path, "w", encoding="utf-8") as f:
                f.write(full_text)
        except Exception as e:
            raise Exception(f"Failed to save TXT: {e}")

    def convert_to_word(self, result, output_path):
        self.log("Generating Word document...")
        doc = Document()

        parsing_results = result.get("layoutParsingResults", [])
        if not parsing_results:
            # Fallback if structure is different
            self.log("Warning: Unexpected result structure, dumping raw result.")
            doc.add_paragraph(str(result))
            doc.save(output_path)
            return
        header_keys, footer_keys = self._build_header_footer_keys(parsing_results)

        last_table_info = None

        for page_idx, item in enumerate(parsing_results):
            try:
                markdown_text = item.get("markdown", {}).get("text", "")
            except AttributeError:
                continue

            if not markdown_text:
                continue

            # Cross-page table detection: check if this page starts with a
            # table that continues from the previous page
            current_table_info = self._extract_table_info(markdown_text)
            is_continuation = False
            if (last_table_info and current_table_info
                    and current_table_info["col_count"] == last_table_info["col_count"]
                    and current_table_info["has_separator"]
                    and current_table_info["header_text"] == last_table_info["header_text"]):
                is_continuation = True

            if page_idx > 0 and not is_continuation:
                doc.add_page_break()

            pruned = item.get("prunedResult") or item.get("pruned_result")
            if pruned and pruned.get("parsing_res_list"):
                prefer_html_table = "<table" in markdown_text or "<div" in markdown_text
                layout_info = self._add_layout_text_to_doc(
                    doc,
                    pruned,
                    prefer_html_table=prefer_html_table,
                    header_footer_keys=(header_keys, footer_keys),
                )
                if prefer_html_table:
                    self._add_html_tables_to_doc(doc, markdown_text)
                text_set = (layout_info or {}).get("text_set", set())
                if markdown_text:
                    if "<table" in markdown_text or "<div" in markdown_text:
                        for btype, content in self._iter_html_blocks(markdown_text):
                            if btype == "table":
                                continue
                            for line in self._html_to_lines(content):
                                norm = re.sub(r"\s+", " ", line).strip().lower()
                                if not norm or norm in text_set:
                                    continue
                                text_set.add(norm)
                                doc.add_paragraph(line)
                    else:
                        for line in markdown_text.split("\n"):
                            line = line.strip()
                            if not line:
                                continue
                            if self._is_box_drawing_line(line):
                                continue
                            if line.startswith("|") or re.match(
                                r"!\[.*?\]\((.*?)\)", line
                            ):
                                continue
                            norm = re.sub(r"\s+", " ", line).strip().lower()
                            if norm in text_set:
                                continue
                            text_set.add(norm)
                            doc.add_paragraph(line)
                continue
            if "<table" in markdown_text or "<div" in markdown_text:
                self._add_html_to_doc(doc, markdown_text)
                continue

            lines = markdown_text.split("\n")
            i = 0
            while i < len(lines):
                line = lines[i].strip()

                # Image handling: ![](url)
                img_match = re.match(r"!\[.*?\]\((.*?)\)", line)
                if img_match:
                    img_url = img_match.group(1)
                    self._add_image_to_doc(doc, img_url)
                    i += 1
                    continue

                # Table handling
                if line.startswith("|"):
                    table_lines = [line]
                    i += 1
                    while i < len(lines) and lines[i].strip().startswith("|"):
                        table_lines.append(lines[i].strip())
                        i += 1
                    # Skip header rows for cross-page table continuation
                    if is_continuation and len(table_lines) >= 2:
                        table_lines = table_lines[2:]  # skip header + separator
                        is_continuation = False
                    if table_lines:
                        self._add_table_to_doc(doc, table_lines)
                    last_table_info = self._extract_table_info("\n".join(table_lines)) if table_lines else None
                    continue
                if self._is_box_drawing_line(line):
                    box_lines = [line]
                    i += 1
                    while i < len(lines) and self._is_box_drawing_line(
                        lines[i].strip()
                    ):
                        box_lines.append(lines[i].strip())
                        i += 1
                    table_lines = self._box_table_lines_to_markdown(box_lines)
                    if table_lines:
                        self._add_table_to_doc(doc, table_lines)
                    continue

                # Normal text
                if line:
                    doc.add_paragraph(line)
                    last_table_info = None
                i += 1

        doc.save(output_path)

    def _add_html_to_doc(self, doc, html_text):
        blocks = self._iter_html_blocks(html_text)
        title_used = False
        for btype, content in blocks:
            if btype == "title":
                para = doc.add_paragraph(content)
                para.alignment = 1
                run = para.runs[0] if para.runs else para.add_run(content)
                run.font.size = Pt(14)
                run.bold = True
                title_used = True
            elif btype == "table":
                self._add_html_table_block(doc, content)
            elif btype == "text":
                for line in self._html_to_lines(content):
                    para = doc.add_paragraph(line)
                    run = para.runs[0] if para.runs else para.add_run(line)
                    run.font.size = Pt(11)
        if not title_used:
            pass

    def _strip_html(self, text):
        cleaned = re.sub(r"<[^>]+>", "", text)
        return html.unescape(cleaned).strip()

    def _add_html_tables_to_doc(self, doc, html_text):
        blocks = self._iter_html_blocks(html_text)
        for btype, content in blocks:
            if btype != "table":
                continue
            self._add_html_table_block(doc, content)

    def _add_layout_text_to_doc(
        self, doc, pruned_result, prefer_html_table=False, header_footer_keys=None
    ):
        layout_entries, fallback_entries = self._extract_layout_entries(pruned_result)
        if not layout_entries and not fallback_entries:
            return {"has_table": False, "used_order": False}
        has_table = any(e.get("label") == "table" for e in layout_entries) or any(
            e.get("label") == "table" for e in fallback_entries
        )
        used_order = False
        text_set = set()
        if layout_entries:
            page_width = (
                pruned_result.get("width")
                or max(e["x2"] for e in layout_entries)
                or 1200
            )
            blocks = self._layout_entries_to_structured_items(
                layout_entries, page_width, header_footer_keys, prefer_html_table
            )
            for block in blocks:
                if block["type"] == "table":
                    self._add_table_block_to_doc(doc, block["content"])
                    continue
                if block["type"] == "title":
                    self._add_title_to_doc(
                        doc,
                        block["text"],
                        block.get("level"),
                        block.get("center", True),
                    )
                else:
                    self._add_paragraph_to_doc(doc, block["text"])
                key = self._normalize_line_key(block.get("text"))
                if key:
                    text_set.add(key)
        if fallback_entries:
            used_order = any(e["order"] is not None for e in fallback_entries)
            fallback_entries.sort(key=lambda e: (e["order_sort"], e["index"]))
            for e in fallback_entries:
                label = e["label"]
                if label == "table":
                    if prefer_html_table:
                        continue
                    self._add_table_block_to_doc(doc, e["content"])
                    continue
                if label == "title":
                    self._add_title_to_doc(doc, e["text"], 2, True)
                elif e["text"]:
                    self._add_paragraph_to_doc(doc, e["text"])
                key = self._normalize_line_key(e.get("text"))
                if key:
                    text_set.add(key)
        return {"has_table": has_table, "used_order": used_order, "text_set": text_set}

    def _build_layout_entry(self, block):
        bbox = block.get("bbox")
        x1 = y1 = x2 = y2 = 0
        has_bbox = False
        if bbox and len(bbox) >= 4:
            x1, y1, x2, y2 = bbox[:4]
            has_bbox = True
        height = max(1, y2 - y1) if has_bbox else 1
        y_center = (y1 + y2) / 2.0 if has_bbox else 0
        text = self._normalize_block_text(block.get("content"))
        try:
            order_val = float(block.get("order"))
        except Exception:
            order_val = 1e12
        return {
            "label": block.get("label"),
            "content": block.get("content"),
            "text": text,
            "bbox": bbox,
            "x": x1,
            "y": y_center,
            "h": height,
            "x2": x2,
            "y1": y1,
            "y2": y2,
            "order": block.get("order"),
            "order_sort": order_val,
            "index": block.get("index", 0),
            "has_bbox": has_bbox,
        }

    def _extract_layout_entries(self, pruned_result):
        raw_blocks = []
        for idx, b in enumerate(pruned_result.get("parsing_res_list", [])):
            if not isinstance(b, dict):
                continue
            label = b.get("block_label") or "text"
            content = b.get("block_content")
            if content is None:
                continue
            bbox = b.get("block_bbox") or b.get("bbox")
            if content == "" and not bbox:
                continue
            order = b.get("block_order")
            raw_blocks.append(
                {
                    "label": label,
                    "content": content,
                    "bbox": bbox,
                    "order": order,
                    "index": idx,
                }
            )
        layout_entries = []
        fallback_entries = []
        for b in raw_blocks:
            entry = self._build_layout_entry(b)
            if entry["has_bbox"]:
                layout_entries.append(entry)
            else:
                fallback_entries.append(entry)
        return layout_entries, fallback_entries

    def _normalize_block_text(self, content):
        if content is None:
            return ""
        if isinstance(content, list):
            parts = []
            for c in content:
                piece = str(c).replace("\n", " ").strip()
                piece = self._normalize_checkbox_text(piece)
                if piece:
                    parts.append(piece)
            return " ".join(parts)
        return self._normalize_checkbox_text(str(content).replace("\n", " ").strip())

    def _normalize_line_key(self, text):
        normalized = re.sub(r"\s+", " ", str(text)).strip().lower()
        return self._normalize_checkbox_text(normalized)

    def _normalize_checkbox_text(self, text):
        if not text:
            return text
        value = str(text)
        value = re.sub(r"\[\s*\]", "☐", value)
        value = re.sub(r"\[\s*[xXvV√✓]\s*\]", "☑", value)
        value = re.sub(r"\(\s*\)", "○", value)
        value = re.sub(r"\(\s*[xXvV√✓•●]\s*\)", "●", value)
        value = value.replace("□", "☐").replace("■", "☑")
        value = (
            value.replace("◯", "○")
            .replace("◎", "●")
            .replace("◉", "●")
            .replace("◌", "○")
            .replace("◍", "●")
        )
        value = re.sub(r"[_‾—–\-─━]{4,}", "________", value)
        return value

    def _bbox_overlap(self, bbox_a, bbox_b, min_ratio=0.3):
        if not bbox_a or not bbox_b:
            return False
        ax1, ay1, ax2, ay2 = bbox_a[:4]
        bx1, by1, bx2, by2 = bbox_b[:4]
        inter_x1 = max(ax1, bx1)
        inter_y1 = max(ay1, by1)
        inter_x2 = min(ax2, bx2)
        inter_y2 = min(ay2, by2)
        if inter_x2 <= inter_x1 or inter_y2 <= inter_y1:
            return False
        inter_area = (inter_x2 - inter_x1) * (inter_y2 - inter_y1)
        area_a = max(1, (ax2 - ax1) * (ay2 - ay1))
        area_b = max(1, (bx2 - bx1) * (by2 - by1))
        min_area = max(1, min(area_a, area_b))
        if inter_area / min_area >= min_ratio:
            return True
        cx = (ax1 + ax2) / 2.0
        cy = (ay1 + ay2) / 2.0
        return bx1 <= cx <= bx2 and by1 <= cy <= by2

    def _filter_entries_by_tables(self, entries, table_entries):
        table_boxes = [e["bbox"] for e in table_entries if e.get("bbox")]
        if not table_boxes:
            return entries
        filtered = []
        for e in entries:
            if not e.get("bbox"):
                filtered.append(e)
                continue
            if any(self._bbox_overlap(e["bbox"], tbox) for tbox in table_boxes):
                continue
            filtered.append(e)
        return filtered

    def _layout_entries_to_line_items(self, entries, page_width):
        if not entries:
            return []
        lines = self._group_layout_entries(entries)
        col_width = max(6.0, float(page_width) / 120.0)
        items = []
        for line in lines:
            if not line:
                continue
            text = self._build_text_line(line, col_width)
            x1 = min(e["x"] for e in line)
            x2 = max(e["x2"] for e in line)
            y1 = min(e.get("y1", e["y"]) for e in line)
            y2 = max(e.get("y2", e["y"]) for e in line)
            h = max(1, y2 - y1)
            line_frame = False
            width = max(1, x2 - x1)
            if text:
                stripped = re.sub(r"\s+", "", text)
                if stripped:
                    line_chars = len(re.findall(r"[_‾—–\-\u2500\u2501]", stripped))
                    ratio = line_chars / max(1, len(stripped))
                    if (
                        ratio >= 0.75
                        and width >= page_width * 0.5
                        and h <= max(3, page_width * 0.01)
                    ):
                        line_frame = True
            else:
                if (width >= page_width * 0.6 and h <= max(2, page_width * 0.006)) or (
                    width >= page_width * 0.8 and h <= max(3, page_width * 0.01)
                ):
                    line_frame = True
                else:
                    continue
            items.append(
                {
                    "text": text,
                    "x1": x1,
                    "x2": x2,
                    "y1": y1,
                    "y2": y2,
                    "h": h,
                    "entries": line,
                    "line_frame": line_frame,
                }
            )
        items.sort(key=lambda i: (i["y1"], i["x1"]))
        return items

    def _median_height(self, items):
        heights = sorted(
            i["h"] for i in items if i.get("h") and str(i.get("text", "")).strip()
        )
        if not heights:
            return 12
        return heights[len(heights) // 2]

    def _get_title_level(self, line, median_height, page_width):
        text = str(line.get("text", "")).strip()
        if not text or len(text) > 80:
            return 0
        h = line.get("h") or median_height
        x1 = line.get("x1", 0)
        x2 = line.get("x2", 0)
        center = (x1 + x2) / 2.0
        width = max(1.0, x2 - x1)
        width_ratio = width / max(1.0, page_width)
        centered = abs(center - page_width / 2.0) <= page_width * 0.08
        if h >= median_height * 1.8:
            return 1
        if (
            centered
            and width_ratio >= 0.45
            and h >= median_height * 1.3
            and len(text) <= 45
        ):
            return 1
        if centered and h >= median_height * 1.4 and len(text) <= 40:
            return 1
        if h >= median_height * 1.5:
            return 2
        if (
            centered
            and width_ratio >= 0.4
            and h >= median_height * 1.15
            and len(text) <= 50
        ):
            return 2
        if centered and h >= median_height * 1.2 and len(text) <= 45:
            return 2
        if h >= median_height * 1.25:
            return 3
        if centered and h >= median_height * 1.05 and len(text) <= 55:
            return 3
        if len(text) <= 30 and h >= median_height * 1.05:
            return 4
        return 0

    def _is_title_line(self, line, median_height, page_width):
        return self._get_title_level(line, median_height, page_width) > 0

    def _merge_line_texts(self, lines):
        merged = ""
        for line in lines:
            text = str(line.get("text", "")).strip()
            if not text:
                continue
            if not merged:
                merged = text
                continue
            if merged.endswith("-") and len(merged) > 1:
                merged = merged[:-1] + text
                continue
            prev_last = merged[-1]
            next_first = text[0]
            if re.search(r"[\u4e00-\u9fff]", prev_last) or re.search(
                r"[\u4e00-\u9fff]", next_first
            ):
                sep = ""
            else:
                sep = " "
            merged = merged + sep + text
        return merged

    def _is_form_line(self, text):
        stripped = str(text or "").strip()
        if not stripped:
            return False
        if re.search(r"[_]{3,}", stripped):
            return True
        if re.search(r"[□☑√✔✗✘]", stripped):
            return True
        if stripped.endswith((":", "：")):
            return True
        if re.search(r"[?？]", stripped):
            return True
        if re.match(r"^([0-9]+\.|[A-Za-z]\.|[IVXLCDM]+\.)\s+", stripped):
            return True
        if re.match(r"^(I|II|III|IV|V|VI|VII|VIII|IX|X)\.\s+", stripped):
            return True
        return False

    def _should_break_paragraph(self, prev_line, line, median_height):
        gap = line["y1"] - prev_line["y2"]
        indent = line["x1"] - prev_line["x1"]
        if gap > max(median_height * 0.9, 6) or indent > median_height * 0.6:
            return True
        if self._is_form_line(prev_line.get("text")) or self._is_form_line(
            line.get("text")
        ):
            return True
        return False

    def _layout_entries_to_structured_items(
        self, entries, page_width, header_footer_keys=None, prefer_html_table=False
    ):
        header_keys, footer_keys = header_footer_keys or (set(), set())
        table_entries = [e for e in entries if e["label"] == "table"]
        text_entries = [e for e in entries if e["label"] != "table"]
        if table_entries:
            text_entries = self._filter_entries_by_tables(text_entries, table_entries)
        if prefer_html_table:
            table_entries = []
        title_entries = [e for e in text_entries if e["label"] == "title" and e["text"]]
        body_entries = [e for e in text_entries if e["label"] != "title" and e["text"]]
        line_items = self._layout_entries_to_line_items(body_entries, page_width)
        line_items = self._dedup_line_items(line_items)
        line_items = self._order_line_items(line_items, page_width)
        median_height = self._median_height(line_items)
        ordered = []
        for line in line_items:
            key = self._normalize_line_key(line["text"])
            if key and (key in header_keys or key in footer_keys):
                continue
            title_level = self._get_title_level(line, median_height, page_width)
            center = (line.get("x1", 0) + line.get("x2", 0)) / 2.0
            centered = abs(center - page_width / 2.0) <= page_width * 0.08
            if title_level > 0:
                ordered.append(
                    {
                        "type": "title",
                        "top": line["y1"],
                        "x": line["x1"],
                        "text": line["text"],
                        "level": title_level,
                        "center": centered,
                    }
                )
            elif self._is_box_line_item(line, median_height, page_width):
                ordered.append(
                    {
                        "type": "box_table_line",
                        "top": line["y1"],
                        "x": line["x1"],
                        "line": line,
                    }
                )
            else:
                ordered.append(
                    {"type": "line", "top": line["y1"], "x": line["x1"], "line": line}
                )
        for e in title_entries:
            key = self._normalize_line_key(e["text"])
            if key and (key in header_keys or key in footer_keys):
                continue
            title_line = {
                "text": e["text"],
                "h": e.get("h"),
                "x1": e.get("x", 0),
                "x2": e.get("x2", e.get("x", 0)),
            }
            title_level = self._get_title_level(title_line, median_height, page_width)
            center = (title_line.get("x1", 0) + title_line.get("x2", 0)) / 2.0
            centered = abs(center - page_width / 2.0) <= page_width * 0.08
            if title_level <= 0:
                title_level = 3
            ordered.append(
                {
                    "type": "title",
                    "top": e.get("y1", e["y"]),
                    "x": e.get("x", 0),
                    "text": e["text"],
                    "level": title_level,
                    "center": centered,
                }
            )
        for e in table_entries:
            ordered.append(
                {
                    "type": "table",
                    "top": e.get("y1", e["y"]),
                    "x": e.get("x", 0),
                    "content": e["content"],
                }
            )
        ordered.sort(key=lambda item: (item["top"], item.get("x", 0)))
        blocks = []
        buffer_lines = []
        box_lines = []
        prev_line = None
        for item in ordered:
            if item["type"] == "box_table_line":
                box_lines.append(item["line"]["text"])
                continue
            if box_lines:
                table_lines = self._box_table_lines_to_markdown(box_lines)
                if table_lines:
                    blocks.append({"type": "table", "content": table_lines})
                else:
                    for bl in box_lines:
                        text = bl["text"] if isinstance(bl, dict) else bl
                        blocks.append({"type": "paragraph", "text": text})
                box_lines = []
            if item["type"] == "line":
                line = item["line"]
                if prev_line and self._should_break_paragraph(
                    prev_line, line, median_height
                ):
                    if buffer_lines:
                        blocks.append(
                            {
                                "type": "paragraph",
                                "text": self._merge_line_texts(buffer_lines),
                            }
                        )
                        buffer_lines = []
                buffer_lines.append(line)
                prev_line = line
                continue
            if buffer_lines:
                blocks.append(
                    {"type": "paragraph", "text": self._merge_line_texts(buffer_lines)}
                )
                buffer_lines = []
                prev_line = None
            if item["type"] == "title":
                blocks.append(
                    {
                        "type": "title",
                        "text": item["text"],
                        "level": item.get("level"),
                        "center": item.get("center"),
                    }
                )
            elif item["type"] == "table":
                blocks.append({"type": "table", "content": item["content"]})
        if buffer_lines:
            blocks.append(
                {"type": "paragraph", "text": self._merge_line_texts(buffer_lines)}
            )
        if box_lines:
            table_lines = self._box_table_lines_to_markdown(box_lines)
            if table_lines:
                blocks.append({"type": "table", "content": table_lines})
            else:
                for bl in box_lines:
                    text = bl["text"] if isinstance(bl, dict) else bl
                    blocks.append({"type": "paragraph", "text": text})
        return blocks

    def _is_box_line_item(self, line, median_height, page_width):
        if line.get("line_frame"):
            return True
        text = str(line.get("text", "")).strip()
        if self._is_box_drawing_line(text):
            return True
        width = max(1, line.get("x2", 0) - line.get("x1", 0))
        h = line.get("h") or median_height
        if not text:
            if width >= page_width * 0.7 and h <= median_height * 0.5:
                return True
            return False
        stripped = re.sub(r"\s+", "", text)
        line_chars = len(re.findall(r"[_‾—–\-\u2500\u2501]", stripped))
        ratio = line_chars / max(1, len(stripped))
        if ratio >= 0.6 and width >= page_width * 0.5 and h <= median_height * 0.7:
            return True
        if ratio >= 0.75 and h <= median_height * 0.85:
            return True
        if (
            stripped
            and re.fullmatch(r"[_‾—–\-\u2500\u2501]+", stripped)
            and width >= page_width * 0.35
        ):
            return True
        return False

    def _is_box_drawing_line(self, text):
        if not text:
            return False
        sample = str(text)
        if not re.search(r"[┌┐└┘┬┴┼│║╔╗╚╝╦╩╬]", sample):
            return False
        total = len(sample)
        if total == 0:
            return False
        box_count = len(re.findall(r"[┌┐└┘┬┴┼│║╔╗╚╝╦╩╬─━]", sample))
        return (box_count / total) >= 0.15

    def _box_table_lines_to_markdown(self, lines):
        rows = []
        for line in lines:
            text = line["text"] if isinstance(line, dict) else str(line)
            if not re.search(r"[│║|+]", text):
                continue
            if re.fullmatch(r"[\s\-\u2500\u2501\+]+", text):
                continue
            if re.search(r"[│║|]", text):
                parts = re.split(r"[│║|]", text)
            else:
                parts = re.split(r"\+", text)
            if parts and parts[0].strip() == "":
                parts = parts[1:]
            if parts and parts[-1].strip() == "":
                parts = parts[:-1]
            cells = [p.strip() for p in parts]
            if cells:
                rows.append(cells)
        if not rows:
            return []
        max_cols = max(len(r) for r in rows)
        normalized = []
        for r in rows:
            if len(r) < max_cols:
                r = r + [""] * (max_cols - len(r))
            normalized.append(r[:max_cols])
        lines_out = []
        for row in normalized:
            lines_out.append("| " + " | ".join(row) + " |")
        return lines_out

    def _dedup_line_items(self, line_items):
        if not line_items:
            return line_items
        seen = {}
        filtered = []
        for line in line_items:
            key = self._normalize_line_key(line.get("text"))
            if not key:
                if line.get("line_frame"):
                    filtered.append(line)
                continue
            y1 = line.get("y1", 0)
            prev = seen.get(key)
            if prev is not None and abs(y1 - prev) <= max(6, line.get("h", 12) * 0.6):
                continue
            seen[key] = y1
            filtered.append(line)
        return filtered

    def _split_columns(self, line_items, page_width):
        if len(line_items) < 6:
            return [line_items]
        centers = sorted(((l["x1"] + l["x2"]) / 2.0) for l in line_items)
        if len(centers) < 2:
            return [line_items]
        heights = sorted(l["h"] for l in line_items if l.get("h"))
        median_h = heights[len(heights) // 2] if heights else 12
        min_gap = max(page_width * 0.06, median_h * 3)
        gaps = [centers[i] - centers[i - 1] for i in range(1, len(centers))]
        median_gap = sorted(gaps)[len(gaps) // 2] if gaps else min_gap
        gap_threshold = max(min_gap, median_gap * 2.2)
        boundaries = []
        for i in range(1, len(centers)):
            gap = centers[i] - centers[i - 1]
            if gap >= gap_threshold:
                boundaries.append((centers[i - 1] + centers[i]) / 2.0)
        spans = sorted(((l["x1"], l["x2"]) for l in line_items), key=lambda s: s[0])
        running_max = None
        for x1, x2 in spans:
            if running_max is None:
                running_max = x2
                continue
            gap = x1 - running_max
            if gap >= gap_threshold:
                boundaries.append((running_max + x1) / 2.0)
            if x2 > running_max:
                running_max = x2
        if not boundaries:
            return [line_items]
        boundaries.sort()
        merged = []
        for b in boundaries:
            if not merged or abs(b - merged[-1]) > gap_threshold * 0.5:
                merged.append(b)
        boundaries = merged
        columns = [[] for _ in range(len(boundaries) + 1)]
        for line in line_items:
            center = (line["x1"] + line["x2"]) / 2.0
            idx = 0
            while idx < len(boundaries) and center > boundaries[idx]:
                idx += 1
            columns[idx].append(line)
        min_lines = max(2, int(len(line_items) * 0.18))
        columns = [c for c in columns if len(c) >= min_lines]
        if len(columns) <= 1:
            return [line_items]
        columns.sort(key=lambda col: min(l["x1"] for l in col))
        spans = [
            (min(l["x1"] for l in col), max(l["x2"] for l in col)) for col in columns
        ]
        cross_count = 0
        for line in line_items:
            if any(line["x1"] < b < line["x2"] for b in boundaries):
                cross_count += 1
        if cross_count / max(1, len(line_items)) > 0.15:
            return [line_items]
        for i in range(1, len(spans)):
            ax1, ax2 = spans[i - 1]
            bx1, bx2 = spans[i]
            overlap = min(ax2, bx2) - max(ax1, bx1)
            if overlap > 0:
                min_width = min(ax2 - ax1, bx2 - bx1)
                if min_width > 0 and overlap / min_width >= 0.25:
                    return [line_items]
        return columns

    def _order_line_items(self, line_items, page_width):
        if not line_items:
            return line_items
        full_width = []
        column_items = []
        for line in line_items:
            width = max(1, line["x2"] - line["x1"])
            if width / max(1.0, page_width) >= 0.72:
                full_width.append(line)
            else:
                column_items.append(line)
        columns = self._split_columns(column_items, page_width)
        if len(columns) <= 1:
            return sorted(line_items, key=lambda i: (i["y1"], i["x1"]))
        columns = [sorted(col, key=lambda i: (i["y1"], i["x1"])) for col in columns]
        full_width_sorted = sorted(full_width, key=lambda i: (i["y1"], i["x1"]))
        indices = [0] * len(columns)
        ordered = []
        for fw in full_width_sorted:
            for idx, col in enumerate(columns):
                while indices[idx] < len(col) and col[indices[idx]]["y1"] <= fw["y1"]:
                    ordered.append(col[indices[idx]])
                    indices[idx] += 1
            ordered.append(fw)
        for idx, col in enumerate(columns):
            while indices[idx] < len(col):
                ordered.append(col[indices[idx]])
                indices[idx] += 1
        return ordered

    def _build_header_footer_keys(self, parsing_results):
        pages = []
        for item in parsing_results:
            if not isinstance(item, dict):
                continue
            pruned = item.get("prunedResult") or item.get("pruned_result")
            if not pruned or not pruned.get("parsing_res_list"):
                continue
            layout_entries, _ = self._extract_layout_entries(pruned)
            if not layout_entries:
                continue
            layout_entries = [e for e in layout_entries if e["label"] != "table"]
            if not layout_entries:
                continue
            page_width = (
                pruned.get("width") or max(e["x2"] for e in layout_entries) or 1200
            )
            line_items = self._layout_entries_to_line_items(layout_entries, page_width)
            height = max((l["y2"] for l in line_items), default=0)
            pages.append({"lines": line_items, "height": height})
        return self._collect_header_footer_keys(pages)

    def _collect_header_footer_keys(self, pages):
        header_counts = {}
        footer_counts = {}
        for page in pages:
            lines = page.get("lines") or []
            if not lines:
                continue
            height = page.get("height") or max((l["y2"] for l in lines), default=0)
            if not height:
                continue
            top_limit = height * 0.12
            bottom_limit = height * 0.88
            for line in lines:
                text = line.get("text", "")
                if not text or len(text) > 80:
                    continue
                key = self._normalize_line_key(text)
                if not key:
                    continue
                if line["y2"] <= top_limit:
                    header_counts[key] = header_counts.get(key, 0) + 1
                if line["y1"] >= bottom_limit:
                    footer_counts[key] = footer_counts.get(key, 0) + 1
        threshold = 2 if len(pages) >= 2 else 999
        header_keys = {k for k, v in header_counts.items() if v >= threshold}
        footer_keys = {k for k, v in footer_counts.items() if v >= threshold}
        return header_keys, footer_keys

    def _group_layout_entries(self, entries):
        heights = sorted(e["h"] for e in entries if e.get("h"))
        median_height = heights[len(heights) // 2] if heights else 12
        tolerance = max(6, int(median_height * 0.65))
        entries.sort(
            key=lambda e: (e.get("y1", e["y"]), e["x"], e["order_sort"], e["index"])
        )
        lines = []
        current = []
        current_y1 = None
        current_y2 = None
        current_center = None
        for e in entries:
            y1 = e.get("y1", e["y"])
            y2 = e.get("y2", e["y"])
            center = (y1 + y2) / 2.0
            h = max(1, y2 - y1)
            if not current:
                current = [e]
                current_y1 = y1
                current_y2 = y2
                current_center = center
                continue
            overlap = min(y2, current_y2) - max(y1, current_y1)
            overlap_ratio = overlap / max(1, min(h, current_y2 - current_y1))
            if overlap_ratio >= 0.3 or abs(center - current_center) <= tolerance:
                current.append(e)
                current_y1 = min(current_y1, y1)
                current_y2 = max(current_y2, y2)
                current_center = (current_y1 + current_y2) / 2.0
            else:
                lines.append(current)
                current = [e]
                current_y1 = y1
                current_y2 = y2
                current_center = center
        if current:
            lines.append(current)
        return lines

    def _build_text_line(self, entries, col_width):
        entries.sort(key=lambda e: (e["x"], e["order_sort"], e["index"]))
        cursor = 0
        parts = []
        for e in entries:
            text = e["text"]
            if not text:
                continue
            start = int(e["x"] / col_width)
            if start > cursor:
                parts.append(" " * (start - cursor))
                cursor = start
            parts.append(text)
            cursor += len(text)
        return "".join(parts).rstrip()

    def _add_text_line_to_doc(self, doc, entries, col_width, text_set=None):
        line = self._build_text_line(entries, col_width)
        if not line:
            return ""
        if text_set is not None:
            key = self._normalize_line_key(line)
            if key in text_set:
                return ""
            text_set.add(key)
        para = doc.add_paragraph()
        run = para.add_run(line)
        run.font.size = Pt(11)
        return line

    def _add_paragraph_to_doc(self, doc, text):
        text = str(text).strip()
        if not text:
            return
        para = doc.add_paragraph(text)
        run = para.runs[0] if para.runs else para.add_run(text)
        run.font.size = Pt(11)

    def _add_title_to_doc(self, doc, text, level=2, center=True):
        text = str(text).strip()
        if not text:
            return
        para = doc.add_paragraph(text)
        if center:
            para.alignment = 1
        run = para.runs[0] if para.runs else para.add_run(text)
        size_map = {1: 16, 2: 14, 3: 12, 4: 11, 5: 11, 6: 11}
        run.font.size = Pt(size_map.get(int(level) if level else 2, 12))
        run.bold = True

    def _add_table_block_to_doc(self, doc, content):
        if isinstance(content, str) and ("<table" in content or "<div" in content):
            self._add_html_tables_to_doc(doc, content)
            return
        lines = content if isinstance(content, list) else str(content).splitlines()
        table_lines = [str(l).strip() for l in lines if str(l).strip()]
        if table_lines:
            self._add_table_to_doc(doc, table_lines)

    def _layout_entries_to_lines(self, entries, page_width):
        if not entries:
            return []
        lines = self._group_layout_entries(entries)
        col_width = max(6.0, float(page_width) / 120.0)
        output = []
        for line in lines:
            line_text = self._build_text_line(line, col_width)
            if line_text:
                output.append(line_text)
        return output

    def _add_html_table_block(self, doc, table_html):
        table_rows, max_cols, col_weights = self._parse_html_table(table_html)
        if not table_rows:
            return
        table = doc.add_table(rows=len(table_rows), cols=max_cols)
        table.style = "Table Grid"
        table.autofit = False
        total_width = Inches(6.3)
        font_size = Pt(9.5) if max_cols >= 12 else Pt(10.5)
        weight_sum = sum(col_weights) if sum(col_weights) > 0 else max_cols
        for i in range(max_cols):
            table.columns[i].width = int(total_width * (col_weights[i] / weight_sum))
        for r_idx, row_data in enumerate(table_rows):
            col_idx = 0
            for cell in row_data:
                if col_idx >= max_cols:
                    break
                if cell.get("skip"):
                    col_idx += cell["colspan"]
                    continue
                target_cell = table.cell(r_idx, col_idx)
                span = cell["colspan"]
                rowspan = cell.get("rowspan", 1)
                if (
                    (span > 1 or rowspan > 1)
                    and col_idx + span - 1 < max_cols
                    and r_idx + rowspan - 1 < len(table_rows)
                ):
                    target_cell = target_cell.merge(
                        table.cell(r_idx + rowspan - 1, col_idx + span - 1)
                    )
                target_cell.text = cell["text"]
                if target_cell.paragraphs:
                    para = target_cell.paragraphs[0]
                    para.alignment = 1 if cell["align"] == "center" else 0
                    if para.runs:
                        para.runs[0].font.size = font_size
                    else:
                        run = para.add_run(target_cell.text)
                        run.font.size = font_size
                col_idx += span

    def _table_content_to_lines(self, content):
        if content is None:
            return []
        if isinstance(content, str) and ("<table" in content or "<div" in content):
            lines = []
            for btype, block in self._iter_html_blocks(content):
                if btype == "table":
                    lines.extend(self._html_table_to_markdown_lines(block))
            if lines:
                return lines
            text = self._strip_html(content)
            return [text] if text else []
        if isinstance(content, list):
            return [str(l).strip() for l in content if str(l).strip()]
        text = str(content).strip()
        return [text] if text else []

    def convert_to_excel(self, result, output_path):
        self.log("Generating Excel spreadsheet...")
        wb = Workbook()
        # Remove default sheet
        wb.remove(wb.active)

        parsing_results = result.get("layoutParsingResults", [])
        if not parsing_results:
            # Simple fallback
            ws = wb.create_sheet("Result")
            ws.append(["Raw Result"])
            ws.append([str(result)])
            wb.save(output_path)
            return

        last_table_info = None
        ws = None
        row_idx = 1

        for page_idx, item in enumerate(parsing_results):
            try:
                markdown_text = item.get("markdown", {}).get("text", "")
            except Exception as e:
                self.log(f"Warning: failed to extract markdown from page {page_idx + 1}: {e}")
                continue

            # Cross-page table detection
            current_table_info = self._extract_table_info(markdown_text)
            is_continuation = False
            if (last_table_info and current_table_info
                    and current_table_info["col_count"] == last_table_info["col_count"]
                    and current_table_info["has_separator"]
                    and current_table_info["header_text"] == last_table_info["header_text"]):
                is_continuation = True

            if not is_continuation:
                sheet_name = f"Page {page_idx + 1}"
                ws = wb.create_sheet(sheet_name)
                row_idx = 1
            if "<table" in markdown_text or "<div" in markdown_text:
                rows, max_cols, col_widths = self._parse_html_excel_rows(markdown_text)
                header_row_skipped = False
                for row in rows:
                    if row.get("blank"):
                        row_idx += 1
                        continue
                    # Skip header row for cross-page continuation
                    if is_continuation and not header_row_skipped:
                        header_row_skipped = True
                        row_idx += 1
                        continue
                    col_idx = 1
                    for cell in row["cells"]:
                        span = cell["colspan"]
                        rowspan = cell.get("rowspan", 1)
                        if cell.get("skip"):
                            col_idx += span
                            continue
                        ws.cell(row=row_idx, column=col_idx, value=cell["text"])
                        ws.cell(row=row_idx, column=col_idx).alignment = Alignment(
                            horizontal=cell["align"]
                        )
                        ws.cell(row=row_idx, column=col_idx).font = Font(
                            size=cell["font_size"], bold=cell["bold"]
                        )
                        if span > 1 or rowspan > 1:
                            ws.merge_cells(
                                start_row=row_idx,
                                start_column=col_idx,
                                end_row=row_idx + rowspan - 1,
                                end_column=col_idx + span - 1,
                            )
                        col_idx += span
                    row_idx += 1
                for i, width in enumerate(col_widths, start=1):
                    ws.column_dimensions[get_column_letter(i)].width = width
                last_table_info = current_table_info
            else:
                lines = markdown_text.split("\n")
                header_skipped = False
                for line in lines:
                    line = line.strip()
                    if line.startswith("|"):
                        cells = [c.strip() for c in line.split("|") if c.strip()]
                        if all(set(c).issubset({"-"}) for c in cells):
                            continue
                        # Skip header row for cross-page continuation
                        if is_continuation and not header_skipped:
                            header_skipped = True
                            continue

                        for col_idx, value in enumerate(cells, 1):
                            ws.cell(row=row_idx, column=col_idx, value=value)
                        row_idx += 1
                    elif line:
                        ws.cell(row=row_idx, column=1, value=line)
                        row_idx += 1
                last_table_info = current_table_info

        if not wb.sheetnames:
            ws = wb.create_sheet("Result")
            ws.append(["No valid data"])
        wb.save(output_path)

    def _parse_html_excel_rows(self, html_text):
        blocks = self._iter_html_blocks(html_text)
        rows = []
        max_cols = 2
        col_lengths = []
        for btype, content in blocks:
            if btype == "title":
                rows.append(
                    {
                        "cells": [
                            {
                                "text": content,
                                "colspan": None,
                                "align": "center",
                                "font_size": 14,
                                "bold": True,
                            }
                        ],
                        "blank": False,
                    }
                )
                rows.append({"blank": True})
            elif btype == "table":
                table_rows, table_cols, col_weights = self._parse_html_table(content)
                max_cols = max(max_cols, table_cols)
                if len(col_lengths) < table_cols:
                    col_lengths.extend([0] * (table_cols - len(col_lengths)))
                for r in table_rows:
                    row_cells = []
                    col_idx = 0
                    for cell in r:
                        row_cells.append(
                            {
                                "text": cell["text"],
                                "colspan": cell["colspan"],
                                "rowspan": cell.get("rowspan", 1),
                                "align": cell["align"],
                                "font_size": 11,
                                "bold": False,
                                "skip": cell.get("skip"),
                            }
                        )
                        length = max(1, len(cell["text"]))
                        per_col = max(1, int(length / cell["colspan"]))
                        for i in range(cell["colspan"]):
                            idx = col_idx + i
                            if idx < len(col_lengths):
                                col_lengths[idx] = max(col_lengths[idx], per_col)
                        col_idx += cell["colspan"]
                    rows.append({"cells": row_cells, "blank": False})
                rows.append({"blank": True})
            elif btype == "text":
                for line in self._html_to_lines(content):
                    rows.append(
                        {
                            "cells": [
                                {
                                    "text": line,
                                    "colspan": None,
                                    "align": "left",
                                    "font_size": 11,
                                    "bold": False,
                                }
                            ],
                            "blank": False,
                        }
                    )
        if len(col_lengths) < max_cols:
            col_lengths.extend([0] * (max_cols - len(col_lengths)))
        col_widths = []
        for i in range(max_cols):
            length = col_lengths[i] if i < len(col_lengths) else 8
            col_widths.append(min(35, max(10, length * 1.2)))
        for row in rows:
            if row.get("blank"):
                continue
            for cell in row["cells"]:
                if cell["colspan"] is None:
                    cell["colspan"] = max_cols
        return rows, max_cols, col_widths

    def _iter_html_blocks(self, html_text):
        blocks = []
        pattern = re.compile(
            r"(<div[^>]*text-align\s*:\s*center[^>]*>.*?</div>|<table[^>]*>.*?</table>)",
            re.IGNORECASE | re.DOTALL,
        )
        pos = 0
        for match in pattern.finditer(html_text):
            if match.start() > pos:
                blocks.append(("text", html_text[pos : match.start()]))
            segment = match.group(0)
            if segment.lower().startswith("<div"):
                inner = re.sub(
                    r"^<div[^>]*>|</div>$", "", segment, flags=re.IGNORECASE | re.DOTALL
                )
                blocks.append(("title", self._strip_html(inner)))
            else:
                inner = re.sub(
                    r"^<table[^>]*>|</table>$",
                    "",
                    segment,
                    flags=re.IGNORECASE | re.DOTALL,
                )
                blocks.append(("table", inner))
            pos = match.end()
        if pos < len(html_text):
            blocks.append(("text", html_text[pos:]))
        return blocks

    def _html_to_lines(self, text):
        text = re.sub(r"</\s*(p|div|tr|li|h[1-6])\s*>", "\n", text, flags=re.IGNORECASE)
        text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
        plain = self._strip_html(text)
        return [l.strip() for l in plain.split("\n") if l.strip()]

    def _html_table_to_markdown_lines(self, table_html):
        rows, max_cols, _ = self._parse_html_table(table_html)
        if not rows:
            return []
        matrix = []
        for row in rows:
            expanded = []
            for cell in row:
                span = max(1, int(cell.get("colspan") or 1))
                if cell.get("skip"):
                    expanded.extend([""] * span)
                else:
                    expanded.append(cell.get("text", ""))
                    for _ in range(span - 1):
                        expanded.append("")
            if len(expanded) < max_cols:
                expanded.extend([""] * (max_cols - len(expanded)))
            matrix.append(expanded[:max_cols])
        col_widths = []
        for col in range(max_cols):
            max_len = max(len(str(r[col])) for r in matrix) if matrix else 1
            col_widths.append(max(1, max_len))
        lines = []
        for r_idx, row in enumerate(matrix):
            padded = [
                str(cell).ljust(col_widths[c_idx]) for c_idx, cell in enumerate(row)
            ]
            lines.append("| " + " | ".join(padded) + " |")
            if r_idx == 0:
                sep = ["-" * col_widths[c_idx] for c_idx in range(max_cols)]
                lines.append("| " + " | ".join(sep) + " |")
        return lines

    def _parse_html_table(self, table_html):
        rows = []
        max_cols = 0
        pending = []
        col_weights = []
        for row_match in re.finditer(
            r"<tr[^>]*>(.*?)</tr>", table_html, re.IGNORECASE | re.DOTALL
        ):
            row_html = row_match.group(1)
            row_cells = []
            col_idx = 0
            while col_idx < len(pending) and pending[col_idx] > 0:
                row_cells.append(
                    {
                        "text": "",
                        "colspan": 1,
                        "rowspan": 1,
                        "align": "left",
                        "skip": True,
                    }
                )
                pending[col_idx] -= 1
                col_idx += 1
            for cell_match in re.finditer(
                r"<t[dh]([^>]*)>(.*?)</t[dh]>", row_html, re.IGNORECASE | re.DOTALL
            ):
                attrs = cell_match.group(1)
                cell_text = self._strip_html(
                    re.sub(r"<br\s*/?>", "\n", cell_match.group(2), flags=re.IGNORECASE)
                )
                colspan = self._get_colspan(attrs)
                rowspan = self._get_rowspan(attrs)
                align = self._get_alignment(attrs)
                while True:
                    while col_idx < len(pending) and pending[col_idx] > 0:
                        row_cells.append(
                            {
                                "text": "",
                                "colspan": 1,
                                "rowspan": 1,
                                "align": "left",
                                "skip": True,
                            }
                        )
                        pending[col_idx] -= 1
                        col_idx += 1
                    span_blocked = False
                    for i in range(colspan):
                        idx = col_idx + i
                        if idx < len(pending) and pending[idx] > 0:
                            span_blocked = True
                            break
                    if not span_blocked:
                        break
                    row_cells.append(
                        {
                            "text": "",
                            "colspan": 1,
                            "rowspan": 1,
                            "align": "left",
                            "skip": True,
                        }
                    )
                    if col_idx < len(pending) and pending[col_idx] > 0:
                        pending[col_idx] -= 1
                    col_idx += 1
                row_cells.append(
                    {
                        "text": cell_text,
                        "colspan": colspan,
                        "rowspan": rowspan,
                        "align": align,
                    }
                )
                if rowspan > 1:
                    for i in range(colspan):
                        idx = col_idx + i
                        if idx >= len(pending):
                            pending.extend([0] * (idx - len(pending) + 1))
                        pending[idx] = max(pending[idx], rowspan - 1)
                col_idx += colspan
            while col_idx < len(pending):
                if pending[col_idx] > 0:
                    row_cells.append(
                        {
                            "text": "",
                            "colspan": 1,
                            "rowspan": 1,
                            "align": "left",
                            "skip": True,
                        }
                    )
                    pending[col_idx] -= 1
                col_idx += 1
            max_cols = max(max_cols, col_idx)
            rows.append(row_cells)
        if max_cols > 0:
            for row in rows:
                total = sum(cell.get("colspan", 1) for cell in row)
                if total < max_cols:
                    row.extend(
                        [
                            {
                                "text": "",
                                "colspan": 1,
                                "rowspan": 1,
                                "align": "left",
                                "skip": True,
                            }
                            for _ in range(max_cols - total)
                        ]
                    )
        col_weights = [1] * max_cols
        for r in rows:
            col_idx = 0
            for cell in r:
                if not cell.get("skip"):
                    length = max(1, len(cell["text"]))
                    per_col = max(1, int(length / cell["colspan"]))
                    for i in range(cell["colspan"]):
                        if col_idx + i < max_cols:
                            col_weights[col_idx + i] = max(
                                col_weights[col_idx + i], per_col
                            )
                col_idx += cell["colspan"]
        return rows, max_cols, col_weights

    def _get_colspan(self, attrs):
        match = re.search(r'colspan\s*=\s*["\']?(\d+)', attrs, re.IGNORECASE)
        if match:
            try:
                return max(1, int(match.group(1)))
            except Exception:
                return 1
        return 1

    def _get_rowspan(self, attrs):
        match = re.search(r'rowspan\s*=\s*["\']?(\d+)', attrs, re.IGNORECASE)
        if match:
            try:
                return max(1, int(match.group(1)))
            except Exception:
                return 1
        return 1

    def _get_alignment(self, attrs):
        if re.search(r"text-align\s*:\s*center", attrs, re.IGNORECASE) or re.search(
            r'align\s*=\s*["\']?center', attrs, re.IGNORECASE
        ):
            return "center"
        return "left"

    def _calc_col_index_from_row(self, row_cells, cell_index):
        col = 0
        for i in range(cell_index):
            col += row_cells[i]["colspan"]
        return col

    def _add_image_to_doc(self, doc, url):
        try:
            self.log(f"Downloading image: {url}...")
            # Also verify=False for image downloads just in case
            response = requests.get(url, stream=True, verify=False, timeout=10)
            if response.status_code == 200:
                with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
                    temp_img = tmp.name
                    for chunk in response.iter_content(1024):
                        tmp.write(chunk)

                try:
                    doc.add_picture(temp_img, width=Inches(6))
                    last_paragraph = doc.paragraphs[-1]
                    last_paragraph.alignment = 1
                finally:
                    if os.path.exists(temp_img):
                        os.remove(temp_img)
        except Exception as e:
            self.log(f"Warning: Failed to add image {url}: {e}")
            doc.add_paragraph(f"[Image: {url}]")

    @staticmethod
    def _extract_table_info(markdown_text):
        if not markdown_text:
            return None
        lines = markdown_text.strip().split("\n")
        table_start = -1
        for i, line in enumerate(lines):
            if line.strip().startswith("|"):
                table_start = i
                break
        if table_start < 0:
            return None
        table_lines = []
        for line in lines[table_start:]:
            if not line.strip().startswith("|"):
                break
            table_lines.append(line.strip())
        if len(table_lines) < 2:
            return None
        header = table_lines[0]
        raw_cells = [c.strip() for c in header.split("|")]
        if raw_cells and raw_cells[0] == "":
            raw_cells = raw_cells[1:]
        if raw_cells and raw_cells[-1] == "":
            raw_cells = raw_cells[:-1]
        col_count = len(raw_cells)
        has_separator = any(
            all(re.fullmatch(r":?-+:?", c or "") for c in
                [c.strip() for c in tl.split("|") if c.strip()])
            for tl in table_lines[1:2]
        )
        header_text = "|".join(raw_cells).lower().strip()
        return {
            "col_count": col_count,
            "header_text": header_text,
            "has_separator": has_separator,
            "table_lines": table_lines,
        }

    def _add_table_to_doc(self, doc, table_lines):
        # Basic markdown table parser
        # Filter separator lines
        rows = []
        for line in table_lines:
            raw_cells = [c.strip() for c in line.split("|")]
            if raw_cells and raw_cells[0] == "":
                raw_cells = raw_cells[1:]
            if raw_cells and raw_cells[-1] == "":
                raw_cells = raw_cells[:-1]
            if not raw_cells:
                continue
            if all(not c for c in raw_cells):
                continue
            if all(re.fullmatch(r":?-+:?", c or "") for c in raw_cells):
                continue
            rows.append(raw_cells)

        if not rows:
            return

        max_cols = max(len(r) for r in rows)
        table = doc.add_table(rows=len(rows), cols=max_cols)
        table.style = "Table Grid"

        for r_idx, row_data in enumerate(rows):
            row = table.rows[r_idx]
            for c_idx, cell_value in enumerate(row_data):
                if c_idx < len(row.cells):
                    row.cells[c_idx].text = cell_value
