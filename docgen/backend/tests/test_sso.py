"""The base for signing in with the account of the organisation: who gets which account. The provider itself is not built yet."""
import pytest
from fastapi import HTTPException

from app import auth, sso
from app.api.auth import create
from app.models import Account
from app.roles import roles_of

MEERA = sso.Person("keycloak", "7f3a", "Meera", "Meera@example.org", True)


def refused(db, person, new_people=True) -> str:
    with pytest.raises(HTTPException) as e:
        sso.admit(db, person, new_people)
    assert e.value.status_code == 403
    db.rollback()
    return e.value.detail


def test_who_gets_which_account(make_container):
    c = make_container()
    with c.session_factory() as db:
        create(db, "root@example.org", "Root", "correct horse", True, "test", platform=True)
        # a new person: an account with nothing in it, which no password opens
        assert "have no account" in refused(db, MEERA, new_people=False)
        a = sso.admit(db, MEERA, True)
        db.commit()
        assert (a.user, a.is_platform_admin) == ("meera@example.org", False)
        for word in ("none", ""):
            with pytest.raises(HTTPException) as e:
                auth.sign_in(db, a.user, word, 1)
            assert e.value.status_code == 401
        assert auth.account_of(db, auth.open_session(db, a.user, 1)).user == a.user
        # the same person with another address stays the same; another person with her old address does not become her
        assert sso.admit(db, sso.Person("keycloak", "7f3a", "Meera K", "new@example.org", True), False).user == a.user
        assert "already" in refused(db, sso.Person("keycloak", "9999", "Somebody", "meera@example.org", True))
        assert "already" in refused(db, sso.Person("other", "7f3a", "Somebody", "meera@example.org", True))
        # nobody becomes the administrator by having the address, and an address that is not confirmed counts for nothing
        root = sso.Person("keycloak", "1", "Root", "root@example.org", True)
        assert "connect" in refused(db, root)
        assert "confirmed" in refused(db, sso.Person("keycloak", "2", "X", "x@example.org", False))
        assert "who this is" in refused(db, sso.Person("keycloak", "", "X", "x@example.org", True))
        sso.connect(db, "root@example.org", root, "root@example.org")
        assert sso.admit(db, root, False).is_platform_admin
        with pytest.raises(HTTPException) as e:
            sso.connect(db, a.user, root, "root@example.org")
        assert e.value.status_code == 409
        db.get(Account, a.user).active = False
        db.commit()
        assert "switched off" in refused(db, MEERA)
        assert roles_of(db, "nothing", a.user) == []
