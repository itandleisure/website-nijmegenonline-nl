"""Tijdelijk: test de route via video-bestanden. Maakt alleen een container, plaatst niets."""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import video
link = video.openbare_link("_video/t.mp4")
print("TEST link", link)
m = video.Meta()
for soort in ["link", "pagina"]:
    try:
        if soort == "link":
            c = m.vraag("POST", "/%s/media" % m.ig, media_type="REELS", video_url=link, caption="test", access_token=m.token)
        else:
            c = m.vraag("POST", "/%s/media" % m.ig, media_type="REELS", upload_type="resumable", caption="test", access_token=m.token)
            m.upload(c["uri"], "_video/t.mp4")
        import time
        for _ in range(24):
            s = m.vraag("GET", "/" + c["id"], fields="status_code,status", access_token=m.token)
            if s.get("status_code") in ("FINISHED", "ERROR", "EXPIRED"):
                break
            time.sleep(10)
        print("TEST", soort, s)
    except RuntimeError as f:
        print("TEST", soort, "fout", str(f)[:300])
