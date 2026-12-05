"""Dedicated live entry. The existing simulation entry remains simulation-only."""
from voice_sim import main

if __name__ == '__main__':
    main(simulation=False)
