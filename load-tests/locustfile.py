"""Locust load-test suite for TechInfoSpace (reads, updates, hybrid search, and Rovo AI)."""

import os
from uuid import uuid4

from locust import HttpUser, between, task


class TechInfoSpaceUser(HttpUser):
    """Simulates authenticated Confluence + Rovo workloads against /api/v1."""

    wait_time = between(0.2, 1.0)

    def on_start(self) -> None:
        email = os.getenv("LOADTEST_EMAIL", f"lt_{uuid4().hex[:8]}@example.com")
        password = os.getenv("LOADTEST_PASSWORD", "LoadTestPass123!")
        username = f"lt_{uuid4().hex[:8]}"

        reg = self.client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "username": username,
                "full_name": "Load Test User",
                "password": password,
            },
            name="/api/v1/auth/register",
        )
        if reg.status_code in (200, 201):
            data = reg.json()
        else:
            login = self.client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": password},
                name="/api/v1/auth/login",
            )
            data = login.json()

        token = data["tokens"]["access_token"]
        self.headers = {"Authorization": f"Bearer {token}"}

        ws = self.client.post(
            "/api/v1/workspaces",
            json={"name": f"LT Workspace {uuid4().hex[:6]}"},
            headers=self.headers,
            name="/api/v1/workspaces [create]",
        )
        self.workspace_id = ws.json()["id"]
        sp = self.client.post(
            "/api/v1/spaces",
            json={
                "workspace_id": self.workspace_id,
                "key": f"LT{uuid4().hex[:4].upper()}",
                "name": "Load Test Space",
            },
            headers=self.headers,
            name="/api/v1/spaces [create]",
        )
        self.space_id = sp.json()["id"]
        pg = self.client.post(
            "/api/v1/pages",
            json={
                "space_id": self.space_id,
                "title": "Benchmark Seed Page",
                "content_md": "# Benchmark\n\nPostgreSQL outbox and ChromaDB hybrid search.",
                "status": "published",
            },
            headers=self.headers,
            name="/api/v1/pages [seed]",
        )
        self.page_id = pg.json()["id"]
        self.page_version = pg.json()["version"]

    @task(5)
    def read_page(self) -> None:
        self.client.get(
            f"/api/v1/pages/{self.page_id}",
            headers=self.headers,
            name="/api/v1/pages/{id} [read]",
        )

    @task(3)
    def hybrid_search(self) -> None:
        self.client.get(
            "/api/v1/search",
            params={
                "q": "PostgreSQL outbox hybrid search",
                "workspace_id": self.workspace_id,
                "mode": "hybrid",
            },
            headers=self.headers,
            name="/api/v1/search [hybrid]",
        )

    @task(1)
    def update_page(self) -> None:
        resp = self.client.put(
            f"/api/v1/pages/{self.page_id}",
            json={
                "expected_version": self.page_version,
                "content_md": f"# Benchmark\n\nUpdated event {uuid4().hex[:8]}",
            },
            headers=self.headers,
            name="/api/v1/pages/{id} [update]",
        )
        if resp.status_code == 200:
            self.page_version = resp.json()["version"]
        elif resp.status_code == 409:
            latest = self.client.get(
                f"/api/v1/pages/{self.page_id}",
                headers=self.headers,
                name="/api/v1/pages/{id} [refresh_occ]",
            )
            if latest.status_code == 200:
                self.page_version = latest.json()["version"]

    @task(1)
    def rovo_chat(self) -> None:
        if os.getenv("LOADTEST_INCLUDE_ROVO", "false").lower() != "true":
            return
        self.client.post(
            "/api/v1/rovo/chat",
            json={
                "workspace_id": self.workspace_id,
                "message": "Summarize Benchmark Seed Page",
            },
            headers=self.headers,
            name="/api/v1/rovo/chat [sse]",
        )
