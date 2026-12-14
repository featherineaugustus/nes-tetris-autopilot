from autopilot.launcher import main


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        import sys

        print(f"NES Tetris Autopilot could not start: {error}", file=sys.stderr)
        input("Press Enter to close this window...")
        raise SystemExit(1)
