"""The web server."""
from fastapi import FastAPI

app = FastAPI(title="job-match-agent")


@app.get("/health")
def health():
    return {"status": "ok"}
