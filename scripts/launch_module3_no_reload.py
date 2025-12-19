"""Launch Module 3 Flask app without debug reloader (for service mode)."""
import sys
from pathlib import Path

# Ensure module3_factor is importable
ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src' / 'module3_factor'
sys.path.insert(0, str(SRC))

import app as module3_app  # type: ignore

def main() -> None:
    # Initialize components once
    try:
        module3_app.initialize_components()
    except Exception as e:
        print(f"Initialization failed: {e}")
    # Run Flask without debug/reloader
    module3_app.app.run(host='127.0.0.1', port=8003, debug=False)


if __name__ == '__main__':
    main()


