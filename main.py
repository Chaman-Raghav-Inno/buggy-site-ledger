"""Railway / Railpack start: serves the Ledger site in site/ (PORT from the platform; LAB_FLAGS / LAB_BUILD switch bugs)."""
import os
import runpy

os.environ.setdefault("LAB_SITE", os.path.join(os.path.dirname(os.path.abspath(__file__)), "site"))
runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "labserver.py"), run_name="__main__")
