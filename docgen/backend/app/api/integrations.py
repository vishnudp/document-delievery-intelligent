from fastapi import APIRouter, Depends

from app.api.deps import get_container
from app.container import Container

router = APIRouter(prefix="/api/integrations", tags=["integrations"])


@router.get("")
def list_integrations(c: Container = Depends(get_container)):
    """Lists the configured integrations (for example Jira, Confluence, GitHub) with their mode (live or mock) and the tools each one offers, with
    name, description and input schema.
    """
    out = []
    for name, integ in c.tools.integrations().items():
        out.append({"name": name, "mode": "mock" if integ.mock else "live",
                    "tools": [t.spec.model_dump() for t in integ.tools()]})
    return out


@router.post("/{name}/health")
async def integration_health(name: str, c: Container = Depends(get_container)):
    """Checks whether one integration can be reached with its credentials. `name` is the integration name from the list. Returns integration, `ok`,
    `mode` (live, mock or disabled), `detail` and `checked_scopes`.
    """
    return (await c.tools.health(name)).model_dump()
