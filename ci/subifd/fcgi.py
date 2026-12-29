#!/usr/bin/env python3
"""Exercise valid TIFF pyramids through the actual local FastCGI process."""
import io
import os
import pathlib
import subprocess
import tempfile
import time

import numpy as np
import tifffile
from PIL import Image

def write_pyramid(path, subifd):
    with tifffile.TiffWriter(path) as tiff:
        for level, (dim, value) in enumerate(((256, 41), (128, 173))):
            kwargs = {"subifds": 1} if subifd and level == 0 else {}
            tiff.write(np.full((dim, dim, 3), value, np.uint8),
                       photometric="rgb", tile=(64, 64), metadata=None,
                       subfiletype=1 if level else 0, **kwargs)

def request(sock, path, resolution):
    env = dict(os.environ, REQUEST_METHOD="GET", SERVER_PROTOCOL="HTTP/1.1",
               HTTP_HOST="localhost", SCRIPT_NAME="/iipsrv.fcgi", CONTENT_LENGTH="0",
               QUERY_STRING=f"FIF={path}&JTL={resolution},0")
    p = subprocess.run(["cgi-fcgi", "-bind", "-connect", str(sock)],
                       env=env, input=b"", capture_output=True, timeout=15, check=True)
    sep = b"\r\n\r\n" if b"\r\n\r\n" in p.stdout else b"\n\n"
    header, body = p.stdout.split(sep, 1)
    assert b"image/jpeg" in header.lower(), header
    im = Image.open(io.BytesIO(body)).convert("RGB")
    assert im.size == (64, 64), im.size
    expected = 41 if resolution else 173
    assert np.max(np.abs(np.asarray(im, dtype=np.int16) - expected)) <= 4, (path, resolution)
    return 1

def main():
    import sys
    server = pathlib.Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory(prefix="iipsrv-t3-") as temp:
        root = pathlib.Path(temp)
        sock = root / "server.sock"
        control, subifd = root / "normal.tif", root / "subifd.tif"
        write_pyramid(control, False)
        write_pyramid(subifd, True)
        env = dict(os.environ, LOGFILE=str(root / "server.log"), VERBOSITY="2")
        with subprocess.Popen([str(server), "--bind", str(sock)], env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as process:
            try:
                for _ in range(100):
                    if sock.exists(): break
                    if process.poll() is not None: raise RuntimeError("Server exited")
                    time.sleep(0.1)
                assert sock.exists(), "Socket did not start"
                checks = sum(request(sock, path, res)
                             for path in (control, subifd)
                             for res in (0, 1, 0, 0, 1, 1))
                print(f"FastCGI JPEG tile checks={checks} errors=0")
            finally:
                if process.poll() is None:
                    process.terminate()
                    try: process.wait(timeout=5)
                    except subprocess.TimeoutExpired: process.kill()
                logfile = root / "server.log"
                if logfile.exists():
                    print(logfile.read_text(errors="replace")[-6000:])

if __name__ == "__main__":
    main()
