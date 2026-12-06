"""The receipt / supporting-document window used by expenses and liquidations.

One window is shared by both screens: it lists the files already attached to a
record, validates and uploads new ones, saves a copy, opens a file with the
operating system's default application, and deletes a file after confirmation.
Every upload and delete writes an audit row.
"""

from datetime import datetime
from tkinter import filedialog
import io
import mimetypes
import os
import tkinter as tk

import customtkinter as ctk
from PIL import Image

from config.theme import BG, BORDER, BROWN, DANGER, FONT, MUTED, OUTLINE
from core import attachments
from database.connection import Error


class AttachmentsMixin:
    def _attachment_size(self, size):
        size = int(size or 0)

        if size >= 1024 * 1024:
            return f"{size / (1024 * 1024):.1f} MB"

        return f"{max(1, round(size / 1024))} KB"

    def _attachment_when(self, value):
        return (
            value.strftime("%b %d, %Y %I:%M %p")
            if isinstance(value, datetime)
            else str(value or "—")
        )

    def manage_attachments(
        self, kind, record_id, refresh=None, title="Receipts & Supporting Documents",
        allow_changes=True,
    ):
        """Open the attachment list for one expense, liquidation, or budget."""

        if kind not in ("expense", "liquidation", "budget"):
            return

        popup = ctk.CTkToplevel(self.root)
        popup.title(title)
        popup.geometry("900x620")
        popup.minsize(620, 420)
        popup.configure(fg_color=BG)
        popup.transient(self.root)
        popup.lift()
        popup.focus_set()

        card = self.make_card(popup)
        card.pack(fill="both", expand=True, padx=14, pady=14)

        ctk.CTkLabel(
            card, text=title, font=(FONT, 18, "bold"), text_color=BROWN
        ).pack(anchor="w", padx=20, pady=(16, 4))

        ctk.CTkLabel(
            card,
            text=f"Allowed: {attachments.ALLOWED_LABEL}  |  Maximum size: 5 MB per file  |  "
            "Stored privately; never shown in the Transparency View.",
            font=(FONT, 11), text_color=MUTED, wraplength=780, justify="left",
        ).pack(anchor="w", padx=20, pady=(0, 10))

        list_box = ctk.CTkFrame(
            card, fg_color=BG, corner_radius=10,
            border_width=1, border_color=BORDER,
        )
        list_box.pack(fill="both", expand=True, padx=20, pady=(0, 6))

        body = ctk.CTkScrollableFrame(list_box, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=6, pady=6)

        buttons = ctk.CTkFrame(card, fg_color="transparent")
        buttons.pack(fill="x", padx=16, pady=(0, 14))

        def redraw():
            for child in body.winfo_children():
                child.destroy()

            try:
                rows = attachments.listing(kind, record_id)
            except Exception as error:  # database and connection errors
                self.db_error(error)
                ctk.CTkLabel(
                    body,
                    text="Documents could not be loaded. Check the database connection and try again.",
                    font=(FONT, 13), text_color=DANGER, wraplength=700,
                    justify="left", height=60,
                ).pack(anchor="w", padx=10, pady=10)
                return

            if not rows:
                ctk.CTkLabel(
                    body, text="No documents attached yet.", font=(FONT, 13),
                    text_color=MUTED, height=36,
                ).pack(anchor="w", padx=10, pady=8)
                return

            # One card per stored attachment, laid out exactly like the
            # Budget Plan attachment cards: file details on the left,
            # Preview and Remove side by side on the right.
            for attachment_id, name, mime_type, size, uploaded_at, by in rows:
                extension = os.path.splitext(name or "")[1].lstrip(".").upper() or "FILE"
                doc_card = ctk.CTkFrame(
                    body, fg_color=BG, corner_radius=9,
                    border_width=1, border_color=BORDER,
                )
                doc_card.pack(fill="x", padx=2, pady=4)

                actions = ctk.CTkFrame(doc_card, fg_color="transparent")
                actions.pack(side="right", padx=8, pady=8)

                details = ctk.CTkFrame(doc_card, fg_color="transparent")
                details.pack(side="left", fill="x", expand=True, padx=12, pady=9)

                ctk.CTkLabel(
                    details, text=name, font=(FONT, 12, "bold"),
                    text_color=BROWN, anchor="w", justify="left",
                    wraplength=520,
                ).pack(fill="x", anchor="w")
                ctk.CTkLabel(
                    details,
                    text=(
                        f"{extension}  •  {self._attachment_size(size)}  •  "
                        f"Uploaded {self._attachment_when(uploaded_at)}  •  {by or '—'}"
                    ),
                    font=(FONT, 10), text_color=MUTED, anchor="w",
                    justify="left", wraplength=520,
                ).pack(anchor="w", pady=(2, 0))

                self.make_button(
                    actions, "Preview",
                    lambda aid=attachment_id: self._attachment_preview(aid),
                    OUTLINE, 76,
                ).pack(side="left", padx=3)

                if allow_changes:
                    self.make_button(
                        actions, "Remove",
                        lambda aid=attachment_id, filename=name: self._attachment_delete(
                            kind, record_id, aid, filename, redraw, refresh
                        ),
                        OUTLINE, 76,
                    ).pack(side="left", padx=3)

        def add():
            # askopenfilenames is intentional: askopenfilename silently limits
            # the user to one selected file per operation.
            paths = filedialog.askopenfilenames(
                parent=popup,
                title="Choose receipts or supporting documents",
                filetypes=[
                    ("Supported documents", "*.pdf *.jpg *.jpeg *.png *.webp *.doc *.docx"),
                    ("PDF", "*.pdf"),
                    ("Images", "*.jpg *.jpeg *.png *.webp"),
                    ("Word documents", "*.doc *.docx"),
                ],
            )
            if not paths:
                return

            uploaded = []
            failures = []
            table = {
                "expense": "Expenses", "liquidation": "Liquidations",
                "budget": "Budgets",
            }[kind]

            # Store each selected file as a separate attachments-table row.
            # Never replace a previous document or store only the last path.
            for path in paths:
                try:
                    name = attachments.store(kind, record_id, path, self.user_id)
                    uploaded.append(name)
                    self.audit(
                        "Uploaded", table, record_id, f"Attached {name}",
                        None, {"Document": name},
                    )
                except attachments.AttachmentProblem as error:
                    failures.append(f"{os.path.basename(path)}: {error}")
                except Exception as error:  # noqa: BLE001 - DB/storage failure
                    failures.append(f"{os.path.basename(path)}: {error}")

            redraw()
            if uploaded and refresh:
                refresh()

            if failures:
                message = "\n".join(failures)
                if uploaded:
                    message = (
                        f"Uploaded {len(uploaded)} document(s), but some files could not be added:\n"
                        + message
                    )
                self.show_info("Some documents could not be uploaded", message)
            elif uploaded:
                self.show_info(
                    "Documents uploaded",
                    f"Successfully added {len(uploaded)} document(s).",
                )

        if allow_changes:
            self.make_button(buttons, "＋  Add Document", add, OUTLINE, 145).pack(
                side="left", padx=6
            )
        self.make_button(buttons, "Close", popup.destroy, OUTLINE, 90).pack(
            side="right", padx=6
        )

        redraw()

    def _attachment_button(self, parent, text, command, color=OUTLINE, width=58):
        return ctk.CTkButton(
            parent,
            text=text,
            command=command,
            width=width,
            height=26,
            corner_radius=7,
            fg_color=color,
            hover_color=BORDER,
            text_color="#FFFFFF" if color == DANGER else BROWN,
            font=(FONT, 11, "bold"),
            cursor="hand2",
        )

    def _preview_local_attachment(self, path):
        """Preview a file selected in the New Budget Plan editor before saving."""
        try:
            from pathlib import Path
            source = Path(path)
            if not source.is_file():
                raise attachments.AttachmentProblem("The selected file could not be found.")
            self._preview_attachment_content(
                source.name,
                mimetypes.guess_type(source.name)[0] or "",
                source.read_bytes(),
            )
        except (OSError, attachments.AttachmentProblem) as error:
            self.show_info("Cannot preview the file", str(error))

    def _attachment_preview(self, attachment_id):
        """Show the real stored image/PDF in-app; use the OS for DOCX/fallback."""
        try:
            name, mime_type, content = attachments.read(attachment_id)
            self._preview_attachment_content(name, mime_type, content)
        except attachments.AttachmentProblem as error:
            self.show_info("Cannot preview the file", str(error))
        except Exception as error:  # noqa: BLE001
            self.db_error(error)

    def _write_preview_copy(self, name, content):
        """Write unique, real attachment bytes for an external document viewer."""
        import tempfile
        from pathlib import Path

        folder = Path(tempfile.gettempdir()) / "fundtrack_receipts"
        folder.mkdir(parents=True, exist_ok=True)
        suffix = Path(name).suffix or ".bin"
        fd, target = tempfile.mkstemp(
            prefix="fundtrack_preview_", suffix=suffix, dir=str(folder)
        )
        os.close(fd)
        Path(target).write_bytes(bytes(content))
        return target

    def _preview_attachment_content(self, name, mime_type, content):
        """Preview actual attachment bytes; DOCX also gets an in-app text view."""
        mime_type = (mime_type or mimetypes.guess_type(name)[0] or "").lower()
        extension = os.path.splitext(name)[1].lower()
        content = bytes(content or b"")
        if not content:
            self.show_info("Cannot preview the file", "The stored document is empty.")
            return

        # Prefer the filename extension when older rows contain a generic MIME
        # type. This does not change the stored metadata or file bytes.
        guessed_mime = mimetypes.guess_type(name)[0] or ""
        if mime_type in ("", "application/octet-stream") and guessed_mime:
            mime_type = guessed_mime

        # Open in front of whichever form launched the preview (a modal editor
        # holds the input grab, so a window parented to the main window would
        # appear behind it) and anchor it to the upper-left like the forms.
        try:
            owner = self.root.focus_get()
            owner = owner.winfo_toplevel() if owner is not None else self.root
        except (KeyError, tk.TclError):
            owner = self.root
        if owner is None or not owner.winfo_exists():
            owner = self.root

        preview = ctk.CTkToplevel(owner)
        preview.title(f"Preview - {name}")
        preview.minsize(420, 320)
        preview.configure(fg_color=BG)
        preview.transient(owner)

        try:
            self.root.update_idletasks()
            preview_x = max(0, self.root.winfo_rootx() + 24)
            preview_y = max(0, self.root.winfo_rooty() + 24)
        except tk.TclError:
            preview_x, preview_y = 24, 24
        preview.geometry(f"820x640+{preview_x}+{preview_y}")

        owner_had_grab = False
        try:
            owner_had_grab = owner.grab_current() is owner
        except tk.TclError:
            pass

        def bring_to_front():
            try:
                if preview.winfo_exists():
                    preview.lift()
                    preview.focus_force()
                    preview.grab_set()
            except tk.TclError:
                pass

        def restore_owner(event=None):
            if event is not None and event.widget is not preview:
                return
            try:
                if owner.winfo_exists():
                    owner.lift()
                    if owner_had_grab:
                        owner.grab_set()
            except tk.TclError:
                pass

        preview.bind("<Destroy>", restore_owner, add="+")
        preview.after(80, bring_to_front)
        preview.after(300, bring_to_front)

        header = ctk.CTkFrame(preview, fg_color="transparent")
        header.pack(fill="x", padx=14, pady=(12, 6))
        ctk.CTkLabel(
            header, text=name, font=(FONT, 13, "bold"), text_color=BROWN,
            anchor="w",
        ).pack(side="left", fill="x", expand=True)

        def open_original():
            try:
                path = self._write_preview_copy(name, content)
                attachments.open_externally(path)
            except Exception as error:  # noqa: BLE001
                self.show_info("Cannot open the original file", str(error))

        if extension in (".doc", ".docx") or "wordprocessingml" in mime_type:
            self.make_button(
                header, "Open Original", open_original, OUTLINE, 120
            ).pack(side="right", padx=(8, 0))

        self.make_button(
            header, "Close", preview.destroy, OUTLINE, 90
        ).pack(side="right", padx=(8, 0))

        image_type = mime_type.startswith("image/") or extension in (
            ".jpg", ".jpeg", ".png", ".webp"
        )
        if image_type:
            try:
                source = Image.open(io.BytesIO(content))
                source.load()
                source.thumbnail((1100, 850))
                if source.mode not in ("RGB", "RGBA"):
                    source = source.convert("RGBA")
                photo = ctk.CTkImage(
                    light_image=source, dark_image=source, size=source.size
                )
                canvas = ctk.CTkScrollableFrame(preview, fg_color="transparent")
                canvas.pack(fill="both", expand=True, padx=10, pady=8)
                image_label = ctk.CTkLabel(canvas, text="", image=photo)
                image_label.image = photo
                image_label.pack(expand=True, padx=8, pady=8)
                return
            except Exception as error:  # noqa: BLE001
                preview.destroy()
                self.show_info(
                    "Cannot preview image",
                    f"The stored image could not be decoded. {error}",
                )
                return

        if mime_type == "application/pdf" or extension == ".pdf":
            try:
                import fitz
                document = fitz.open(stream=content, filetype="pdf")
                if document.page_count < 1:
                    raise ValueError("This PDF has no pages.")
                pages = ctk.CTkScrollableFrame(preview, fg_color="transparent")
                pages.pack(fill="both", expand=True, padx=10, pady=8)
                for page_number, page in enumerate(document):
                    pixmap = page.get_pixmap(matrix=fitz.Matrix(1.25, 1.25), alpha=False)
                    page_image = Image.frombytes(
                        "RGB", [pixmap.width, pixmap.height], pixmap.samples
                    )
                    page_image.thumbnail((1050, 1350))
                    photo = ctk.CTkImage(
                        light_image=page_image, dark_image=page_image,
                        size=page_image.size,
                    )
                    page_label = ctk.CTkLabel(
                        pages, text=f"Page {page_number + 1}", image=photo,
                        compound="top", font=(FONT, 10), text_color=MUTED,
                    )
                    page_label.image = photo
                    page_label.pack(padx=8, pady=8)
                document.close()
                return
            except ImportError:
                preview.destroy()
                try:
                    attachments.open_externally(
                        self._write_preview_copy(name, content)
                    )
                except Exception as error:  # noqa: BLE001
                    self.show_info("Cannot open PDF", str(error))
                return
            except Exception as error:  # noqa: BLE001
                preview.destroy()
                self.show_info(
                    "Cannot preview PDF",
                    f"The stored PDF could not be rendered. {error}",
                )
                return

        if extension == ".doc" or mime_type == "application/msword":
            preview.destroy()
            try:
                attachments.open_externally(self._write_preview_copy(name, content))
            except Exception as error:  # noqa: BLE001
                self.show_info("Cannot open Word document", str(error))
            return

        if extension == ".docx" or "wordprocessingml" in mime_type:
            # DOCX is a ZIP package. Read the real document.xml content without
            # requiring Microsoft Word or adding a new package dependency.
            try:
                import zipfile
                import xml.etree.ElementTree as ET

                with zipfile.ZipFile(io.BytesIO(content)) as archive:
                    xml_bytes = archive.read("word/document.xml")
                root = ET.fromstring(xml_bytes)
                namespace = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
                paragraphs = []
                for paragraph in root.findall(".//w:p", namespace):
                    parts = []
                    for node in paragraph.iter():
                        if node.tag.endswith("}t") and node.text:
                            parts.append(node.text)
                        elif node.tag.endswith("}tab"):
                            parts.append("\t")
                        elif node.tag.endswith("}br"):
                            parts.append("\n")
                    text = "".join(parts).strip()
                    if text:
                        paragraphs.append(text)

                viewer = ctk.CTkTextbox(
                    preview, wrap="word", fg_color="#FFFFFF",
                    text_color=BROWN, border_width=1, border_color=BORDER,
                    corner_radius=8, font=(FONT, 12),
                )
                viewer.pack(fill="both", expand=True, padx=14, pady=(4, 14))
                viewer.insert(
                    "1.0",
                    "\n\n".join(paragraphs)
                    if paragraphs
                    else "This Word document contains no extractable text. "
                         "Use Open Original to view the complete document.",
                )
                viewer.configure(state="disabled")
                return
            except Exception as error:  # noqa: BLE001
                preview.destroy()
                self.show_info(
                    "Cannot preview Word document",
                    f"The DOCX file could not be read. You can try opening the original file. {error}",
                )
                return

        preview.destroy()
        try:
            attachments.open_externally(self._write_preview_copy(name, content))
        except Exception as error:  # noqa: BLE001
            self.show_info(
                "Cannot open document",
                f"This file type cannot be previewed and no external viewer could open it. {error}",
            )

    def _attachment_open(self, attachment_id):
        try:
            path = attachments.save_copy(attachment_id)
            attachments.open_externally(path)
        except attachments.AttachmentProblem as error:
            self.show_info("Cannot open the file", str(error))
        except Exception as error:  # noqa: BLE001
            self.db_error(error)

    def _attachment_save(self, attachment_id, name):
        target = filedialog.asksaveasfilename(
            parent=self.root, title="Save a copy", initialfile=name
        )

        if not target:
            return

        try:
            saved = attachments.save_copy(attachment_id, target)
        except attachments.AttachmentProblem as error:
            self.show_info("Cannot save the file", str(error))
            return

        self.show_info("Saved", f"A copy was saved to:\n{saved}")

    def _attachment_delete(self, kind, record_id, attachment_id, name, redraw, refresh):
        if not self.ask_confirm(
            "Delete Document",
            f"Delete '{name}'?\nThe file is removed from the record permanently.",
            yes_text="Delete",
            no_text="Cancel",
            danger=True,
        ):
            return

        try:
            attachments.remove(attachment_id)
        except Exception as error:  # noqa: BLE001
            self.db_error(error)
            return

        table = {"expense": "Expenses", "liquidation": "Liquidations", "budget": "Budgets"}[kind]
        self.audit(
            "Deleted",
            table,
            record_id,
            f"Removed attachment {name}",
            {"Document": name},
        )
        redraw()
        if refresh:
            refresh()
