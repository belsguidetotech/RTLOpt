from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import subprocess

class Relay(BaseHTTPRequestHandler):
    def forward(self):
        body = self.rfile.read(
            int(self.headers.get("Content-Length", 0))
        )
        cmd = [
            "srun", "--jobid=2360402",
            "--overlap", "--gres=none",
            "--ntasks=1", "--cpus-per-task=1",
            "--cpu-bind=none",
            "curl", "-sS", "--max-time", "900",
            "-w", "\n%{http_code}",
            "http://127.0.0.1:8001" + self.path,
        ]
        if self.command == "POST":
            cmd += [
                "-H", "Content-Type: application/json",
                "--data-binary", "@-"
            ]
        try:
            result = subprocess.run(
                cmd, input=body, capture_output=True,
                timeout=930, check=True
            )
            payload, status = result.stdout.rsplit(b"\n", 1)
            self.send_response(int(status))
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except Exception:
            self.send_error(502, "GLM relay failed")

    do_GET = forward
    do_POST = forward

ThreadingHTTPServer(("127.0.0.1", 18001), Relay).serve_forever()
