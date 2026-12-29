import os
import sys

# Ensure backend root and local .venv/Lib/site-packages are always in sys.path
backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
venv_site = os.path.join(backend_dir, ".venv", "Lib", "site-packages")

if venv_site not in sys.path and os.path.isdir(venv_site):
    sys.path.insert(0, venv_site)

if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)
