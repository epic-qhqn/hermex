"""Diem khoi chay goc cho HERMEX Studio v7 (cau truc src-layout chuan cong nghiep).

Chay:
    py -3.14 main.py [--role alice|bob] [--mode learn|lab] [--settings path.json]
"""
import os
import sys

_ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
_SRC_DIR = os.path.join(_ROOT_DIR, "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from hermex.app import main  # noqa: E402

if __name__ == "__main__":
    main()
