"""Tests for health check and root endpoints."""

import pytest


@pytest.mark.asyncio
async def test_health_check(client):
    """GET /health should return status ok."""
    response = await client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "env" in data
    assert "bot_active" in data


@pytest.mark.asyncio
async def test_root(client):
    """GET / should return app info."""
    response = await client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "HL AI Trading Bot"
    assert "version" in data
