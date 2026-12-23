"""Base for signing in with the account of the organisation (Keycloak, Microsoft Entra ID). NOT SWITCHED ON: no address of the API calls it yet.

What is here does not depend on the provider: which account of this app belongs to a person that a provider has vouched for. What is still
missing is the provider itself: sending the browser there, and checking the signed answer (docs/documentation-pipeline/enterprise-readiness.md).

Rules, so that a sign-in elsewhere can never take over an account here:
* A person is known by the provider and its permanent number for them (`sub`), never by e-mail address: an address can be given to somebody else.
* An account that exists already is only connected by an administrator (`connect`).
* A new person gets an account without any project and without administrator rights. Roles are given in the project, as for everybody.
* An account that is switched off here stays switched off, whatever the provider says.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import DEFAULT_TENANT, Account, AccountIdentity, TenantMember, utcnow
from app.pipeline import engine
from app.tenancy import room_for

NO_PASSWORD = "none"      # in Account.password_hash: no password opens this account (app/auth.py, password_ok)
NAME = re.compile(r"[a-z0-9._@-]{2,120}")


@dataclass(frozen=True)
class Person:
    """What a provider says about somebody, after its signature was checked."""
    provider: str           # a short name from the settings, such as "keycloak"
    subject: str            # `sub`
    name: str
    email: str = ""
    email_verified: bool = False


def connect(db: Session, user: str, person: Person, actor: str) -> None:
    """An administrator says that this person is the owner of an account that exists."""
    if db.get(Account, user) is None:
        raise HTTPException(404, "Account not found.")
    known = db.get(AccountIdentity, (person.provider, person.subject))
    if known and known.user != user:
        raise HTTPException(409, f"This person is connected to the account '{known.user}' already.")
    if known is None:
        db.add(AccountIdentity(provider=person.provider, subject=person.subject, user=user, email=person.email[:320]))
        engine.audit(db, "account.connected", actor=actor, user=user, provider=person.provider)
        db.flush()


def admit(db: Session, person: Person, new_people: bool, tenant_id: str = DEFAULT_TENANT) -> Account:
    """The account of this person, or 403. `new_people`: somebody unknown gets an account of their own,
    in the organisation `tenant_id`, whose sign-in service this is."""
    if not person.provider or not person.subject:
        raise HTTPException(403, "The sign-in service did not say who this is.")
    known = db.get(AccountIdentity, (person.provider, person.subject))
    if known:
        a = db.get(Account, known.user)
        if a is None or not a.active:
            raise HTTPException(403, "This account is switched off. Ask an administrator.")
        known.seen_at = utcnow()
        return a
    user = person.email.strip().lower()
    if not new_people:
        raise HTTPException(403, "You are signed in, but have no account in this app. Ask an administrator for one.")
    if not person.email_verified or not NAME.fullmatch(user):
        raise HTTPException(403, "The sign-in service gave no confirmed e-mail address, so no account can be made. Ask an administrator.")
    if db.get(Account, user):
        raise HTTPException(403, f"There is an account '{user}' already. An administrator has to connect it to your sign-in.")
    a = Account(user=user, display_name=(person.name.strip() or user)[:120], password_hash=NO_PASSWORD, is_platform_admin=False, active=True)
    if why := room_for(db, tenant_id, "people"):
        raise HTTPException(403, why)
    db.add(a)
    db.flush()
    db.add(TenantMember(tenant_id=tenant_id, user=user, is_admin=False))
    db.add(AccountIdentity(provider=person.provider, subject=person.subject, user=user, email=person.email[:320], seen_at=utcnow()))
    engine.audit(db, "account.created", tenant_id=tenant_id, actor=user, user=user, is_admin=False, provider=person.provider)
    db.flush()
    return a
