"""Shared test setup.

Routes that write need an admin session (api/auth.py, A-AUTH-01). Tests of those routes are about what the route
does, not about signing in, so they run as an admin; tests/test_auth.py switches this off to test the sign-in itself.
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
    yield
    main.app.dependency_overrides.pop(auth.require_admin, None)


def pytest_configure(config):
    config.addinivalue_line("markers", "real_auth: do not sign the test in as an admin")
