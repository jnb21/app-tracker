"""Response bodies: the API contract for key points (decision 11)."""

from typing import Literal, Self

from pydantic import BaseModel

from app.keypoints.models import KeyPoints


class KeyPointsResponse(BaseModel):
    # unavailable: too short to need them, a limit was reached, or Claude couldn't be used.
    status: Literal["pending", "ready", "unavailable"]
    requirements: list[str] = []
    nice_to_have: list[str] = []
    responsibilities: list[str] = []

    @classmethod
    def of(cls, points: KeyPoints | None) -> Self:
        if points is None or points.status == "failed":
            return cls(status="unavailable")
        return cls.model_validate({name: getattr(points, name) for name in cls.model_fields})
