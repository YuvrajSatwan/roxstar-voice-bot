"""The admin read cache: fast repeat reads, never stale after a write, never served without the key."""
import json

from sts_lab.db import admin_api
from sts_lab.db.admin_api import handle_admin_request

KEY = "k" * 16


class StubRunner:
    def __init__(self):
        self.cache = {}
        self.calls = 0

    def run(self, fn, timeout=20.0):
        self.calls += 1
        return {"items": [], "total": self.calls, "page": 1, "page_size": 20, "breakdown": {}}


def _get(runner, path, key=KEY):
    return handle_admin_request("GET", path, None, key, runner, expected_key=KEY)


def test_repeat_read_is_served_from_cache():
    r = StubRunner()
    first = json.loads(_get(r, "/api/admin/users?page=1").body)
    second = json.loads(_get(r, "/api/admin/users?page=1").body)
    assert r.calls == 1 and first == second


def test_different_filters_are_cached_separately():
    r = StubRunner()
    _get(r, "/api/admin/users?page=1")
    _get(r, "/api/admin/users?page=2")
    assert r.calls == 2


def test_fresh_skips_the_cache_and_replaces_it():
    r = StubRunner()
    _get(r, "/api/admin/users?page=1")
    live = json.loads(_get(r, "/api/admin/users?page=1&fresh=1").body)
    again = json.loads(_get(r, "/api/admin/users?page=1").body)
    assert r.calls == 2 and live["total"] == 2 and again["total"] == 2


def test_a_write_clears_the_cache():
    r = StubRunner()
    _get(r, "/api/admin/users?page=1")
    handle_admin_request("POST", "/api/admin/export", {"format": "json"}, KEY, r, expected_key=KEY)
    _get(r, "/api/admin/users?page=1")
    assert r.cache and r.calls >= 2


def test_cached_answer_is_not_given_to_a_wrong_key():
    r = StubRunner()
    _get(r, "/api/admin/users?page=1")
    assert _get(r, "/api/admin/users?page=1", key="wrong").status == 401
    assert _get(r, "/api/admin/users?page=1", key=None).status == 401


def test_expired_entries_are_reloaded(monkeypatch):
    r = StubRunner()
    _get(r, "/api/admin/users?page=1")
    for k, (_, resp) in list(r.cache.items()):
        r.cache[k] = (0.0, resp)  # already expired
    _get(r, "/api/admin/users?page=1")
    assert r.calls == 2


def test_cache_can_be_turned_off(monkeypatch):
    monkeypatch.setattr(admin_api, "_CACHE_SECONDS", 0)
    r = StubRunner()
    _get(r, "/api/admin/users?page=1")
    _get(r, "/api/admin/users?page=1")
    assert r.calls == 2
