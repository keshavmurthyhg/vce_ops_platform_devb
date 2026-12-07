from unittest.mock import Mock, patch

from flask import Flask

from release_manager import release_manager_routes as routes


flask_app = Flask(__name__)


@patch.object(routes, "is_admin", return_value=True)
@patch.object(routes.requests, "post")
def test_devb_restart_uses_admin_console_devb_route(post, _is_admin):
    post.return_value = Mock(ok=True, json=lambda: {"ok": True})

    with flask_app.test_request_context(json={"target": "DEVB"}):
        response = routes.api_restart_env()

    assert response.status_code == 200
    assert response.get_json() == {"success": True}
    post.assert_called_once_with(
        "http://127.0.0.1:8090/api/devb/restart", timeout=5
    )


@patch.object(routes, "is_admin", return_value=True)
@patch.object(routes.requests, "get")
def test_devb_restart_status_requires_launcher_port_6100(get, _is_admin):
    launcher_response = Mock()
    launcher_response.raise_for_status.return_value = None
    launcher_response.json.return_value = [
        {"key": "devb", "port": 6100, "running": True}
    ]
    get.return_value = launcher_response

    with flask_app.test_request_context(query_string={"target": "DEVB"}):
        response = routes.api_restart_status()

    assert response.status_code == 200
    assert response.get_json() == {
        "launcher_reachable": True,
        "port": 6100,
        "running": True,
    }
