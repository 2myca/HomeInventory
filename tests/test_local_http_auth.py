"""No network login on implicit mode or ambiguous origin."""
import unittest
from unittest.mock import Mock, patch
from sqlalchemy.engine import make_url

from services.boxtrack_local_auth.http import create_local_auth_app
from services.boxtrack_local_auth.throttle import LoginThrottle

MODE = {"BOXTRACK_DEPLOYMENT": "home-assistant",
        "BOXTRACK_GROUNDCORE_AUTHENTICATION_DISABLED": "true",
        "BOXTRACK_LOCAL_AUTH_ENABLED": "true"}


class LocalHttpBoundaryTests(unittest.TestCase):
    def test_explicit_mode_and_origin_required(self):
        engine = Mock(url=make_url("mariadb+pymysql://local:fixture@localhost/boxtrack_local_auth"))
        with patch("services.boxtrack_local_auth.http.LocalSessionStore") as store:
            with self.assertRaises(RuntimeError):
                create_local_auth_app(engine, origin="https://boxtrack.example.test", environ={})
            for origin in ("http://boxtrack.example.test", "https://boxtrack.example.test/",
                           "https://boxtrack.example.test/ingress", "https://a@boxtrack.example.test",
                           "https://boxtrack.example.test?x=1", "https://boxtrack.example.test:443",
                           "https://boxtrack.example.test:wrong", "https://boxtrack.example.test#x"):
                with self.assertRaises(ValueError):
                    create_local_auth_app(engine, origin=origin, environ=MODE)
            store.assert_not_called()
        with self.assertRaises(RuntimeError):
            LoginThrottle(engine, environ={})
