#!/usr/bin/env python3
"""Compare actual FastCGI JPEG output from the baseline and staged servers."""
import hashlib
import io
import os
import pathlib
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlencode
from PIL import Image

def resolutions(path):
    with Image.open(path) as image:
        w, h = image.size
    levels = [(w, h)]
    while w > 256 or h > 256:
        w //= 2
        h //= 2
        levels.append((w, h))
    return levels[::-1]

def request(sock, params, expected_size):
    env = dict(os.environ, REQUEST_METHOD="GET", SERVER_PROTOCOL="HTTP/1.1",
               HTTP_HOST="localhost", SCRIPT_NAME="/iipsrv.fcgi",
               CONTENT_LENGTH="0", QUERY_STRING=urlencode(params, safe="/,"))
    result = subprocess.run(["cgi-fcgi", "-bind", "-connect", str(sock)],
                            env=env, input=b"", capture_output=True, check=True, timeout=30)
    delim = b"\r\n\r\n" if b"\r\n\r\n" in result.stdout else b"\n\n"
    header, body = result.stdout.split(delim, 1)
    assert b"image/jpeg" in header.lower(), header
    with Image.open(io.BytesIO(body)) as img:
        assert img.format == "JPEG", img.format
        assert img.width > 0 and img.height > 0
        if expected_size is not None:
            assert img.size == expected_size, (params, img.size, expected_size)
        img.load()
        return img.size, img.mode, hashlib.sha256(img.tobytes()).hexdigest()

def suite(binary, root, images):
    sock = root / "server.sock"
    logfile = root / "server.log"
    env = dict(os.environ, LOGFILE=str(logfile), VERBOSITY="2")
    results = []
    with subprocess.Popen([str(binary), "--bind", str(sock)], env=env,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as p:
        try:
            for _ in range(100):
                if sock.exists(): break
                if p.poll() is not None: raise RuntimeError("FastCGI server exited")
                time.sleep(0.1)
            assert sock.exists(), "Socket did not start"
            for path in images:
                levels = resolutions(path)
                assert len(levels) >= 5, path
                # Low/native/full resolution, repeated manual level, first/last tile.
                for res in (0, 1, len(levels)-1, 0, 0):
                    w, h = levels[res]
                    nx, ny = (w+255)//256, (h+255)//256
                    for t in sorted({0, nx*ny-1}):
                        x, y = (t%nx)*256, (t//nx)*256
                        params = {"FIF":str(path), "JTL":f"{res},{t}"}
                        results.append(request(sock, params, (min(256,w-x),min(256,h-y))))
                # Interior and edge regions through the ordinary CVT interface.
                for region, width in (("0.13,0.11,0.51,0.52","96"),("0.5,0.5,0.5,0.5","128"),("0,0,1,1","192")):
                    params = {"FIF":str(path), "RGN":region, "WID":width, "CVT":"jpeg"}
                    results.append(request(sock, params, None))
            return results
        finally:
            if p.poll() is None:
                p.terminate()
                try: p.wait(timeout=5)
                except subprocess.TimeoutExpired: p.kill()
            if logfile.exists(): print(logfile.read_text(errors="replace")[-2500:])

def main():
    baseline, stage, image_dir = map(lambda s:pathlib.Path(s).resolve(),sys.argv[1:4])
    paths = [image_dir / f"{i}.jpg" for i in (0,2)]
    assert all(p.is_file() for p in paths)
    with tempfile.TemporaryDirectory(prefix="jpeg-fcgi-") as d:
        root = pathlib.Path(d)
        a, b = root/"baseline", root/"stage"
        a.mkdir(); b.mkdir()
        expected = suite(baseline,a,paths)
        actual = suite(stage,b,paths)
        assert len(expected) == len(actual) and len(expected)>0
        for i,(old,new) in enumerate(zip(expected,actual)):
            assert old==new, ("FastCGI JPEG output mismatch",i,old,new)
        print(f"FastCGI JPEG tile/region checks={len(actual)} errors=0")

if __name__ == "__main__":
    main()
