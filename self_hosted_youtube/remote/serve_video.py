import time
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse

app = FastAPI()

VIDEO_PATH = Path("Wildebeest_ The Great Migration & Survival _ African Wildlife Documentary.mp4")

PAGE = f"""
<video src="/video" controls width="800"></video>
<p><a href="/video" download={VIDEO_PATH}>Download</a></p>
<p>Title: "Wildebeest: The Great Migration & Survival | African Wildlife Documentary"</p>
<p>Author: "Wildlife Wonderscape" (YouTube channel)</p>
<p>YouTube link: "https://www.youtube.com/watch?v=tX-TooRdaXk"</p>
<p>License (Dutch text): "Creative Commons-licentie - Naamsvermelding (hergebruik toegestaan)"</p>
"""

@app.get(path="/")
def index():
    return HTMLResponse(PAGE)

@app.api_route(path="/video", methods=["GET", "HEAD"])
def video():
    return FileResponse(
        path=VIDEO_PATH,
        media_type="video/mp4",
        headers={"Cache-control": "no-store",}
    )

@app.get("/mark")
def mark(run: str, event: str):
    """Mark timestamp to identify experiment timestamps."""
    with open("marks.csv", "a") as f:
        f.write(f"{run},{event},{time.time():.3f}\n")
    return {}
