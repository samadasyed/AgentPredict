from agentpredict.rawstore import RawStore


def test_put_get_roundtrip_and_dedup(tmp_path):
    store = RawStore(tmp_path)
    sha = store.put(b"<html>fight</html>")
    assert store.get(sha) == b"<html>fight</html>"
    assert store.put(b"<html>fight</html>") == sha
    assert len(list(tmp_path.rglob("*.gz"))) == 1


def test_has_and_no_leftover_temp_files(tmp_path):
    store = RawStore(tmp_path)
    assert not store.has("0" * 64)
    sha = store.put(b"x")
    assert store.has(sha)
    assert not list(tmp_path.rglob("*.tmp*"))
