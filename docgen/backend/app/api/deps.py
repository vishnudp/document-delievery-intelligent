from collections.abc import Iterator

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from app.container import Container
from app.tenancy import container_for_id


def get_container(request: Request) -> Container:
    """The services of the organisation this request is about, as found by app/auth.py."""
    root = request.app.state.container
    if tenant_id := getattr(request.state, "tenant_id", None):
        with root.session_factory() as db:
            return container_for_id(root, db, tenant_id)
    return root


def get_tenant_id(request: Request) -> str:
    return request.state.tenant_id


def organisation_admin(request: Request) -> str:
    """For endpoints that only an administrator of the organisation may use. Returns who it is."""
    if not request.state.tenant_admin:
        raise HTTPException(403, "Only an administrator of your organisation can do this.")
    return request.state.user


def platform_admin(request: Request) -> str:
    if not request.state.platform_admin:
        raise HTTPException(403, "Only an administrator of the platform can do this.")
    return request.state.user


def get_db(request: Request) -> Iterator[Session]:
    db = request.app.state.container.session_factory()
    try:
        yield db
    finally:
        db.close()


def get_actor(request: Request) -> str:
    """The person who asks, as found by app/auth.py."""
    return request.state.user
