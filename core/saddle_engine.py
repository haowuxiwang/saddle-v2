import requests
import json
import base64
import os
import re
import html
import io
import mimetypes
from PIL import Image, ImageOps, ImageFilter
from docx import Document
from docx.shared import Inches, Pt
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter
import time
import urllib3

class SaddleEngine:
    def __init__(self, config_manager):
        self.config = config_manager
        self.log_callback = None
        self.current_api_url = None
        self.current_api_token = None
        self.current_model_name = None
        self.max_image_side = 3000
        self.min_image_side = 1200

    def set_log_callback(self, callback):
        self.log_callback = callback

    def log(self, msg):
        if self.log_callback:
            self.log_callback(msg)
        else:
            print(msg)

    def set_runtime_config(self, api_url, api_token, model_name=None):
        """Allow setting API config from UI at runtime"""
        self.current_api_url = api_url
        self.current_api_token = api_token
        self.current_model_name = model_name

    def _get_api_url(self):
        return self.current_api_url if self.current_api_url else self.config.api_url

    def _get_api_token(self):
        return self.current_api_token if self.current_api_token else self.config.api_token

    def _get_model_name(self):
        return self.current_model_name if self.current_model_name else self.config.model_name

    def submit_async_task(self, file_path):
        """Submit Async OCR Task using Multipart Upload"""
        # Suppress SSL warnings
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        
        url = self._get_api_url()
        token = self._get_api_token()
        model = self._get_model_name()
        
        self.log(f"Submitting Async Task to {url}...")
        self.log(f"Model: {model}")
        
        headers = {
            'Authorization': f"token {token}"
        }
        
        data = {
            'model': model,
            'lang': 'ch'
        }
        
        try:
            upload_name, file_content, mime_type = self._prepare_upload_file(file_path)
            files = {
                'file': (upload_name, file_content, mime_type)
            }
            
            response = requests.post(url, files=files, data=data, headers=headers, verify=False, timeout=60)
            
            if response.status_code != 200:
                raise Exception(f"HTTP Error {response.status_code}: {response.text}")
                
            result = response.json()
            
            # Check for API-level errors
            if result.get('code') != 0 and result.get('error_code') != 0:
                msg = result.get('msg') or result.get('error_msg')
                raise Exception(f"API Error: {msg}")
                
            job_id = result.get('data', {}).get('jobId') or result.get('jobId')
            if not job_id:
                raise Exception(f"Failed to get Job ID from response: {result}")
                
            self.log(f"Task Submitted. Job ID: {job_id}")
            return job_id
            
        except Exception as e:
            self.log(f"Submission Failed: {e}")
            raise

    def _prepare_upload_file(self, file_path):
        mime_type, _ = mimetypes.guess_type(file_path)
        if mime_type and mime_type.startswith("image/"):
            try:
                with Image.open(file_path) as img:
                    original_format = img.format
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
                    if img.mode not in ("RGB", "L"):
                        img = img.convert("RGB")
                    img = ImageOps.autocontrast(img)
                    img = img.filter(ImageFilter.UnsharpMask(radius=1.2, percent=150, threshold=3))
                    output_format = "PNG"
                    if original_format:
                        fmt = original_format.upper()
                        if fmt in ("PNG", "BMP", "TIFF", "WEBP", "JPEG", "JPG"):
                            output_format = "PNG"
                    if output_format == "JPEG" and img.mode not in ("RGB", "L"):
                        img = img.convert("RGB")
                    buf = io.BytesIO()
                    save_kwargs = {}
                    if output_format == "JPEG":
                        save_kwargs["quality"] = 98
                        save_kwargs["optimize"] = True
                    elif output_format == "PNG":
                        save_kwargs["optimize"] = True
                    img.save(buf, format=output_format, **save_kwargs)
                    data = buf.getvalue()
                    ext = ".jpg" if output_format == "JPEG" else f".{output_format.lower()}"
                    upload_name = os.path.splitext(os.path.basename(file_path))[0] + ext
                    mime_type = "image/jpeg" if output_format == "JPEG" else f"image/{output_format.lower()}"
                    return upload_name, data, mime_type
            except Exception:
                pass
        with open(file_path, 'rb') as f:
            data = f.read()
        if not mime_type:
            mime_type = "application/octet-stream"
        return os.path.basename(file_path), data, mime_type

    def poll_async_task(self, job_id, progress_callback=None):
        """Poll for task result"""
        url = f"{self._get_api_url()}/{job_id}"
        token = self._get_api_token()
        
        headers = {
            'Authorization': f"token {token}"
        }
        
        self.log(f"Polling Job {job_id}...")
        
        start_time = time.time()
        timeout = 300 # 5 minutes timeout
        last_progress = 0
        
        while (time.time() - start_time) < timeout:
            try:
                # Calculate simulated progress (0-90%) based on time
                elapsed = time.time() - start_time
                # Assume average task takes 10-20 seconds, cap at 90% until done
                simulated_progress = min(90, int((elapsed / 15.0) * 90))
                
                if simulated_progress > last_progress:
                    last_progress = simulated_progress
                    if progress_callback:
                        progress_callback(last_progress)

                response = requests.get(url, headers=headers, verify=False, timeout=30)
                
                if response.status_code != 200:
                    self.log(f"Poll HTTP Error {response.status_code}. Retrying...")
                    time.sleep(2)
                    continue
                    
                result = response.json()
                
                # Check state
                # Structure might be data.state or top-level state
                raw_state = result.get('data', {}).get('state') or result.get('state')
                state = str(raw_state).strip() if raw_state else None
                
                if state in ['SUCCESS', 'done', 'DONE', 'Success']:
                    self.log("Job Completed Successfully!")
                    if progress_callback:
                        progress_callback(100)
                    return result # Return full result
                elif state == 'FAILED':
                    msg = result.get('data', {}).get('msg') or result.get('msg') or "Unknown Error"
                    raise Exception(f"Job Failed: {msg}")
                elif state in ['PROCESSING', 'PENDING', 'QUEUING', 'running', 'RUNNING', 'Running']:
                    self.log(f"State: {state}. Waiting...")
                else:
                    # Use repr() to reveal hidden characters or spaces
                    self.log(f"Unknown State: {repr(raw_state)}. Cleaned: '{state}'. Response: {str(result)[:100]}")
                    
                time.sleep(2)
                
            except Exception as e:
                self.log(f"Poll Error: {e}")
                time.sleep(2)
                
        raise Exception("Polling timed out after 5 minutes.")

    def run(self, input_path, output_dir, format_type, progress_callback=None):
        try:
            if not os.path.exists(output_dir):
                os.makedirs(output_dir, exist_ok=True)

            filename = os.path.splitext(os.path.basename(input_path))[0]
            
            self.log("Starting Async conversion workflow...")
            
            if progress_callback:
                progress_callback(5)
            
            # 1. Submit
            job_id = self.submit_async_task(input_path)
            
            # 2. Poll
            full_result = self.poll_async_task(job_id, progress_callback)
            
            # Extract actual result data
            # Usually in data.layoutParsingResults or similar
            # Check for resultUrl first (Async API standard)
            result_data = None
            result_url_obj = full_result.get('data', {}).get('resultUrl') or full_result.get('resultUrl')
            
            json_url = None
            if result_url_obj and isinstance(result_url_obj, dict):
                json_url = result_url_obj.get('jsonUrl') or result_url_obj.get('url')
            elif isinstance(result_url_obj, str):
                json_url = result_url_obj

            if json_url:
                json_url = json_url.strip().strip('`').strip().strip('"').strip("'")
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
                                lines = [line for line in text.split('\n') if line.strip()]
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
                        self.log(f"Warning: Failed to download result JSON. HTTP {json_resp.status_code}")
                except Exception as e:
                    self.log(f"Warning: Error downloading result JSON: {e}")

            if not result_data:
                # Fallback to embedded result if available
                self.log("No resultUrl found in response, using embedded result.")
                result_data = full_result.get('data', {}).get('result') or full_result.get('result') or full_result

            if isinstance(result_data, dict):
                if isinstance(result_data.get('result'), dict) and 'layoutParsingResults' in result_data.get('result'):
                    result_data = result_data.get('result')
                elif isinstance(result_data.get('data'), dict) and 'layoutParsingResults' in result_data.get('data'):
                    result_data = result_data.get('data')
            elif isinstance(result_data, list):
                merged = {'layoutParsingResults': []}
                for item in result_data:
                    if not isinstance(item, dict):
                        continue
                    if 'layoutParsingResults' in item:
                        merged['layoutParsingResults'].extend(item['layoutParsingResults'])
                    elif isinstance(item.get('data'), dict) and 'layoutParsingResults' in item.get('data'):
                        merged['layoutParsingResults'].extend(item['data']['layoutParsingResults'])
                    elif isinstance(item.get('result'), dict) and 'layoutParsingResults' in item.get('result'):
                        merged['layoutParsingResults'].extend(item['result']['layoutParsingResults'])
                if merged['layoutParsingResults']:
                    result_data = merged
            
            # Process Results
            if 'layoutParsingResults' not in result_data:
                 # Try to find it in nested structures
                 if 'layoutParsingResults' in full_result:
                     result_data = full_result
                 elif 'data' in full_result and 'layoutParsingResults' in full_result['data']:
                     result_data = full_result['data']
                 else:
                    # Fallback
                    self.log("Warning: Could not find 'layoutParsingResults', using raw result.")
                    # Ensure structure for converters
                    result_data = {'layoutParsingResults': [{'markdown': {'text': str(result_data)}}]}

            if format_type == "Word":
                output_path = os.path.join(output_dir, f"{filename}.docx")
                self.convert_to_word(result_data, output_path)
            elif format_type == "Excel":
                output_path = os.path.join(output_dir, f"{filename}.xlsx")
                self.convert_to_excel(result_data, output_path)
            elif format_type == "Txt":
                output_path = os.path.join(output_dir, f"{filename}_converted.txt")
                self.convert_to_txt(result_data, output_path)
                
            self.log(f"Success! Saved to {output_path}")
            
        except Exception as e:
            self.log(f"Error: {str(e)}")
            raise

    def convert_to_txt(self, result, output_path):
        self.log("Extracting text...")
        try:
            # Handle varied result structures safely
            all_text = []
            if 'layoutParsingResults' in result:
                for item in result["layoutParsingResults"]:
                    if isinstance(item, dict) and "markdown" in item:
                        text = item["markdown"].get("text", "")
                        if text:
                            all_text.append(text)
            else:
                all_text.append(str(result))

            full_text = "\n\n--- Page Break ---\n\n".join(all_text)

            with open(output_path, 'w', encoding='utf-8') as f:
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

        for page_idx, item in enumerate(parsing_results):
            try:
                markdown_text = item.get("markdown", {}).get("text", "")
            except AttributeError:
                continue

            if not markdown_text:
                continue

            if page_idx > 0:
                doc.add_page_break()

            pruned = item.get("prunedResult") or item.get("pruned_result")
            if pruned and pruned.get("parsing_res_list"):
                self._add_layout_text_to_doc(doc, pruned)
                if '<table' in markdown_text or '<div' in markdown_text:
                    self._add_html_tables_to_doc(doc, markdown_text)
                continue
            if '<table' in markdown_text or '<div' in markdown_text:
                self._add_html_to_doc(doc, markdown_text)
                continue

            lines = markdown_text.split('\n')
            i = 0
            while i < len(lines):
                line = lines[i].strip()
                
                # Image handling: ![](url)
                img_match = re.match(r'!\[.*?\]\((.*?)\)', line)
                if img_match:
                    img_url = img_match.group(1)
                    self._add_image_to_doc(doc, img_url)
                    i += 1
                    continue
                
                # Table handling
                if line.startswith('|'):
                    table_lines = [line]
                    i += 1
                    while i < len(lines) and lines[i].strip().startswith('|'):
                        table_lines.append(lines[i].strip())
                        i += 1
                    self._add_table_to_doc(doc, table_lines)
                    continue
                    
                # Normal text
                if line:
                    doc.add_paragraph(line)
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
                table_rows, max_cols, col_weights = self._parse_html_table(content)
                if not table_rows:
                    continue
                table = doc.add_table(rows=len(table_rows), cols=max_cols)
                table.style = 'Table Grid'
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
                        target_cell = table.cell(r_idx, col_idx)
                        span = cell["colspan"]
                        if span > 1 and col_idx + span - 1 < max_cols:
                            target_cell = target_cell.merge(table.cell(r_idx, col_idx + span - 1))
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
            elif btype == "text":
                for line in self._html_to_lines(content):
                    para = doc.add_paragraph(line)
                    run = para.runs[0] if para.runs else para.add_run(line)
                    run.font.size = Pt(11)
        if not title_used:
            pass

    def _strip_html(self, text):
        cleaned = re.sub(r'<[^>]+>', '', text)
        return html.unescape(cleaned).strip()

    def _add_html_tables_to_doc(self, doc, html_text):
        blocks = self._iter_html_blocks(html_text)
        for btype, content in blocks:
            if btype != "table":
                continue
            table_rows, max_cols, col_weights = self._parse_html_table(content)
            if not table_rows:
                continue
            table = doc.add_table(rows=len(table_rows), cols=max_cols)
            table.style = 'Table Grid'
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
                    target_cell = table.cell(r_idx, col_idx)
                    span = cell["colspan"]
                    if span > 1 and col_idx + span - 1 < max_cols:
                        target_cell = target_cell.merge(table.cell(r_idx, col_idx + span - 1))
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

    def _add_layout_text_to_doc(self, doc, pruned_result):
        blocks = []
        for b in pruned_result.get("parsing_res_list", []):
            if not isinstance(b, dict):
                continue
            if b.get("block_label") != "text":
                continue
            text = b.get("block_content")
            bbox = b.get("block_bbox")
            if not text or not bbox or len(bbox) < 4:
                continue
            blocks.append({"text": str(text), "bbox": bbox})
        if not blocks:
            return
        width = pruned_result.get("width") or 1200
        lines = self._layout_blocks_to_lines(blocks, width)
        for line in lines:
            if not line:
                continue
            para = doc.add_paragraph()
            run = para.add_run(line)
            run.font.size = Pt(11)
            run.font.name = "Consolas"

    def _layout_blocks_to_lines(self, blocks, page_width):
        entries = []
        for b in blocks:
            x1, y1, x2, y2 = b["bbox"][:4]
            y_center = (y1 + y2) / 2.0
            height = max(1, y2 - y1)
            text = b["text"].replace("\n", " ").strip()
            if not text:
                continue
            entries.append({"x": x1, "y": y_center, "h": height, "text": text})
        if not entries:
            return []
        heights = sorted(e["h"] for e in entries)
        median_height = heights[len(heights) // 2]
        tolerance = max(8, int(median_height * 0.6))
        entries.sort(key=lambda e: (e["y"], e["x"]))
        lines = []
        current = []
        current_y = None
        for e in entries:
            if current_y is None or abs(e["y"] - current_y) > tolerance:
                if current:
                    lines.append(current)
                current = [e]
                current_y = e["y"]
            else:
                current.append(e)
        if current:
            lines.append(current)
        col_width = max(6.0, float(page_width) / 120.0)
        output = []
        for line in lines:
            line.sort(key=lambda e: e["x"])
            cursor = 0
            parts = []
            for e in line:
                start = int(e["x"] / col_width)
                if start > cursor:
                    parts.append(" " * (start - cursor))
                    cursor = start
                parts.append(e["text"])
                cursor += len(e["text"])
            output.append("".join(parts).rstrip())
        return output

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

        for page_idx, item in enumerate(parsing_results):
            sheet_name = f"Page {page_idx + 1}"
            ws = wb.create_sheet(sheet_name)
            
            try:
                markdown_text = item.get("markdown", {}).get("text", "")
            except:
                continue

            row_idx = 1
            if '<table' in markdown_text or '<div' in markdown_text:
                rows, max_cols, col_widths = self._parse_html_excel_rows(markdown_text)
                for row in rows:
                    if row.get("blank"):
                        row_idx += 1
                        continue
                    col_idx = 1
                    for cell in row["cells"]:
                        span = cell["colspan"]
                        ws.cell(row=row_idx, column=col_idx, value=cell["text"])
                        ws.cell(row=row_idx, column=col_idx).alignment = Alignment(horizontal=cell["align"])
                        ws.cell(row=row_idx, column=col_idx).font = Font(size=cell["font_size"], bold=cell["bold"])
                        if span > 1:
                            ws.merge_cells(start_row=row_idx, start_column=col_idx, end_row=row_idx, end_column=col_idx + span - 1)
                        col_idx += span
                    row_idx += 1
                for i, width in enumerate(col_widths, start=1):
                    ws.column_dimensions[get_column_letter(i)].width = width
            else:
                lines = markdown_text.split('\n')
                for line in lines:
                    line = line.strip()
                    if line.startswith('|'):
                        cells = [c.strip() for c in line.split('|') if c.strip()]
                        if all(set(c).issubset({'-'}) for c in cells):
                            continue
                        
                        for col_idx, value in enumerate(cells, 1):
                            ws.cell(row=row_idx, column=col_idx, value=value)
                        row_idx += 1
                    elif line:
                        ws.cell(row=row_idx, column=1, value=line)
                        row_idx += 1

        wb.save(output_path)

    def _parse_html_excel_rows(self, html_text):
        blocks = self._iter_html_blocks(html_text)
        rows = []
        max_cols = 2
        col_lengths = []
        for btype, content in blocks:
            if btype == "title":
                rows.append({"cells": [{"text": content, "colspan": None, "align": "center", "font_size": 14, "bold": True}], "blank": False})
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
                        row_cells.append({"text": cell["text"], "colspan": cell["colspan"], "align": cell["align"], "font_size": 11, "bold": False})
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
                    rows.append({"cells": [{"text": line, "colspan": None, "align": "left", "font_size": 11, "bold": False}], "blank": False})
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
        pattern = re.compile(r'(<div[^>]*text-align\s*:\s*center[^>]*>.*?</div>|<table[^>]*>.*?</table>)', re.IGNORECASE | re.DOTALL)
        pos = 0
        for match in pattern.finditer(html_text):
            if match.start() > pos:
                blocks.append(("text", html_text[pos:match.start()]))
            segment = match.group(0)
            if segment.lower().startswith('<div'):
                inner = re.sub(r'^<div[^>]*>|</div>$', '', segment, flags=re.IGNORECASE | re.DOTALL)
                blocks.append(("title", self._strip_html(inner)))
            else:
                inner = re.sub(r'^<table[^>]*>|</table>$', '', segment, flags=re.IGNORECASE | re.DOTALL)
                blocks.append(("table", inner))
            pos = match.end()
        if pos < len(html_text):
            blocks.append(("text", html_text[pos:]))
        return blocks

    def _html_to_lines(self, text):
        text = re.sub(r'</\s*(p|div|tr|li|h[1-6])\s*>', '\n', text, flags=re.IGNORECASE)
        text = re.sub(r'<br\s*/?>', '\n', text, flags=re.IGNORECASE)
        plain = self._strip_html(text)
        return [l.strip() for l in plain.split('\n') if l.strip()]

    def _parse_html_table(self, table_html):
        rows = []
        max_cols = 0
        col_weights = []
        for row_match in re.finditer(r'<tr[^>]*>(.*?)</tr>', table_html, re.IGNORECASE | re.DOTALL):
            row_html = row_match.group(1)
            row_cells = []
            col_idx = 0
            for cell_match in re.finditer(r'<t[dh]([^>]*)>(.*?)</t[dh]>', row_html, re.IGNORECASE | re.DOTALL):
                attrs = cell_match.group(1)
                cell_text = self._strip_html(cell_match.group(2))
                colspan = self._get_colspan(attrs)
                align = self._get_alignment(attrs)
                row_cells.append({"text": cell_text, "colspan": colspan, "align": align})
                col_idx += colspan
            max_cols = max(max_cols, col_idx)
            rows.append(row_cells)
        col_weights = [1] * max_cols
        for r in rows:
            col_idx = 0
            for cell in r:
                length = max(1, len(cell["text"]))
                per_col = max(1, int(length / cell["colspan"]))
                for i in range(cell["colspan"]):
                    if col_idx + i < max_cols:
                        col_weights[col_idx + i] = max(col_weights[col_idx + i], per_col)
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

    def _get_alignment(self, attrs):
        if re.search(r'text-align\s*:\s*center', attrs, re.IGNORECASE) or re.search(r'align\s*=\s*["\']?center', attrs, re.IGNORECASE):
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
                temp_img = "temp_img.png"
                with open(temp_img, 'wb') as f:
                    for chunk in response.iter_content(1024):
                        f.write(chunk)
                
                doc.add_picture(temp_img, width=Inches(6))
                
                # Center
                last_paragraph = doc.paragraphs[-1]
                last_paragraph.alignment = 1 
                
                if os.path.exists(temp_img):
                    os.remove(temp_img)
        except Exception as e:
            self.log(f"Warning: Failed to add image {url}: {e}")
            doc.add_paragraph(f"[Image: {url}]")
    
    def _add_table_to_doc(self, doc, table_lines):
        # Basic markdown table parser
        # Filter separator lines
        rows = []
        for line in table_lines:
            cells = [c.strip() for c in line.split('|') if c.strip()]
            if not cells: continue
            if all(set(c).issubset({'-'}) for c in cells):
                continue
            rows.append(cells)
            
        if not rows: return
        
        max_cols = max(len(r) for r in rows)
        table = doc.add_table(rows=len(rows), cols=max_cols)
        table.style = 'Table Grid'
        
        for r_idx, row_data in enumerate(rows):
            row = table.rows[r_idx]
            for c_idx, cell_value in enumerate(row_data):
                if c_idx < len(row.cells):
                    row.cells[c_idx].text = cell_value
