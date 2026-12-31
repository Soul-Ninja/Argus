"""GitHub's side of the connection. It checks what Argus sends, and no request leaves this computer."""

import base64
import hashlib
import json
from urllib.parse import parse_qs, urlsplit

import httpx2
import jwt
from argus_api import github
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

SHA = "a" * 40
FILES = ["next.config.ts", "app/page.tsx", "app/about/page.tsx", "app/old/page.tsx", "app/blog/[slug]/page.tsx",
         "app/shop/[id]/page.tsx", "app/api/x/route.ts", "README.md"]


class FakeGitHub:
    def __init__(self, monkeypatch, tmp_path):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.public, self.files, self.calls = key.public_key(), FILES, []
        self.readable, self.broken, self.truncated, self.challenge = True, False, False, None
        path = tmp_path / "app.pem"
        path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
        for name, value in (("CLIENT_ID", "client"), ("CLIENT_SECRET", "hidden"), ("SLUG", "argus-qa"),
                            ("PRIVATE_KEY_FILE", str(path))):
            monkeypatch.setenv(f"GITHUB_APP_{name}", f" {value} ")  # As if pasted carelessly
        monkeypatch.setattr(github, "transport", httpx2.MockTransport(self.answer))

    def answer(self, request: httpx2.Request) -> httpx2.Response:
        path, token = request.url.path, request.headers.get("Authorization", "").removeprefix("Bearer ")
        self.calls.append((request.method, path))
        if self.broken:
            return httpx2.Response(503)
        if path == "/login/oauth/access_token":
            sent = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            proof = base64.urlsafe_b64encode(hashlib.sha256(sent["code_verifier"].encode()).digest()).decode().rstrip("=")
            good = (sent["code"], sent["client_secret"], proof) == ("good", "hidden", self.challenge)
            return httpx2.Response(200, json={"access_token": "user"} if good else {"error": "bad_verification_code"})
        if path == "/user/installations" and token == "user":
            return httpx2.Response(200, json={"installations": [{"id": 7}]})
        if path == "/user/installations/7/repositories" and token == "user":
            page = int(request.url.params["page"])
            names = [f"me/r{n}" for n in range(100)] if page == 1 else ["me/shop"]
            return httpx2.Response(200, json={"repositories": [{"full_name": n} for n in names]})
        if path == "/app/installations/7/access_tokens":
            claims = jwt.decode(token, self.public, ["RS256"], options={"require": ["iat", "exp", "iss"]})
            assert claims["iss"] == "client" and claims["exp"] - claims["iat"] <= 600
            assert json.loads(request.content) == {
                "repositories": ["shop"], "permissions": {"contents": "read", "metadata": "read"}}
            return httpx2.Response(201, json={"token": "repo"}) if self.readable else httpx2.Response(422, json={})
        if token == "repo" and request.method == "GET":
            if path in ("/repos/me/shop/commits/HEAD", "/repos/me/shop/commits/feature/x"):
                return httpx2.Response(200, json={"sha": SHA, "commit": {"tree": {"sha": "tree"}}})
            if path == "/repos/me/shop/git/trees/tree":
                tree = [{"path": f, "type": "blob"} for f in self.files]
                return httpx2.Response(200, json={"tree": tree, "truncated": self.truncated})
        return httpx2.Response(404, json={})

    def sign_in(self, url: str) -> str:
        """What GitHub learns when the visitor arrives. Returns the state it must send back."""
        query = parse_qs(urlsplit(url).query)
        assert query["client_id"] == ["client"] and query["code_challenge_method"] == ["S256"]
        [self.challenge] = query["code_challenge"]
        return query["state"][0]
