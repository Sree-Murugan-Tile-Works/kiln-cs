"""`python -m scan_studio` starts the server (http://127.0.0.1:5004)."""
from .server import create_app

if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5004, debug=False, threaded=True)
