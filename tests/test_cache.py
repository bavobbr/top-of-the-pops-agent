"""Unit tests for services/cache.py."""

from services.cache import Cache


def test_remembers_values():
    cache = Cache(max_entries=2)
    cache.set('a', 1)

    assert cache.get('a') == 1
    assert cache.get('b') is None


def test_forgets_the_least_recently_used_entry_when_full():
    cache = Cache(max_entries=2)
    cache.set('a', 1)
    cache.set('b', 2)
    cache.get('a')
    cache.set('c', 3)

    assert cache.get('b') is None
    assert (cache.get('a'), cache.get('c')) == (1, 3)
