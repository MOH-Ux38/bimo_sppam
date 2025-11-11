# app.py
from flask import Flask, request, jsonify
import json, os, asyncio, httpx, time, threading
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

app = Flask(__name__)
ACCOUNTS_FILE = 'a.json'

# ===== مفاتيح التشفير =====
KEY = bytes([89,103,38,116,99,37,68,69,117,104,54,37,90,99,94,56])
IV  = bytes([54,111,121,90,68,114,50,50,69,51,121,99,104,106,77,37])

# ===== إعدادات أساسية =====
CONCURRENCY = 200
REQUEST_TIMEOUT = 2.0
RETRY_WAIT = 0.1

# الفاصل الثابت (ثواني) كما طلبت: 5s
FIXED_INTERVAL = 5.0

# -------------------------
def load_accounts():
    if os.path.exists(ACCOUNTS_FILE):
        with open(ACCOUNTS_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
            if isinstance(data, dict):
                return {str(k): str(v) for k, v in data.items()}
    return {}

def encrypt_data(plain_hex):
    plain_bytes = bytes.fromhex(plain_hex) if isinstance(plain_hex, str) else plain_hex
    cipher = AES.new(KEY, AES.MODE_CBC, IV)
    ct = cipher.encrypt(pad(plain_bytes, AES.block_size))
    return ct.hex()

def encode_id(number):
    number = int(number)
    encoded_bytes = []
    while True:
        byte = number & 0x7F
        number >>= 7
        if number:
            byte |= 0x80
        encoded_bytes.append(byte)
        if not number:
            break
    return bytes(encoded_bytes).hex()

# -------------------------
# شبكات: جلب توكن (إن أمكن) ثم إرسال طلب (نستخدم أي توكن نتحصل عليه، وإذا لم نتحصل نستخدم علامة INVALID-uid)
# -------------------------
async def fetch_token_once(client, uid, pwd, timeout):
    url = f"https://jwt-maker-danger.vercel.app/token?uid={uid}&password={pwd}"
    try:
        r = await client.get(url, timeout=timeout)
        return r.json().get("token")
    except:
        return None

async def send_friend_once(client, token, enc_data, timeout):
    url = "https://clientbp.ggblueshark.com/RequestAddingFriend"
    headers = {
        "Authorization": f"Bearer {token}",
        "X-Unity-Version": "2018.4.11f1",
        "X-GA": "v1 1",
        "ReleaseVersion": "OB50",
        "Content-Type": "application/x-www-form-urlencoded",
        "User-Agent": "Dalvik/2.1.0 (Linux; Android 9)",
        "Connection": "Keep-Alive",
        "Accept-Encoding": "gzip"
    }
    try:
        r = await client.post(url, headers=headers, content=bytes.fromhex(enc_data), timeout=timeout)
        return r.status_code
    except:
        return 500

async def process_account(client, sem, uid, pwd, enc_data, timeout):
    """
    لجولة واحدة: نحاول جلب التوكن بسرعة، إذا فشل نستخدم توكن مؤقت INVALID-<uid>،
    ثم نرسل طلب الصداقة باستخدام هذا التوكن.
    """
    async with sem:
        token = await fetch_token_once(client, uid, pwd, timeout)
        if not token:
            token = f"INVALID-{uid}"
        status = await send_friend_once(client, token, enc_data, timeout)
        return uid, token, status

# -------------------------
# المكرر: يعمل كل fixed_interval ثانية بالضبط (يحسب زمن الجولة وينام الفرق)
# -------------------------
def start_fixed_repeater(uid_target, enc_data, concurrency, request_timeout):
    def runner():
        asyncio.run(fixed_repeater_loop(uid_target, enc_data, concurrency, request_timeout))
    t = threading.Thread(target=runner, daemon=True)
    t.start()
    return t

async def fixed_repeater_loop(uid_target, enc_data, concurrency, request_timeout):
    accounts = load_accounts()
    if not accounts:
        print("ملف الحسابات فارغ — المكرر توقف.")
        return

    timeout = httpx.Timeout(request_timeout)
    limits = httpx.Limits(max_connections=max(50, concurrency*3), max_keepalive_connections=max(50, concurrency*2))
    sem = asyncio.Semaphore(min(concurrency, 400))

    async with httpx.AsyncClient(limits=limits, timeout=timeout) as client:
        round_no = 0
        while True:
            round_no += 1
            round_start = time.time()

            # شغّل كل الطلبات بالتوازي المحدد
            tasks = [process_account(client, sem, uid, pwd, enc_data, timeout) for uid, pwd in accounts.items()]
            success = 0
            fail = 0

            # استقبل النتائج فور توافرها
            for fut in asyncio.as_completed(tasks):
                try:
                    uid_r, token_r, status = await fut
                    if status == 200:
                        success += 1
                    else:
                        fail += 1
                except:
                    fail += 1

            elapsed = time.time() - round_start
            # نحسب وقت النوم لضمان أن الفاصل ثابت FIXED_INTERVAL
            sleep_time = FIXED_INTERVAL - elapsed
            if sleep_time < 0:
                sleep_time = 0.0

            # طباعة موجزة لكل جولة
            print(f"[FixedRepeater] round={round_no} | success={success} fail={fail} | took={elapsed:.2f}s | sleeping={sleep_time:.2f}s")

            # ننتظر الفرق (قد يكون 0 إذا الجولة أخذت أطول من الفاصل)
            await asyncio.sleep(sleep_time)

# -------------------------
# Endpoint لبدء المكرر الثابت
# -------------------------
@app.route('/SPM', methods=['GET'])
def spm_handler():
    uid = request.args.get("uid")
    if not uid:
        return jsonify({"error": "يجب تقديم UID"}), 400

    accounts = load_accounts()
    if not accounts:
        return jsonify({"error": "ملف الحسابات فارغ"}), 400

    enc_id = encode_id(uid)
    payload = f"08a7c4839f1e10{enc_id}1801"
    try:
        enc_data = encrypt_data(payload)
    except Exception as e:
        return jsonify({"error": "خطأ في التشفير", "detail": str(e)}), 500

    # استخدم القيم الافتراضية أو باراميتر لتغيير concurrency/timeout إن رغبت،
    # لكن الفاصل ثابت بـ 5s كما طلبت.
    try:
        concurrency = int(request.args.get("c", CONCURRENCY))
    except:
        concurrency = CONCURRENCY
    try:
        request_timeout = float(request.args.get("t", REQUEST_TIMEOUT))
    except:
        request_timeout = REQUEST_TIMEOUT

    repeat_flag = request.args.get("repeat", "0") in ("1", "true", "yes")
    if repeat_flag:
        start_fixed_repeater(uid, enc_data, concurrency, request_timeout)
        return jsonify({"status": "مكرر ثابت بدأ كل 5 ثواني ✅", "interval_seconds": FIXED_INTERVAL})
    else:
        return jsonify({"status": "مكرر لم يبدأ — ضع repeat=1 لتشغيل المكرر الثابت كل 5 ثواني"})

@app.route('/')
def home():
    return jsonify({
        "status": "نشط ✅",
        "usage": "/SPM?uid=TARGET_UID&repeat=1   (المكرر الثابت كل 5s يبدأ)",
        "notes": "المكرر يرسل لجميع الحسابات في a.json في كل جولة — حتى لو فشل جلب التوكن."
    })

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=False)