"""支持 python -m eprj3_doctor 方式运行。"""
from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
