import requests
import base64
import io
from PIL import Image, ImageDraw

def get_text_image_b64():
    img = Image.new('RGB', (400, 100), color='white')
    d = ImageDraw.Draw(img)
    # We don't have fonts loaded, but default works for simple text usually, 
    # or just lines/shapes to make it non-blank.
    d.text((10,10), "Hello World", fill=(0,0,0))
    d.rectangle([20, 20, 80, 80], outline="black")
    
    buf = io.BytesIO()
    img.save(buf, format='JPEG')
    return base64.b64encode(buf.getvalue()).decode('utf-8')

JOB_URL = "https://paddleocr.aistudio-app.com/api/v2/ocr/jobs"
TOKEN = "26f37846752b6d93003fd17cdb6182a9fda4ab94"
MODEL = "PaddleOCR-VL-1.5"

def test_json_variations():
    print("--- Testing JSON Variations ---")
    url = JOB_URL # Try without token in URL first? Or with?
    # Usually token in URL is safest for AISTUDIO.
    url_with_token = f"{JOB_URL}?access_token={TOKEN}"
    
    b64 = get_text_image_b64()
    headers = {'Content-Type': 'application/json'}
    
    # 1. JSON with token in body
    print("\n1. JSON with token in body")
    data = {
        'image': b64,
        'model': MODEL,
        'access_token': TOKEN
    }
    try:
        r = requests.post(url, headers=headers, json=data)
        print(f"Status: {r.status_code}")
        print(f"Response: {r.text}")
    except Exception as e: print(e)

    # 2. JSON with token in URL
    print("\n2. JSON with token in URL")
    data = {
        'image': b64,
        'model': MODEL
    }
    try:
        r = requests.post(url_with_token, headers=headers, json=data)
        print(f"Status: {r.status_code}")
        print(f"Response: {r.text}")
    except Exception as e: print(e)

    # 3. JSON with 'images' list
    print("\n3. JSON with 'images' list")
    data = {
        'images': [b64],
        'model': MODEL
    }
    try:
        r = requests.post(url_with_token, headers=headers, json=data)
        print(f"Status: {r.status_code}")
        print(f"Response: {r.text}")
    except Exception as e: print(e)

if __name__ == "__main__":
    test_json_variations()
