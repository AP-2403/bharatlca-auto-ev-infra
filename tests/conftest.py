"""Shared test setup.

Every route needs a session and routes that write need an admin one (api/auth.py, A-AUTH-01, A-AUTH-07). Tests of
those routes are about what the route does, not about signing in, so they run as an admin; tests marked real_auth
(tests/test_auth.py, the no-session part of tests/test_showcase.py) switch this off to test the sign-in itself.
"""
import pytest

ADMIN = {"id": 0, "email": "tests@example.org", "name": "Tests", "role": "admin", "provider": "password", "can_write": True}


@pytest.fixture(autouse=True)
def _as_admin(request):
    if request.node.get_closest_marker("real_auth"):
        yield
        return
    try:
        from api import auth, main
    except ImportError:          # a test environment without the API's dependencies
        yield
        return
    main.app.dependency_overrides[auth.require_admin] = lambda: ADMIN
    main.app.dependency_overrides[auth.require_session] = lambda: ADMIN
    yield
    main.app.dependency_overrides.pop(auth.require_admin, None)
    main.app.dependency_overrides.pop(auth.require_session, None)


def pytest_configure(config):
    config.addinivalue_line("markers", "real_auth: do not sign the test in as an admin")
