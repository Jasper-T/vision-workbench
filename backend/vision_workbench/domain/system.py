from typing import Literal

from pydantic import BaseModel


class EngineHandshakeV2(BaseModel):
    status: Literal["ok"] = "ok"
    api_version: Literal["v2"] = "v2"
    app_version: str
    dsetkit_version: str
    capabilities: list[str]
    authentication: Literal["bearer", "none"]
