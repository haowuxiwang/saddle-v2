import requests
import base64
import io
from PIL import Image

def get_dummy_image_bytes():
    img = Image.new('RGB', (100, 100), color='white')
    buf = io.BytesIO()
    img.save(buf, format='JPEG')
    return buf.getvalue()

JOB_URL = "https://paddleocr.aistudio-app.com/api/v2/ocr/jobs"
TOKEN = "26f37846752b6d93003fd17cdb6182a9fda4ab94"
MODEL = "PaddleOCR-VL-1.5"

def test_multipart_token_in_url():
    print(f"\n--- Testing Multipart (Auth in URL) ---")
    url = f"{JOB_URL}?access_token={TOKEN}"
    
    img_bytes = get_dummy_image_bytes()
    
    # Files: key='image'
    files = {
        'image': ('test.jpg', img_bytes, 'image/jpeg')
    }
    
    # Data: model
    data = {
        'model': MODEL
    }
    
    try:
        response = requests.post(url, files=files, data=data)
        print(f"Status: {response.status_code}")
        print(f"Response: {response.text}")
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    test_multipart_token_in_url()
