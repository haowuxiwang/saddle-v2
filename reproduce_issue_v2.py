import requests
import base64
import io
from PIL import Image

def get_dummy_image_b64(fmt='PNG'):
    img = Image.new('RGB', (100, 100), color='black') # Black image with white text?
    # Let's draw some text if possible, but simple image should be fine for 500 check.
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return base64.b64encode(buf.getvalue()).decode('utf-8')

JOB_URL = "https://paddleocr.aistudio-app.com/api/v2/ocr/jobs"
TOKEN = "26f37846752b6d93003fd17cdb6182a9fda4ab94"
MODEL = "PaddleOCR-VL-1.5"

def test_config(name, params_in_url=None, data_dict=None):
    print(f"\n--- Testing: {name} ---")
    
    headers = {'Content-Type': 'application/x-www-form-urlencoded'}
    url = f"{JOB_URL}?access_token={TOKEN}"
    
    if params_in_url:
        for k, v in params_in_url.items():
            url += f"&{k}={v}"
            
    try:
        response = requests.post(url, headers=headers, data=data_dict)
        print(f"Status: {response.status_code}")
        print(f"Response: {response.text}")
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    b64 = get_dummy_image_b64('PNG')
    
    # 1. Model in URL
    test_config("Model in URL", {'model': MODEL}, {'image': b64})
    
    # 2. Baseline (No model) - to see if message changes
    test_config("No Model", None, {'image': b64})
    
    # 3. Model in Data (PNG)
    test_config("Model in Data (PNG)", None, {'image': b64, 'model': MODEL})
    
    # 4. Extra params
    test_config("With lang=ch", None, {'image': b64, 'model': MODEL, 'lang': 'ch'})
