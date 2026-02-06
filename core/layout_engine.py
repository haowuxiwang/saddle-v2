import requests
from docx import Document
from docx.shared import Inches
import openpyxl
from io import BytesIO
import re
import os

class LayoutEngine:
    def __init__(self, config_manager):
        self.config = config_manager

    def call_ocr_api(self, image_path):
        """
        Calls the OCR API to get Markdown representation of the image.
        """
        api_url = self.config.api_url
        token = self.config.api_token
        
        # If no API URL is configured, use a mock response for demonstration
        if not api_url:
            print("No API URL configured. Using mock data.")
            return self._get_mock_markdown()
        
        headers = {
            "Authorization": f"Bearer {token}" if token else ""
        }
        
        # Basic error handling for file existence
        if not os.path.exists(image_path):
            raise FileNotFoundError(f"Image file not found: {image_path}")

        try:
            with open(image_path, 'rb') as f:
                files = {'file': f}
                # Note: Adjust the parameter name 'file' and response format based on actual API spec
                response = requests.post(api_url, headers=headers, files=files, timeout=30)
                response.raise_for_status()
                # Assuming the API returns JSON with a 'markdown' field
                data = response.json()
                return data.get('markdown', data.get('text', ''))
        except requests.exceptions.RequestException as e:
            raise Exception(f"Network error calling API: {e}")
        except Exception as e:
            raise Exception(f"Error processing API response: {e}")

    def convert_to_word(self, image_path, output_path):
        print(f"Converting {image_path} to Word...")
        markdown_text = self.call_ocr_api(image_path)
        doc = Document()
        
        lines = markdown_text.split('\n')
        state = "NORMAL"
        table_buffer = []

        for line in lines:
            stripped = line.strip()
            # Simple State Machine for Table detection
            if stripped.startswith('|'):
                state = "TABLE"
                table_buffer.append(stripped)
            else:
                if state == "TABLE":
                    self._process_table_to_word(doc, table_buffer)
                    table_buffer = []
                    state = "NORMAL"
                
                if stripped:
                    self._process_normal_line_to_word(doc, stripped)
        
        # Flush remaining table
        if state == "TABLE":
            self._process_table_to_word(doc, table_buffer)
            
        doc.save(output_path)
        print(f"Saved to {output_path}")

    def convert_to_excel(self, image_path, output_path):
        print(f"Converting {image_path} to Excel...")
        markdown_text = self.call_ocr_api(image_path)
        wb = openpyxl.Workbook()
        
        # Remove default sheet
        if "Sheet" in wb.sheetnames:
            del wb["Sheet"]
            
        lines = markdown_text.split('\n')
        sheet_index = 1
        current_ws = None
        table_buffer = []
        in_table = False
        
        # Strategy: Each table goes into a new Sheet
        # If text is encountered between tables, it is ignored in Excel mode for simplicity
        # or we could put it in the first cell of a new sheet.
        
        for line in lines:
            stripped = line.strip()
            if stripped.startswith('|'):
                if not in_table:
                    in_table = True
                    current_ws = wb.create_sheet(title=f"Sheet{sheet_index}")
                    sheet_index += 1
                table_buffer.append(stripped)
            else:
                if in_table:
                    self._write_table_to_excel(current_ws, table_buffer)
                    table_buffer = []
                    in_table = False
        
        if in_table:
             self._write_table_to_excel(current_ws, table_buffer)
             
        if not wb.sheetnames:
             wb.create_sheet("Empty")
             
        wb.save(output_path)
        print(f"Saved to {output_path}")

    def _process_normal_line_to_word(self, doc, line):
        # Check for image syntax: ![alt](url)
        img_match = re.match(r'!\[.*?\]\((.*?)\)', line)
        if img_match:
            image_url = img_match.group(1)
            try:
                self._add_image_to_word(doc, image_url)
            except Exception as e:
                print(f"Failed to download image: {e}")
                doc.add_paragraph(f"[Image: {image_url}]")
        else:
            # Handle headers
            if line.startswith('# '):
                doc.add_heading(line[2:], level=1)
            elif line.startswith('## '):
                doc.add_heading(line[3:], level=2)
            elif line.startswith('### '):
                doc.add_heading(line[4:], level=3)
            else:
                doc.add_paragraph(line)

    def _add_image_to_word(self, doc, url):
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        image_stream = BytesIO(response.content)
        # Default width 6 inches
        doc.add_picture(image_stream, width=Inches(6))

    def _process_table_to_word(self, doc, table_lines):
        rows = self._parse_markdown_table(table_lines)
        if not rows:
            return

        # Create table in Word
        num_rows = len(rows)
        num_cols = len(rows[0]) if rows else 0
        
        if num_cols == 0:
            return

        table = doc.add_table(rows=num_rows, cols=num_cols)
        table.style = 'Table Grid'
        
        for i, row_data in enumerate(rows):
            row = table.rows[i]
            for j, cell_text in enumerate(row_data):
                if j < len(row.cells):
                    row.cells[j].text = cell_text

    def _write_table_to_excel(self, ws, table_lines):
        rows = self._parse_markdown_table(table_lines)
        for row_data in rows:
            ws.append(row_data)

    def _parse_markdown_table(self, table_lines):
        parsed_rows = []
        for line in table_lines:
            # Skip separator line (e.g., |---|---|)
            if re.match(r'\|?[\s-]+\|[\s-]+\|?', line) or '---' in line:
                continue
            
            # Split by pipe
            # Assumes standard markdown table format | cell | cell |
            if line.startswith('|') and line.endswith('|'):
                content = line[1:-1]
            else:
                content = line
            
            cells = [c.strip() for c in content.split('|')]
            parsed_rows.append(cells)
        return parsed_rows

    def _get_mock_markdown(self):
        return """# PaddleOCR Convert Result

This is a demonstrated result because no API URL was configured.

## Image Section
![Python Logo](https://www.python.org/static/community_logos/python-logo-master-v3-TM.png)

## Table Section
| ID | Name | Role |
|---|---|---|
| 001 | Alice | Engineer |
| 002 | Bob | Designer |
| 003 | Charlie | Manager |

End of conversion.
"""
