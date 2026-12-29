"""External Tk text target for the injector spike; not part of the application."""

import ctypes
import json
import os
import sys
import tkinter as tk
from pathlib import Path


def main() -> int:
    request_path = Path(sys.argv[1])
    response_path = Path(sys.argv[2])
    root = tk.Tk()
    root.title("Shiyan External Input Test")
    root.geometry("600x300")
    text = tk.Text(root)
    text.pack(fill="both", expand=True)
    text.focus_set()
    root.wm_attributes("-topmost", True)
    root.lift()
    root.focus_force()
    root.update()
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    user32.GetAncestor.restype = ctypes.c_void_p
    hwnd = int(user32.GetAncestor(root.winfo_id(), 2))
    user32.SetForegroundWindow(ctypes.c_void_p(hwnd))
    root.after(200, lambda: root.wm_attributes("-topmost", False))
    print(f"READY {root.winfo_id()} {os.getpid()}", flush=True)

    def poll_request() -> None:
        if request_path.exists():
            value = text.get("1.0", "end-1c")
            response_path.write_text(json.dumps({"text": value}), encoding="utf-8")
            root.destroy()
            return
        root.after(25, poll_request)

    root.after(25, poll_request)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
