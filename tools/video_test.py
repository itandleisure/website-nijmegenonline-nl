"""Tijdelijk: zoekt uit welke manier van uploaden Instagram accepteert. Maakt alleen containers, plaatst niets."""
import json, os, pathlib, sys, time, requests
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import video, social

m = video.Meta()
raw = "https://raw.githubusercontent.com/%s/%s/proef/" % (os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_REF_NAME"])

def status(cid):
    for _ in range(24):
        s = m.vraag("GET", "/" + cid, fields="status_code,status", access_token=m.token)
        if s.get("status_code") in ("FINISHED", "ERROR", "EXPIRED"):
            return s
        time.sleep(10)
    return s

for naam in ["v.mp4", "v48.mp4"]:
    pad = pathlib.Path("proef") / naam
    # 1. directe upload
    for label, token in [("systeemtoken", os.environ["META_TOKEN"]), ("paginatoken", m.token)]:
        c = m.vraag("POST", "/%s/media" % m.ig, media_type="REELS", upload_type="resumable", caption="test", access_token=m.token)
        data = pad.read_bytes()
        r = requests.post(c["uri"], headers={"Authorization": "OAuth " + token, "offset": "0", "file_size": str(len(data))}, data=data, timeout=600)
        print("TEST", naam, "resumable", label, r.status_code, r.text[:300])
        if r.status_code < 400:
            print("TEST", naam, "resumable", label, "status", status(c["id"]))
    # 2. via url
    try:
        c = m.vraag("POST", "/%s/media" % m.ig, media_type="REELS", video_url=raw + naam, caption="test", access_token=m.token)
        print("TEST", naam, "video_url raw", status(c["id"]))
    except RuntimeError as f:
        print("TEST", naam, "video_url raw fout", f)
# trigger
