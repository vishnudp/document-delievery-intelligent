from __future__ import annotations

from app.tools.base import HealthResult, Integration, Tool, ToolResult, ToolSpec
from app.tools.http import HttpClient


class PostmanIntegration(Integration):
    """Postman API (read-only). Collections are imported in step 6; file upload is the fallback when a URL is not readable."""

    name = "postman"

    def __init__(self, api_key: str):
        self.http = HttpClient("https://api.getpostman.com", headers={"X-Api-Key": api_key})

    async def health(self) -> HealthResult:
        r = await self.http.get("/me")
        user = r.json().get("user", {})
        return HealthResult(integration=self.name, ok=True, mode="live",
                            detail=f"connected as {user.get('username', 'api key user')}")

    async def get_collection(self, collection_uid: str) -> ToolResult:
        r = await self.http.get(f"/collections/{collection_uid}")
        return ToolResult(ok=True, data=r.json(), source_ref=f"POSTMAN:{collection_uid}")

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="postman.get_collection", integration=self.name,
                              description="Fetch a Postman collection (v2.1 JSON) by uid. Secrets are redacted.",
                              input_schema={"type": "object", "additionalProperties": False,
                                            "required": ["collection_uid"],
                                            "properties": {"collection_uid": {"type": "string", "minLength": 3}}}),
                     self.get_collection)]
