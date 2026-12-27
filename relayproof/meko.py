"""Meko local v1.20261215.0. Stateless MCP, one upload ticket, one native export."""

import base64
import hashlib
from http.client import HTTPConnection
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import time
from urllib.parse import urlsplit
import zipfile


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Meko:
    def __init__(self, binary, root):
        self.binary = Path(binary).resolve(strict=True)
        self.root = root
        data = root / "m"
        data.mkdir()
        (data / "config.toml").write_text(
            '[web]\nenabled = false\n[update]\nauto = false\n'
            '[call_home]\nenabled = false\n[secrets]\nstore = "file"\n'
        )
        with socket.socket() as reserved:
            reserved.bind(("127.0.0.1", 0))
            self.port = reserved.getsockname()[1]
        # This throwaway loopback instance holds public synthetic fixtures only.
        # Never read a user's Meko profile, browser session, keychain or token.
        self.env = dict(PATH=os.defpath, HOME=str(root), TMPDIR=str(root), MEKO_HOME=str(data),
                        MEKO_PORT=str(self.port), MEKO_AUTH="none", MEKO_CALL_HOME="false",
                        MEKO_UPDATE_AUTO="false", MEKO_SECRETS="file")

    def start(self):
        with (self.root / "daemon.log").open("ab") as log:
            self.server = subprocess.Popen(
                [self.binary, "serve"], env=self.env, cwd=self.root,
                stdout=subprocess.DEVNULL, stderr=log,
            )
        until = time.monotonic() + 70
        while time.monotonic() < until:
            if self.server.poll() is not None:
                raise RuntimeError(f"Meko serve exited {self.server.returncode}")
            try:
                state = json.loads(self.http("GET", "/api/v1/server"))["data"]
            except ConnectionRefusedError:
                time.sleep(0.15)
                continue
            if state["pid"] != self.server.pid or state["usage_stats"]["enabled"]:
                raise RuntimeError("Unexpected Meko process or active telemetry")
            if state["context_engine"]["state"] == "ready":
                self.version = state["version"]
                return
            time.sleep(0.15)
        raise TimeoutError("Meko's local context engine did not become ready")

    def stop(self):
        if self.server.poll() is None:
            self.server.terminate()
            self.server.wait(timeout=30)

    def http(self, method, path, body=b"", content_type="application/json"):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=25)
        try:
            conn.request(method, path, body, {
                "Content-Type": content_type, "Accept": "application/json, text/event-stream"
            })
            res = conn.getresponse()
            data = res.read()
            if res.status // 100 != 2:
                raise RuntimeError(f"Meko returned HTTP {res.status}")
            return data
        finally:
            conn.close()

    def call(self, tool, **kwargs):
        payload = dict(jsonrpc="2.0", id=1, method="tools/call",
                       params={"name": tool, "arguments": kwargs})
        reply = json.loads(self.http("POST", "/mcp", canonical(payload)))
        if "error" in reply or reply["result"].get("isError"):
            raise RuntimeError(f"Meko rejected {tool}")
        result = json.loads(reply["result"]["content"][0]["text"])
        if "error" in result:
            raise RuntimeError(f"{tool}: {result['error']} {result.get('detail')}")
        return result

    def provision(self):
        seed = self.call("conversation_create", agent_id="editor", title="Open the release lab")
        pack = self.call("datapack_create", name="RelayProof", conversation_id=seed["id"])
        self.pack = pack["datapack_id"]

    def export(self):
        data = self.http("GET", f"/api/v1/datapacks/{self.pack}/export")
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            def read(name):
                return [json.loads(line) for line in z.read(name + ".jsonl").splitlines()]
            artifacts = {}
            for item in read("artifacts"):
                payload = z.read(item["path"])
                if sha(payload) != item["sha256"]:
                    raise ValueError("Corrupt Meko artifact")
                artifacts[item["sha256"]] = json.loads(payload)
            return dict(conversations=read("conversations"), calls=read("call_log"),
                        artifacts=artifacts, counts=json.loads(z.read("datapack.json"))["counts"],
                        memories=read("memories"), knowledge=read("knowledge"))


class Session:
    def __init__(self, server, agent, name, **tags):
        self.server = server
        self.scope = dict(agent_id=agent, datapack_id=server.pack)
        # Meko assigns the same conversation on resuming this agent + session key.
        c = server.call("conversation_create", title=name, session_id=name, metadata=tags, **self.scope)
        self.scope["conversation_id"] = c["id"]

    def call(self, tool, **kwargs):
        return self.server.call(tool, **self.scope, **kwargs)

    def record(self, request, answer, reason, **facts):
        return self.call("conversation_add_message", input=request, output=answer,
                         reasoning=reason, metadata=facts)

    def save(self, filename, value):
        data = canonical(value)
        digest = self.call("artifact_put", filename=filename, content_type="application/json",
                           content_base64=base64.b64encode(data).decode())["content_hash"]
        if digest != sha(data):
            raise ValueError("Meko stored different artifact bytes")
        return digest

    def read(self, digest):
        reply = self.call("artifact_get", content_hash=digest)
        data = base64.b64decode(reply["content_base64"], validate=True)
        if sha(data) != digest:
            raise ValueError("Artifact digest mismatch")
        return json.loads(data)

    def teach(self, rule):
        data = rule.encode()
        item = self.call("knowledgebase_upload_document", filename="rule7.txt", size=len(data),
                         content_head_base64=base64.b64encode(data[:3072]).decode(), content_hash=sha(data))
        u = urlsplit(item["url"])
        if (u.scheme, u.hostname, u.port) != ("http", "127.0.0.1", self.server.port):
            raise ValueError("Upload must target the local test instance")
        body = b"".join(
            f'--relay\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
            for k, v in item["fields"].items()
        )
        body += (b'--relay\r\nContent-Disposition: form-data; name="file"; filename="rule7.txt"\r\n'
                 b'Content-Type: text/plain\r\n\r\n' + data + b'\r\n--relay--\r\n')
        self.server.http("POST", u.path, body, "multipart/form-data; boundary=relay")
        end = time.monotonic() + 25
        while time.monotonic() < end:
            status = self.call("knowledgebase_document_status", document_key=item["key"])
            if status["state"] == "completed":
                return
            if status["state"] == "failed":
                raise ValueError("Knowledge indexing failed")
            time.sleep(.1)
        raise TimeoutError("Knowledge indexing timed out")
