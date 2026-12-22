import errno
import sys
from unittest.mock import MagicMock, Mock

import pytest

from crewtop.app import main
from crewtop.web import server


@pytest.mark.parametrize("busy", [False, True])
def test_demo_default_port_and_url(monkeypatch, capsys, busy):
    monkeypatch.setattr(sys, "argv", ["crewtop", "--web", "--demo"])
    monkeypatch.setattr(server, "running_panel", lambda: pytest.fail("checked live panel"))
    monkeypatch.setattr(server, "state_file", lambda: pytest.fail("accessed real panel state"))
    port = 49152 if busy else 8000
    sock = MagicMock()
    sock.__enter__.return_value = sock
    sock.getsockname.return_value = ("127.0.0.1", port)
    if busy:
        sock.bind.side_effect = [OSError(errno.EADDRINUSE, "busy"), None]
    monkeypatch.setattr(server, "socket", Mock(socket=Mock(return_value=sock)))
    make_app, run, opened = Mock(), Mock(), Mock()
    monkeypatch.setattr(server, "make_app", make_app)
    monkeypatch.setattr(server.web, "run_app", run)
    monkeypatch.setattr(server, "open_when_listening", opened)
    main()
    assert [c.args[0] for c in sock.bind.call_args_list] == [
        ("127.0.0.1", p) for p in ([8000, 0] if busy else [8000])]
    hub, token, guarded_port = make_app.call_args.args
    assert hub.demo and token and guarded_port == port
    url = f"http://127.0.0.1:{port}/?t={token}"
    assert url in capsys.readouterr().out
    opened.assert_called_once_with(port, url)
    run.assert_called_once_with(make_app.return_value, sock=sock, print=None)


def test_demo_explicit_default_port_does_not_fall_back(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["crewtop", "--web", "--demo", "--port", "8000", "--no-open"])
    monkeypatch.setattr(server, "running_panel", lambda: pytest.fail("checked live panel"))
    monkeypatch.setattr(server, "state_file", lambda: pytest.fail("accessed real panel state"))
    run = Mock(side_effect=OSError(errno.EADDRINUSE, "busy"))
    monkeypatch.setattr(server.web, "run_app", run)
    with pytest.raises(OSError, match="busy"):
        main()
    run.assert_called_once()
    assert run.call_args.kwargs["port"] == 8000
