import os
import random

from fastapi import FastAPI

app = FastAPI()

MESSAGES = [
    "Ship small, ship often.",
    "Every deploy is a rehearsal for rollback.",
    "If it isn't monitored, it isn't in production.",
    "Promote the same build, never rebuild.",
    "second one.",
    "test chech.",
    "Automate the boring parts.",
]


@app.get("/message")
def message():
    return {
        "message": random.choice(MESSAGES),
        "version": os.getenv("APP_VERSION", "local"),
        "env": os.getenv("ENV_NAME", "local"),
    }


@app.get("/healthz")
def healthz():
    return {"status": "ok"}
