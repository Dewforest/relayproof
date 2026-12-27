"""One durable local queue item per build. The first acknowledgement is lost."""

import json
from pathlib import Path
import subprocess
import time


class Queue:
    def __init__(self, root):
        self.directory = str(root / "pg")
        self.start()

    def start(self):
        self.worker = subprocess.Popen(
            ["node", str(Path(__file__).with_name("queue.mjs")), self.directory],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1,
        )
        ready = self.worker.stdout.readline()
        if not ready:
            status = self.worker.wait()
            self.worker.stdin.close()
            self.worker.stdout.close()
            raise RuntimeError(f"PostgreSQL startup failed with code {status}. Check npm ci and Node.")
        self.version = json.loads(ready)["version"]

    def send(self, **payload):
        self.worker.stdin.write(json.dumps(payload) + "\n")
        answer = self.worker.stdout.readline()
        if answer:
            result = json.loads(answer)
            if isinstance(result, dict) and result.get("conflict"):
                raise ValueError("Existing queue item has different evidence or action")
            return result
        code = self.worker.wait()
        self.worker.stdin.close()
        self.worker.stdout.close()
        if code == 75 and payload.get("interrupt"):
            return None
        raise RuntimeError(f"Queue worker exited {code}")

    def dispatch(self, intent, interrupt):
        start = time.monotonic_ns()
        result = self.send(intent=intent, interrupt=interrupt)
        return result, (time.monotonic_ns() - start) // 1_000_000

    def close(self):
        if self.worker.poll() is None:
            self.worker.stdin.close()
            self.worker.wait(timeout=20)
            self.worker.stdout.close()
