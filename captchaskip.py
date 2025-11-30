import requests
from bs4 import BeautifulSoup
import user_agent
import time
import os
import json


def findToken():
    session = requests.Session()
    headers = {
        "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
        "accept-language": "en-US,en;q=0.8",
        "user-agent": user_agent.generate_user_agent(),
    }

    response = session.get("https://ocr.ac/", headers=headers)
    soup = BeautifulSoup(response.content, "html.parser")

    token = None
    meta_token = soup.find("meta", {"name": "_token"})
    if meta_token:
        token = meta_token.get("content")


    return token, session


def upload_captcha(token, session, filename):
    if not os.path.exists(filename):
        print(f"Error: File '{filename}' not found!")
        return None

    headers = {
        "accept": "*/*",
        "accept-language": "en-US,en;q=0.8",
        "origin": "https://ocr.ac",
        "referer": "https://ocr.ac/",
        "x-requested-with": "XMLHttpRequest",
        "user-agent": user_agent.generate_user_agent(),
    }

    try:
        with open(filename, "rb") as f:
            files = {
                "file": (filename, f, "image/jpeg"),
                "data": (
                    None,
                    '{"req_type":"upload","method":"choose","file":{},"name":"'
                    + filename
                    + '","size":'
                    + str(os.path.getsize(filename))
                    + ',"ext":"jpg","allowedExts":".jpg, .jpeg, .png, .gif, .jfif, .webp, .bmp, .pdf","error":"","time":'
                    + str(int(time.time() * 1000))
                    + ',"url":"blob:https://ocr.ac/d4b75607-feac-4dd3-8e13-4045b0047e47","blob":"blob:https://ocr.ac/d4b75607-feac-4dd3-8e13-4045b0047e47"}',
                ),
                "_token": (None, token),
            }

            response = session.post(
                "https://ocr.ac/upload", headers=headers, files=files
            )
            return response

    except Exception as e:
        print(f"Error uploading file: {e}")
        return None


def skip_captcha(token, session, uploaded_filename):
    headers = {
        "accept": "application/json, text/javascript, */*; q=0.01",
        "content-type": "application/x-www-form-urlencoded; charset=UTF-8",
        "x-requested-with": "XMLHttpRequest",
        "user-agent": user_agent.generate_user_agent(),
    }

    data = {
        "_token": token,
        "tool": "ocr",
        "file": uploaded_filename,
    }

    response = session.post("https://ocr.ac/action", headers=headers, data=data)
    return response


def get_captcha_result(token, session, uploaded_filename):
    headers = {
        "accept": "application/json, text/javascript, */*; q=0.01",
        "x-requested-with": "XMLHttpRequest",
        "user-agent": user_agent.generate_user_agent(),
    }

    params = {"_token": token, "file": uploaded_filename, "tool": "ocr"}

    response = session.get("https://ocr.ac/action", headers=headers, params=params)
    return response


def Skip_captchaFromFn(file_name):
    token, session = findToken()
    if token:
        upload_response = upload_captcha(token, session, file_name)
        if upload_response and upload_response.status_code == 200:
            uploaded_filename = upload_response.text.strip()
            process_response = skip_captcha(token, session, uploaded_filename)
            if process_response:
                return process_response.text
            else:
                print("Failed to process captcha")
                return None
        else:
            print("Failed to upload file")
            return None
    else:
        print("No token found")
    return None