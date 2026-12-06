"""
debug_studio/module/folder_picker.py
Native "browse for a folder" dialog, so loading a codebase doesn't require
typing/pasting an absolute path. This app's desktop shell (see desktop.py)
runs Flask in a background thread while pywebview owns the GUI thread on
main, so a pywebview window's create_file_dialog() can be called from here
(a request-handling thread) and pywebview marshals it to the GUI thread
correctly — that's the officially supported cross-thread usage. When there's
no active pywebview window (e.g. debug_studio's standalone app, or app.py
opened in a plain browser tab instead of via desktop.py), falls back to a
plain Tk folder dialog on the same machine.
"""


def browse_for_folder(start_dir: str | None) -> str | None:
    """Returns the chosen absolute path, or None if the user cancelled."""
    try:
        import webview
        if webview.windows:
            result = webview.windows[0].create_file_dialog(
                webview.FOLDER_DIALOG, directory=start_dir or ""
            )
            return result[0] if result else None
    except Exception:
        pass  # pywebview not active/importable here -> fall through

    import tkinter
    from tkinter import filedialog

    root = tkinter.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        path = filedialog.askdirectory(initialdir=start_dir or None)
    finally:
        root.destroy()
    return path or None
