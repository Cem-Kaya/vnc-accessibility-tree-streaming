"""Publish a local desktop provider's JSON lines to websockify on demand."""
import asyncio
from contextlib import suppress
import json
import os
import sys
import time

MAX_FRAME = 8 * 1024 * 1024


def encode(frame):
    return (json.dumps(frame, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode()


class Hub:
    def __init__(self, command):
        self.command = command
        self.viewers = set()
        self.task = None
        self.rev = 0
        self.reset()

    def reset(self):
        self.tree = self.focus = None
        self.updated = 0
        for viewer in self.viewers:
            viewer.clear()

    def update(self, msg):
        kind = msg["type"]
        if kind == "ping":
            return  # A live connection doesn't prove the displayed text is current.
        if kind == "focus":
            self.focus = msg
            for viewer in self.viewers:
                viewer.put("focus", msg)
            return
        if kind != "tree":
            self.reset()
            return
        if len(msg["nodes"]) > 5000:
            raise ValueError("Oversize tree")
        previous = self.tree
        if previous:
            old = {n["id"]: n for n in previous["nodes"]}
            order = [n["id"] for n in msg["nodes"]]
            changes = [n for n in msg["nodes"] if old.get(n["id"]) != n]
            layout = list(old) != order
            if (not changes and not layout and time.monotonic()-self.updated < 1 and
                    all(msg.get(k) == previous.get(k) for k in ("width","height","windows","limited"))):
                return
        self.rev += 1
        self.updated = time.monotonic()
        msg["rev"] = self.rev
        self.tree = sent = msg
        if previous and len(changes)*2 < len(msg["nodes"]):
            sent = {k:v for k,v in msg.items() if k != "nodes"}
            sent.update(type="patch", base=previous["rev"], changes=changes)
            if layout:
                sent["order"] = order
        for viewer in self.viewers:
            viewer.put("tree", sent)

    async def collect(self):
        while self.viewers:
            child = await asyncio.create_subprocess_exec(*self.command, stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE, limit=MAX_FRAME)
            try:
                while line := await asyncio.wait_for(child.stdout.readline(), 10):
                    self.update(json.loads(line))
            except (ValueError, KeyError, TypeError, TimeoutError):
                pass  # Never log the contents of the user's desktop.
            finally:
                if child.returncode is None:
                    with suppress(ProcessLookupError):
                        child.terminate()
                try:
                    await asyncio.wait_for(child.wait(), 2)
                except TimeoutError:
                    with suppress(ProcessLookupError):
                        child.kill()
                    await child.wait()
            self.reset()
            await asyncio.sleep(1)

    async def connect(self, reader, writer):
        viewer = Viewer(self, writer)
        self.viewers.add(viewer)
        if self.task is None or self.task.done():
            self.task = asyncio.create_task(self.collect())
        if self.tree and time.monotonic()-self.updated < 2.5:
            viewer.put("tree", self.tree)
            if self.focus:
                viewer.put("focus", self.focus)
        sender = asyncio.create_task(viewer.send())
        closed = asyncio.create_task(reader.read(1))  # The channel is read-only.
        try:
            await asyncio.wait([closed, sender], return_when=asyncio.FIRST_COMPLETED)
        finally:
            self.viewers.discard(viewer)
            if not self.viewers:
                self.task.cancel()
                self.task = None
                self.reset()
            sender.cancel()
            closed.cancel()
            writer.close()
            await asyncio.gather(sender, closed, return_exceptions=True)


class Viewer:
    """One pending tree and focus per socket, even if one viewer falls behind."""
    def __init__(self, hub, writer):
        self.hub, self.writer = hub, writer
        self.synced = False
        self.pending = {}
        self.ready = asyncio.Event()

    def clear(self):
        self.synced = False
        self.pending.clear()
        self.put("clear", {"type":"clear"})

    def put(self, slot, frame):
        # A skipped patch invalidates its successors. Send a snapshot instead.
        if slot == "tree":
            if not self.synced or slot in self.pending:
                frame = self.hub.tree
            self.synced = True
        self.pending[slot] = frame
        self.ready.set()

    async def send(self):
        while True:
            await self.ready.wait()
            for slot in ("clear", "tree", "focus"):
                if slot in self.pending:
                    self.writer.write(encode(self.pending.pop(slot)))
                    await asyncio.wait_for(self.writer.drain(), 5)
            if not self.pending:
                self.ready.clear()


async def serve(path, command):
    os.umask(0o077)
    hub = Hub(command)
    async with await asyncio.start_unix_server(hub.connect, path) as server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(serve(sys.argv[1], sys.argv[2:]))
