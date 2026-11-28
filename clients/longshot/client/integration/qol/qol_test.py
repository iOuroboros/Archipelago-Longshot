"""Start the optional QoL test overlay."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from access_test import main
if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('STOPPED: '+str(exc),file=sys.stderr)
        sys.exit(1)
