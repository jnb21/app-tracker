"""Creates the FastAPI app. Each feature's routes are mounted here."""

from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="App Tracker API")


class HealthResponse(BaseModel):
    status: Literal["ok"]


@app.get("/api/health")
def health() -> HealthResponse:
    return HealthResponse(status="ok")
