#!/usr/bin/env python3
# bulk_name_changer_console.py
import requests, time, json, csv
from pathlib import Path

# ---------- إعدادات ----------
INPUT_FILE = "a.json"   # ملف JSON أو TXT
OUTPUT_CSV = "results_console.csv"
JWT_ENDPOINT = "https://jwt-maker-danger.vercel.app/token"
NAME_CHANGE_ENDPOINT = "https://ff-nickname-change.onrender.com/name-change"
BASE_NAME = "BLRX_M9WD"
START_COUNTER = 1
SLEEP_BETWEEN = 0.35
RETRIES = 2
TIMEOUT = 15
# ------------------------------------

def read_accs(path):
    p = Path(path)
    if not p.exists():
        print(f"{path} not found"); return []
    txt = p.read_text(encoding="utf-8").strip()
    accs=[]
    try:
        j = json.loads(txt)
        if isinstance(j, dict):
            for k,v in j.items(): accs.append((str(k), str(v)))
        elif isinstance(j,list):
            for item in j:
                if isinstance(item,str) and ":" in item:
                    uid,pwd = item.split(":",1); accs.append((uid,pwd))
                elif isinstance(item, dict):
                    uid = item.get("uid") or item.get("id") or item.get("external_uid")
                    pwd = item.get("password") or item.get("pwd")
                    if uid and pwd: accs.append((str(uid), str(pwd)))
        if accs: return accs
    except: pass
    for l in txt.splitlines():
        l = l.strip()
        if ":" in l:
            uid,pwd = l.split(":",1)
            accs.append((uid,pwd))
    return accs

def get_jwt(uid,pwd):
    url = f"{JWT_ENDPOINT}?uid={uid}&password={pwd}"
    for _ in range(RETRIES+1):
        try:
            r = requests.get(url, timeout=TIMEOUT)
            j = r.json()
            token = j.get("token")
            decoded = j.get("decoded_token")
            if token: return token, decoded, json.dumps(j, ensure_ascii=False)
        except: time.sleep(1)
    return None,None,"Failed to get token"

def change_name(token,new_name):
    try:
        r = requests.get(NAME_CHANGE_ENDPOINT, params={"token":token,"name":new_name}, timeout=TIMEOUT)
        try:
            j=r.json()
            if str(j.get("status")).lower()=="success": return True,r.status_code,json.dumps(j,ensure_ascii=False)
            return False,r.status_code,json.dumps(j,ensure_ascii=False)
        except: txt=r.text; ok=(r.status_code==200 and "success" in txt.lower()); return ok,r.status_code,txt
    except Exception as e:
        return False,0,f"exception:{e}"

def main():
    accs = read_accs(INPUT_FILE)
    if not accs:
        print("No accounts found.")
        return

    results=[]
    counter = START_COUNTER

    for idx,(uid,pwd) in enumerate(accs,1):
        print(f"{idx}. {uid} | ⏳ جاري المعالجة...")
        token, decoded, raw = get_jwt(uid,pwd)
        new_name = f"{BASE_NAME}{counter}"
        counter +=1

        if not token:
            status_icon = "❌"
            reason = raw
        else:
            ok, http_status, resp = change_name(token, new_name)
            status_icon = "✅" if ok else "❌"
            reason = resp

        decoded_str = json.dumps(decoded, ensure_ascii=False) if decoded else ""
        print(f"    {status_icon} | New Name: {new_name} | Token: {token[:30] if token else ''} | Reason: {reason[:80]}")

        results.append({
            "index": idx,
            "uid": uid,
            "password": pwd,
            "token": token or "",
            "decoded_token": decoded_str,
            "new_name": new_name,
            "status": status_icon,
            "reason": reason
        })
        time.sleep(SLEEP_BETWEEN)

    # حفظ النتائج
    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=results[0].keys())
        writer.writeheader()
        for row in results:
            writer.writerow(row)
    print(f"\nDone. Results saved in {OUTPUT_CSV}")

if __name__=="__main__":
    main()