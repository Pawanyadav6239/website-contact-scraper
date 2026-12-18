import functools
import http.server
import os
import threading

import pytest

SITE = os.path.join(os.path.dirname(__file__), "site")


class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture(scope="session")
def site_url():
    """Serve tests/site on a random local port."""
    handler = functools.partial(Handler, directory=SITE)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.fixture(autouse=True)
def no_dns(monkeypatch):
    """Pretend every email domain has a mail server, except *.invalid."""
    from contact_scraper import verify
    monkeypatch.setattr(verify, "mx_hosts",
                        lambda d: [] if d.endswith(".invalid") else ["mx." + d])
