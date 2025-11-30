import requests
import user_agent
import uuid
import hashlib
from captchaskip import Skip_captchaFromFn as step4_Skip_captchaFromFn
import json

# =============================
# 1) Create a single session
# =============================
session = requests.Session()


# =============================
# 2) Generate dynamic device fingerprint (but stable inside session)
# =============================
def generate_device_id():
    raw = str(uuid.uuid4()).encode()
    return hashlib.md5(raw).hexdigest()


DEVICE_ID = generate_device_id()
USER_AGENT = user_agent.generate_user_agent()


def askUserRegOrNo():
    choice = input("Do you want to register a new account? (y/n): ").strip().lower()
    return choice == "y"


# =============================
# Base headers for all requests
# =============================
def get_headers():
    return {
        "Accept": "*/*",
        "Accept-Language": "en-US,en;q=0.9",
        "Connection": "keep-alive",
        "DeviceId": DEVICE_ID,
        "User-Agent": USER_AGENT,
        "Referer": "https://www.asiacell.com/en/personal/my-account/login?afterLogin=%252Fen%252Fpersonal%252Fmy-account",
        "Sec-Fetch-Dest": "empty",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Site": "same-origin",
        "Sec-GPC": "1",
        "sec-ch-ua": '"Chromium";v="142", "Brave";v="142", "Not_A Brand";v="99"',
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": '"Windows"',
    }


# =============================
# Step 1 — Prepare
# =============================
def step1_prepare():
    params = {
        "uri": "accessibility-settings",
        "lang": "en",
    }

    response = session.get(
        "https://www.asiacell.com/api/v1/pageData", headers=get_headers(), params=params
    )

    try:
        json_response = response.json()
    except:
        print("Step1: Response not JSON")
        return None

    if json_response.get("success"):
        print("✔ Step1 OK")
    else:
        print("❌ Step1 Error:", json_response)
        return None


# =============================
# Step 2 — Get Captcha
# =============================
def step2_getCaptchaPhotoID():
    params = {"lang": "en"}

    response = session.post(
        "https://www.asiacell.com/api/v1/captcha",
        headers=get_headers(),
        params=params,
        json={},
    )

    try:
        json_response = response.json()
    except:
        print("Step2: Response not JSON")
        return None

    if json_response.get("success"):
        cap = json_response["captcha"]["resourceUrl"]
        print("✔ Step2 OK — Captcha URL:", cap)
        PID = cap.split("PID=")[-1]
        return PID
    else:
        print("❌ Step2 Error:", json_response)
        return None


def step3_DownloadCaptchaImage(pid):
    headers = get_headers()
    if isinstance(pid, str) and pid.startswith("http"):
        url = pid
    else:
        url = f"https://www.asiacell.com/captcha?PID={pid}"

    try:
        response = session.get(url, headers=headers, stream=True, timeout=10)
        response.raise_for_status()
    except Exception as e:
        print("❌ Step3 Error: Unable to download captcha image:", e)
        return None

    content_type = response.headers.get("Content-Type", "")
    if "image" not in content_type:
        print("❗ Step3 Warning: Response content-type is", content_type)

    try:
        with open("captcha_image.png", "wb") as f:
            for chunk in response.iter_content(8192):
                if chunk:
                    f.write(chunk)
        print("✔ Step3 OK — Captcha image downloaded as captcha_image.png")
        return "captcha_image.png"
    except Exception as e:
        print("❌ Step3 Error: Failed to save image:", e)
        return None


# =============================
# Step 5 — Login
# =============================
def step5_login(phone, captcha_code):
    json_data = {
        "username": phone,
        "captchaCode": captcha_code,
    }

    params = {"lang": "en"}

    response = session.post(
        "https://www.asiacell.com/api/v1/login",
        headers=get_headers(),
        params=params,
        json=json_data,
    )

    try:
        res = response.json()
    except:
        print("Step5: Response not JSON")
        return False

    if res.get("success"):
        print("✔ Step5 OK — Logged in:", res.get("message"))
        return True
    else:
        print("❌ Step5 Error:", res)
        return False


# =============================
# Step 6 — Verify OTP
# =============================
def step6_verifyOTP(pid, otp_code):
    headers = get_headers()
    params = {
        "lang": "en",
    }
    json_data = {
        "PID": pid,
        "passcode": otp_code,
    }
    response = session.post(
        "https://www.asiacell.com/api/v1/smsvalidation",
        headers=headers,
        params=params,
        json=json_data,
    )
    try:
        res = response.json()
        if res.get("success"):
            print("✔ Step6 OK — OTP Verified. Access Token:", res.get("access_token"))
            with open("access_token.txt", "w") as f:
                f.write(res.get("access_token"))
            return res.get("access_token")
        else:
            print("❌ Step6 Error:", res)
            return None
    except:
        print("Step6: Response not JSON")
        return None


def step7_getAccountInfo(access_token):
    headers = get_headers()
    headers["Authorization"] = f"Bearer {access_token}"
    params = {
        "lang": "en",
    }
    response = session.get(
        "https://www.asiacell.com/api/v1/profile",
        headers=headers,
        params=params,
    )
    try:
        res = response.json()
        if res.get("success"):
            account_data = res.get("data", {})
            bodies = account_data.get("bodies", [])
            for body in bodies:
                if body.get("type") == "balance" and "PREPAID BALANCE" in body.get(
                    "title", ""
                ):
                    balance_items = body.get("items", [])
                    if balance_items:
                        balance_value = balance_items[0].get("value")
                        print(f"✔ Step7 OK — Prepaid Balance: {balance_value} IQD")
                        return balance_value

            print("❌ Step7 Error: Prepaid balance not found in response")
            return None
        else:
            print("❌ Step7 Error:", res)
            return None
    except Exception as e:
        print(f"Step7: Error parsing JSON - {e}")
        return None


# =============================
# Helper function to load saved access token
# =============================
def load_access_token():
    try:
        with open("access_token.txt", "r") as f:
            token = f.read().strip()
            return token
    except FileNotFoundError:
        print("❌ No access token found. Please register first.")
        return None
    except Exception as e:
        print(f"❌ Error loading access token: {e}")
        return None

def register_account(phone_num=None):
    """Register account for bot use - can be called with phone number parameter"""
    try:
        step1_prepare()
        capPid = step2_getCaptchaPhotoID()
        if not capPid:
            print("❌ Cannot proceed without Captcha PID. Exiting.")
            return None

        captcha_url = "https://www.asiacell.com/captcha?PID=" + capPid
        step3_DownloadCaptchaImage(captcha_url)
        captchaCode = step4_Skip_captchaFromFn("captcha_image.png")
        print("✔ Step4 OK — Captcha code extracted! code is " + captchaCode)

        phoneNum = phone_num
        if phoneNum:
            s5 = step5_login(phoneNum, captchaCode)
            if s5:
                return {'pid': capPid, 'captcha_code': captchaCode}
            else:
                print("❌ Login failed.")
                return None
        else:
            print("❌ No phone number provided.")
            return None
    except Exception as e:
        print(f"❌ Error during registration: {e}")
        return None
# =============================
