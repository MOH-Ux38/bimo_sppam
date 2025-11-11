from flask import Flask, request, jsonify
import json, os, asyncio, httpx, threading
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
import time

app = Flask(__name__)
ACCOUNTS_FILE = 'a.json'

KEY = bytes([89, 103, 38, 116, 99, 37, 68, 69, 117, 104, 54, 37, 90, 99, 94, 56])
IV = bytes([54, 111, 121, 90, 68, 114, 50, 50, 69, 51, 121, 99, 104, 106, 77, 37])

CONCURRENCY = 200
REQUEST_TIMEOUT = 4.5
RETRY_WAIT = 0.1
RUN_DURATION = 3600

def load_accounts():
    if os.path.exists(ACCOUNTS_FILE):
        with open(ACCOUNTS_FILE) as f:
            return json.load(f)
    return {}

def encrypt_data(plain_hex):
    plain_bytes = bytes.fromhex(plain_hex)
    cipher = AES.new(KEY, AES.MODE_CBC, IV)
    return cipher.encrypt(pad(plain_bytes, AES.block_size)).hex()

def encode_id(number):
    number = int(number)
    encoded = []
    while True:
        byte = number & 0x7F
        number >>= 7
        if number:
            byte |= 0x80
        encoded.append(byte)
        if not number:
            break
    return bytes(encoded).hex()

def chunked_iterable(data, size):
    it = iter(data)
    while True:
        chunk = []
        try:
            for _ in range(size):
                chunk.append(next(it))
        except StopIteration:
            if chunk:
                yield chunk
            break
        yield chunk

async def fetch_token_single(client, uid, pwd, timeout):
    url = f"https://mero-king-api-jwt.vercel.app/get?uid={uid}&password={pwd}"
    try:
        r = await client.get(url, timeout=timeout)
        data = r.json()
        if data.get("status") == "success" and "token" in data:
            return uid, data["token"]
        return uid, None
    except:
        return uid, None

async def send_friend_single(client, token, enc_data, timeout):
    headers = {
        "Authorization": f"Bearer {token}",
        "X-Unity-Version": "2018.4.11f1",
        "X-GA": "v1 1",
        "ReleaseVersion": "OB51",
        "Content-Type": "application/x-www-form-urlencoded",
        "User-Agent": "Dalvik/2.1.0 (Linux; Android 9)",
        "Connection": "Keep-Alive",
        "Accept-Encoding": "gzip"
    }
    try:
        r = await client.post(
            "https://clientbp.ggblueshark.com/RequestAddingFriend",
            headers=headers,
            content=bytes.fromhex(enc_data),
            timeout=timeout
        )
        return "نجاح" if r.status_code == 200 else "فشل"
    except:
        return "فشل"

def run_background(uid, accounts, enc_data):
    async def runner():
        start_time = time.time()
        end_time = start_time + RUN_DURATION

        limits = httpx.Limits(max_connections=CONCURRENCY*5, max_keepalive_connections=CONCURRENCY)
        timeout = httpx.Timeout(REQUEST_TIMEOUT)

        async with httpx.AsyncClient(limits=limits, timeout=timeout, headers={"Connection": "keep-alive"}) as client:
            while time.time() < end_time:
                valid_tokens_map = {}
                for chunk in chunked_iterable(accounts.items(), CONCURRENCY):
                    tasks = [fetch_token_single(client, acc_uid, pwd, timeout) for acc_uid, pwd in chunk]
                    results_tokens = await asyncio.gather(*tasks)
                    for acc_uid, token in results_tokens:
                        if token:
                            valid_tokens_map[acc_uid] = token

                tasks = [send_friend_single(client, token, enc_data, timeout) for _, token in valid_tokens_map.items()]
                await asyncio.gather(*tasks)
                await asyncio.sleep(RETRY_WAIT)

    asyncio.run(runner())

@app.route('/SPM', methods=['GET'])
def like_handler():
    uid = request.args.get("uid")
    if not uid:
        return jsonify({"error": "يجب تقديم UID"}), 400

    accounts = load_accounts()
    if not accounts:
        return jsonify({"error": "ملف الحسابات فارغ"}), 400

    enc_id = encode_id(uid)
    payload = f"08a7c4839f1e10{enc_id}1801"
    enc_data = encrypt_data(payload)

    # تشغيل العملية في خلفية Thread لتجنب مشاكل asyncio مع Flask
    threading.Thread(target=run_background, args=(uid, accounts, enc_data), daemon=True).start()

    # الرد الفوري جدًا
    return jsonify({
        "bot": "Bimo Bot",
        "الهدف": uid,
        "الحالة": "⚡ تم بدء العملية في الخلفية"
    })

@app.route('/')
def home():
    return jsonify({
        "status": "نشط ✅",
        "endpoint": "/SPM?uid=123456789&c=200",
        "الوصف": "Bimo Bot يُرسل طلبات صداقة بشكل مستمر للحسابات التي حصلت على توكن.",
        "🧠 مصدر التوكن": "https://mero-king-api-jwt.vercel.app/get?uid={uid}&password={password}",
        "⚙️ مبرمج": "t.me/BLRXTEAM02 ⚡"
    })

if __name__ == '__main__':
    app.run('0.0.0.0', 5000)