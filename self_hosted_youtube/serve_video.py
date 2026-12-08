from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse

app = FastAPI()

VIDEO_PATH = Path("video_data", "Wildebeest_ The Great Migration & Survival _ African Wildlife Documentary.mp4")

PAGE = f"""
<video src="/video" controls width="800"></video>
<p><a href="/video" download={VIDEO_PATH}>Download</a></p>
"""
# <p>TODO: title, author, link to source, licence</p>
# """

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
