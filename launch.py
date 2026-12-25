"""Open a running copy or start the local service."""
import sys
import webbrowser
from urllib.error import URLError
from urllib.request import urlopen

try:
    from server import PORT, PUBLIC, serve
except ModuleNotFoundError as error:
    print(f"缺少依赖 {error.name}。请在项目目录运行 python -m pip install -r requirements.txt")
    sys.exit(1)

url = f"http://127.0.0.1:{PORT}/"
try:
    with urlopen(url + "logo.svg", timeout=2) as response:
        running = response.read(8192) == (PUBLIC / "logo.svg").read_bytes()
except (URLError, TimeoutError):
    running = False
if running:
    webbrowser.open(url)
else:
    serve(open_browser=True)
