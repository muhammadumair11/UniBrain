"""Small in-memory implementation of the immutable binary-store port for contracts."""

import io
from contextlib import contextmanager

from brain.kernel.blocks.digest import sha256_bytes, sha256_stream
from brain.kernel.io.binary import reference


class MemoryBinaryStore:
    def __init__(self):
        self.objects = {}
        self.attachments = {}

    def stage(self, stream, limit=100 * 1024 * 1024):
        output = io.BytesIO()
        digest, size = sha256_stream(stream, output, limit=limit)
        self.objects.setdefault(digest, output.getvalue())
        self.verify(digest)
        return digest, size

    def verify(self, digest):
        reference(digest)
        data = self.objects[digest]
        if sha256_bytes(data) != digest:
            raise ValueError("Binary object failed its integrity check.")
        return len(data)

    @contextmanager
    def open(self, digest):
        self.verify(digest)
        with io.BytesIO(self.objects[digest]) as stream:
            yield stream

    def publish(self, digest, relative):
        if relative in self.attachments:
            raise FileExistsError(relative)
        self.verify(digest)
        self.attachments[relative] = self.objects[digest]
