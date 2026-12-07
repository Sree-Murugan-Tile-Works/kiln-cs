"""`python -m duct_studio` starts the server."""
from .server import create_app

if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5003, debug=False, threaded=True)
