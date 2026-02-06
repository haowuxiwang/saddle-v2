import requests
import base64
import io
import json
import time
from PIL import Image
import urllib3
import sys

# Suppress SSL warnings
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

API_URL = "https://paddleocr.aistudio-app.com/api/v2/ocr/jobs"
TOKEN = "26f37846752b6d93003fd17cdb6182a9fda4ab94"
MODEL = "PaddleOCR-VL-1.5"

def get_dummy_image_b64():
    try:
        img = Image.new('RGB', (100, 100), color='white')
        buf = io.BytesIO()
        img.save(buf, format='JPEG')
        return base64.b64encode(buf.getvalue()).decode('utf-8')
    except Exception as e:
        print(f"Error creating dummy image: {e}")
        return ""

def test_async():
    print(f"Testing Async URL: {API_URL}", flush=True)
    b64 = get_dummy_image_b64()
    if not b64: return

    # Step 1: Submit Job
    print("\n--- Step 1: Submit Job ---", flush=True)
    
    # Try Header Auth first as it's cleaner, but fallback to URL if needed
    headers = {
        'Authorization': f"token {TOKEN}",
        'Content-Type': 'application/json' # Start with JSON
    }
    
    # Payload
    data = {
        'image': b64,
        'model': MODEL
    }
    
    job_id = None
    
    try:
        print("Submitting request (JSON)...", flush=True)
        r = requests.post(API_URL, json=data, headers=headers, timeout=30, verify=False)
        print(f"Status: {r.status_code}", flush=True)
        print(f"Response: {r.text[:200]}", flush=True)
        
        if r.status_code == 200:
            res = r.json()
            if res.get('code') == 0 or res.get('error_code') == 0:
                job_id = res.get('data', {}).get('jobId') or res.get('jobId')
                print(f"Job ID: {job_id}", flush=True)
            else:
                print(f"API Error: {res}", flush=True)
        else:
            print("Request failed.", flush=True)
            
    except Exception as e:
        print(f"Error: {e}", flush=True)

    if not job_id:
        print("Trying Form-Data approach...", flush=True)
        # Try Form Data (application/x-www-form-urlencoded)
        headers = {
            'Authorization': f"token {TOKEN}",
            # requests handles content-type for data=
        }
        data_form = {
            'image': b64,
            'model': MODEL
        }
        try:
            r = requests.post(API_URL, data=data_form, headers=headers, timeout=30, verify=False)
            print(f"Status: {r.status_code}", flush=True)
            print(f"Response: {r.text[:200]}", flush=True)
             
            if r.status_code == 200:
                res = r.json()
                job_id = res.get('data', {}).get('jobId') or res.get('jobId')
                print(f"Job ID: {job_id}", flush=True)
        except Exception as e:
             print(f"Error: {e}", flush=True)

    if not job_id:
        print("Failed to get Job ID. Aborting.", flush=True)
        return

    # Step 2: Poll Job
    print("\n--- Step 2: Poll Job ---", flush=True)
    poll_url = f"{API_URL}/{job_id}"
    
    for i in range(5):
        try:
            print(f"Polling {i+1}/5...", flush=True)
            r = requests.get(poll_url, headers=headers, timeout=10, verify=False)
            print(f"Status: {r.status_code}", flush=True)
            if r.status_code == 200:
                res = r.json()
                state = res.get('data', {}).get('state') or res.get('state')
                print(f"State: {state}", flush=True)
                if state in ['SUCCESS', 'done', 'DONE', 'Success']:
                    print("Job Completed!", flush=True)
                    print(f"Result Preview: {str(res)[:200]}", flush=True)
                    break
                elif state == 'FAILED':
                    print("Job Failed!", flush=True)
                    break
            else:
                print(f"Poll Failed: {r.text[:100]}", flush=True)
            
            time.sleep(2)
        except Exception as e:
            print(f"Poll Error: {e}", flush=True)

if __name__ == "__main__":
    test_async()
