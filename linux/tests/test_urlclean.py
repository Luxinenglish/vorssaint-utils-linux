# SPDX-License-Identifier: GPL-3.0-or-later
from traykit.core import urlclean as uc


def test_removes_utm_and_keeps_others():
    r = uc.clean("https://example.com/a?utm_source=x&id=3&fbclid=y#top")
    assert r.url == "https://example.com/a?id=3#top"
    assert r.removed == ["utm_source", "fbclid"]


def test_not_a_url():
    assert uc.clean("hello world") is None
    assert uc.clean("ftp://example.com/?utm_source=1") is None
    assert uc.clean("") is None


def test_unchanged():
    r = uc.clean("  https://example.com/?q=1 ")
    assert r.url == "https://example.com/?q=1" and r.removed == []


def test_host_specific_rules():
    yt = uc.clean("https://www.youtube.com/watch?v=abc&t=42&si=zzz")
    assert yt.url == "https://www.youtube.com/watch?v=abc&t=42"
    x = uc.clean("https://x.com/user/status/1?s=20&t=abc")
    assert x.url == "https://x.com/user/status/1"


def test_percent_encoded_name():
    r = uc.clean("https://www.reddit.com/r/a?%24deep_link=true&x=1")
    assert r.url == "https://www.reddit.com/r/a?x=1"
    assert r.removed == ["$deep_link"]


def test_all_removed_drops_question_mark():
    assert uc.clean("https://example.com/p?gclid=1").url == "https://example.com/p"


def test_user_rules():
    rules = uc.rules_from("ref", "example.com|tag", "|utm_*")
    r = uc.clean("https://shop.example.com/?ref=a&tag=b&utm_source=c", rules)
    assert r.url == "https://shop.example.com/?utm_source=c"
    assert r.removed == ["ref", "tag"]


def test_site_key():
    assert uc.site_key("https://www.Example.com:8080/path") == "example.com"
    assert uc.site_key("user@host.org") == "host.org"
    assert uc.site_key("localhost") is None
    assert uc.parameter_name(" Ref ") == "ref"
    assert uc.parameter_name("a=b") is None


def test_tokens_round_trip():
    m = {"youtube.com": {"si", "pp"}, "": {"ref"}}
    assert uc.tokens(uc.storage_value(m)) == m
