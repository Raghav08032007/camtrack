"""Entry point of CamTrackSetup.exe: only the setup, so its window opens quickly. See win_setup.py."""

import sys

import win_setup

code = win_setup.main(sys.argv[1:])
sys.exit(2 if code is None else code)  # None: options for the agent itself, which is CamTrack.exe, not this file
