"""Start the FundTrack desktop client connected to Supabase."""

from database.connection import Error, create_database

if __name__ == "__main__":
    try:
        create_database()
        import customtkinter as ctk

        from ui.app import FundTrack

        root = ctk.CTk()
        # Keep a reference: the widget tree only holds bound methods, so the
        # app object would otherwise be collected while the window is open.
        app = FundTrack(root)
        root.mainloop()
    except Exception as error:  # a startup failure must reach the user
        import sys
        import tkinter as tk
        from tkinter import messagebox

        print(
            f"[FundTrack] startup failed: {type(error).__name__}: {error}",
            file=sys.stderr,
        )
        title = (
            "Database Connection Error"
            if isinstance(error, Error)
            else "FundTrack Startup Error"
        )
        try:
            # An explicit root keeps the dialog independent of Tk's implicit one.
            fallback = tk.Tk()
            fallback.withdraw()
            messagebox.showerror(title, str(error), parent=fallback)
            fallback.destroy()
        except Exception:
            pass
