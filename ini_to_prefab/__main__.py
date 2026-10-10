"""python -m ini_to_prefab opens the app; --ini PATH performs a one-click conversion."""
import sys

if len(sys.argv) == 1:
    from .gui import main
    main()
else:
    from .cli import main
    if sys.argv[1] == '--ini':
        sys.argv.insert(1, 'auto')
    raise SystemExit(main())
