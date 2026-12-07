"""Subtask 31 (Issue #33): User shortcut preference persistence (REST & MCP) tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from crivo.api import create_app
from crivo.auth import AuthService
from crivo.config import CrivoSettings
from crivo.db import Database
from crivo.mcp_server import create_mcp_server
from crivo.models import UserRegisterRequest


@pytest.mark.asyncio
async def test_user_shortcut_preferences_rest_and_mcp_isolation(tmp_path: Path) -> None:
    settings = CrivoSettings(
        data_dir=tmp_path,
        db_path=tmp_path / "crivo.db",
        pdfs_dir=tmp_path / "pdfs",
        jwt_secret="test-secret-key-at-least-32-bytes!!",
    )
    db = Database(settings.db_path)
    db.init_schema()
    auth = AuthService(db, settings)
    owner, _ = auth.bootstrap_defaults()
    u2 = auth.register_user(
        UserRegisterRequest(
            username="prefuser",
            email="pref@example.com",
            password="StrongPassword123!",
            display_name="Pref User",
        )
    )

    client = TestClient(create_app(settings))
    login = client.post(
        "/api/auth/login",
        json={"identifier": "prefuser", "password": "StrongPassword123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    # Initially empty
    r_get = client.get("/api/auth/me/preferences", headers=headers)
    assert r_get.status_code == 200
    assert r_get.json() == {}

    # Update via REST
    payload = {
        "shortcuts": {
            "actions": {"include": "a", "exclude": "s"},
            "labelHotkeys": {"q": "RCT"},
            "reasonHotkeys": {"w": "Wrong population"},
        }
    }
    r_put = client.put("/api/auth/me/preferences", json=payload, headers=headers)
    assert r_put.status_code == 200
    assert r_put.json()["shortcuts"]["actions"]["include"] == "a"

    # Reload via REST
    r_get2 = client.get("/api/auth/me/preferences", headers=headers)
    assert r_get2.status_code == 200
    assert r_get2.json()["shortcuts"]["labelHotkeys"] == {"q": "RCT"}

    # Owner's preferences remain isolated in MCP
    mcp = create_mcp_server(settings)
    mcp_res = await mcp.call_tool("app_get_user_preferences", {})
    assert mcp_res is not None
    assert auth.get_user_preferences(owner.id) == {}
    await mcp.call_tool(
        "app_update_user_preferences",
        {"preferences": {"shortcuts": {"actions": {"include": "z"}}}},
    )
    assert auth.get_user_preferences(owner.id)["shortcuts"]["actions"]["include"] == "z"
    assert auth.get_user_preferences(u2.id)["shortcuts"]["actions"]["include"] == "a"
