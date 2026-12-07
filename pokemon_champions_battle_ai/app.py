"""Pokémon Champions Battle Intelligence – Streamlit entry point.

    streamlit run app.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from pcbi.user_interface import main  # noqa: E402

main()
