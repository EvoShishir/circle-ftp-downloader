import json
import os
import queue
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from urllib.parse import unquote, urlparse
from tkinter import (
    BooleanVar,
    Button,
    Canvas,
    Entry,
    Frame,
    Label,
    LabelFrame,
    StringVar,
    Tk,
    filedialog,
    messagebox,
)
from tkinter import ttk


API_BASE_URL = "http://new.circleftp.net:5000/api/posts/"
CHUNK_SIZE = 1024 * 64


def safe_path_name(value):
    value = value.strip().replace(" ", "_")
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value)
    value = re.sub(r"_+", "_", value)
    return value.strip("._") or "untitled"


def format_bytes(size):
    if size is None:
        return "unknown"

    units = ("B", "KB", "MB", "GB", "TB")
    value = float(size)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{value:.1f} {unit}"
        value /= 1024

    return f"{size} B"


def format_speed(bytes_per_second):
    if bytes_per_second is None:
        return "-"
    return f"{format_bytes(bytes_per_second)}/s"


def filename_from_url(url):
    parsed = urlparse(url)
    name = Path(unquote(parsed.path)).name
    return safe_path_name(name or "download.bin")


def fetch_series(series_id):
    url = f"{API_BASE_URL}{series_id}"
    request = Request(url, headers={"User-Agent": "SeriesDownloader/1.0"})

    try:
        with urlopen(request, timeout=30) as response:
            if response.status != 200:
                raise RuntimeError(f"API request failed with HTTP {response.status}")
            data = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        raise RuntimeError(f"API request failed with HTTP {exc.code}") from exc
    except URLError as exc:
        raise RuntimeError(f"API request failed: {exc.reason}") from exc

    if "title" not in data or "content" not in data:
        raise RuntimeError("API response does not contain the expected series fields")

    return data


def get_remote_size(url):
    try:
        request = Request(
            url,
            method="HEAD",
            headers={"User-Agent": "SeriesDownloader/1.0"},
        )
        with urlopen(request, timeout=30) as response:
            if response.status >= 400:
                return None

            content_length = response.headers.get("Content-Length")
            if content_length and content_length.isdigit():
                return int(content_length)
    except HTTPError:
        return None
    except URLError:
        return None
    except TimeoutError:
        return None

    return None


def download_file(job, event_queue, cancel_event):
    url, dest_path, display_name = job

    if cancel_event.is_set():
        event_queue.put(("file_status", display_name, "Cancelled", None, None, None))
        return

    try:
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        existing_size = dest_path.stat().st_size if dest_path.exists() else 0
        remote_size = get_remote_size(url)

        if remote_size is not None:
            if existing_size == remote_size:
                event_queue.put(
                    (
                        "file_status",
                        display_name,
                        "Already exists",
                        existing_size,
                        remote_size,
                        None,
                    )
                )
                return

            if existing_size > remote_size:
                event_queue.put(
                    (
                        "log",
                        f"Local file is larger than remote; restarting: {display_name}",
                    )
                )
                existing_size = 0

        headers = {"User-Agent": "SeriesDownloader/1.0"}
        if existing_size > 0:
            headers["Range"] = f"bytes={existing_size}-"

        request = Request(url, headers=headers)
        response = None

        try:
            response = urlopen(request, timeout=60)
        except HTTPError as exc:
            if exc.code == 416 and remote_size is not None and existing_size == remote_size:
                event_queue.put(
                    (
                        "file_status",
                        display_name,
                        "Already exists",
                        existing_size,
                        remote_size,
                        None,
                    )
                )
                return
            raise RuntimeError(f"HTTP {exc.code}") from exc

        with response:
            if response.status == 200 and existing_size > 0:
                event_queue.put(
                    (
                        "log",
                        f"Server does not support resume; restarting: {display_name}",
                    )
                )
                existing_size = 0

            if response.status not in (200, 206):
                raise RuntimeError(f"HTTP {response.status}")

            content_length = response.headers.get("Content-Length")
            response_size = int(content_length) if content_length and content_length.isdigit() else 0
            total_size = remote_size or response_size + existing_size or None
            downloaded = existing_size
            started_at = time.monotonic()
            started_from = existing_size
            mode = "ab" if existing_size > 0 else "wb"

            event_queue.put(
                ("file_status", display_name, "Downloading", downloaded, total_size, 0)
            )

            with dest_path.open(mode) as file:
                while True:
                    if cancel_event.is_set():
                        event_queue.put(
                            ("file_status", display_name, "Cancelled", downloaded, total_size, None)
                        )
                        return

                    chunk = response.read(CHUNK_SIZE)
                    if not chunk:
                        break

                    file.write(chunk)
                    downloaded += len(chunk)
                    elapsed = max(time.monotonic() - started_at, 0.001)
                    speed = (downloaded - started_from) / elapsed
                    event_queue.put(
                        ("file_progress", display_name, downloaded, total_size, speed)
                    )

        event_queue.put(("file_status", display_name, "Completed", downloaded, total_size, None))

    except Exception as exc:
        event_queue.put(("file_status", display_name, f"Failed: {exc}", None, None, None))


def run_downloads(download_jobs, concurrency, event_queue, cancel_event):
    with ThreadPoolExecutor(max_workers=concurrency) as executor:
        futures = [
            executor.submit(download_file, job, event_queue, cancel_event)
            for job in download_jobs
        ]

        for future in as_completed(futures):
            future.result()


class DownloaderApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Series Downloader")
        self.root.geometry("920x640")
        self.root.minsize(1280, 720)

        self.event_queue = queue.Queue()
        self.cancel_event = threading.Event()
        self.worker_thread = None
        self.series_data = None
        self.season_vars = []
        self.tree_items = {}

        self.series_id_var = StringVar()
        self.download_dir_var = StringVar(value=str(Path.cwd()))
        self.concurrency_var = StringVar(value="3")
        self.status_var = StringVar(value="Enter a series ID, choose a folder, then fetch seasons.")

        self.build_ui()
        self.root.after(100, self.process_events)

    def build_ui(self):
        container = ttk.Frame(self.root, padding=12)
        container.pack(fill="both", expand=True)

        controls = LabelFrame(container, text="Download Settings", padx=10, pady=10)
        controls.pack(fill="x")
        controls.columnconfigure(1, weight=1)

        Label(controls, text="Series ID").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=4)
        Entry(controls, textvariable=self.series_id_var).grid(
            row=0, column=1, sticky="ew", pady=4
        )

        Label(controls, text="Concurrent downloads").grid(
            row=0, column=2, sticky="w", padx=(16, 8), pady=4
        )
        ttk.Spinbox(
            controls,
            from_=1,
            to=16,
            textvariable=self.concurrency_var,
            width=6,
        ).grid(row=0, column=3, sticky="w", pady=4)

        Label(controls, text="Download location").grid(
            row=1, column=0, sticky="w", padx=(0, 8), pady=4
        )
        Entry(controls, textvariable=self.download_dir_var).grid(
            row=1, column=1, columnspan=2, sticky="ew", pady=4
        )
        Button(controls, text="Browse", command=self.choose_download_dir).grid(
            row=1, column=3, sticky="ew", pady=4
        )

        action_bar = Frame(container)
        action_bar.pack(fill="x", pady=(10, 8))

        self.fetch_button = Button(action_bar, text="Fetch Seasons", command=self.fetch_clicked)
        self.fetch_button.pack(side="left")

        self.download_button = Button(
            action_bar,
            text="Start Download",
            command=self.download_clicked,
            state="disabled",
        )
        self.download_button.pack(side="left", padx=(8, 0))

        self.cancel_button = Button(
            action_bar,
            text="Cancel",
            command=self.cancel_clicked,
            state="disabled",
        )
        self.cancel_button.pack(side="left", padx=(8, 0))

        Label(action_bar, textvariable=self.status_var, anchor="w").pack(
            side="left", fill="x", expand=True, padx=(16, 0)
        )

        main_pane = ttk.PanedWindow(container, orient="horizontal")
        main_pane.pack(fill="both", expand=True)

        seasons_frame = LabelFrame(main_pane, text="Seasons", padx=8, pady=8)
        main_pane.add(seasons_frame, weight=1)

        season_actions = Frame(seasons_frame)
        season_actions.pack(fill="x", pady=(0, 6))
        Button(season_actions, text="Select All", command=self.select_all_seasons).pack(
            side="left"
        )
        Button(season_actions, text="Clear", command=self.clear_selected_seasons).pack(
            side="left", padx=(6, 0)
        )

        self.seasons_canvas = Canvas(seasons_frame, highlightthickness=0)
        seasons_scrollbar = ttk.Scrollbar(
            seasons_frame, orient="vertical", command=self.seasons_canvas.yview
        )
        self.seasons_check_frame = ttk.Frame(self.seasons_canvas)
        self.seasons_check_frame.bind(
            "<Configure>",
            lambda _event: self.seasons_canvas.configure(
                scrollregion=self.seasons_canvas.bbox("all")
            ),
        )
        self.seasons_canvas_window = self.seasons_canvas.create_window(
            (0, 0), window=self.seasons_check_frame, anchor="nw"
        )
        self.seasons_canvas.configure(yscrollcommand=seasons_scrollbar.set)
        self.seasons_canvas.bind(
            "<Configure>",
            lambda event: self.seasons_canvas.itemconfigure(
                self.seasons_canvas_window, width=event.width
            ),
        )
        self.seasons_canvas.pack(side="left", fill="both", expand=True)
        seasons_scrollbar.pack(side="right", fill="y")

        progress_frame = LabelFrame(main_pane, text="Downloads", padx=8, pady=8)
        main_pane.add(progress_frame, weight=3)

        columns = ("status", "progress", "speed", "size")
        self.download_tree = ttk.Treeview(
            progress_frame,
            columns=columns,
            show="tree headings",
            height=14,
        )
        self.download_tree.heading("#0", text="File")
        self.download_tree.heading("status", text="Status")
        self.download_tree.heading("progress", text="Progress")
        self.download_tree.heading("speed", text="Speed")
        self.download_tree.heading("size", text="Size")
        self.download_tree.column("#0", width=330, minwidth=220)
        self.download_tree.column("status", width=170, minwidth=120)
        self.download_tree.column("progress", width=100, minwidth=80, anchor="center")
        self.download_tree.column("speed", width=110, minwidth=90, anchor="e")
        self.download_tree.column("size", width=110, minwidth=90, anchor="e")
        self.download_tree.pack(fill="both", expand=True)

        log_frame = LabelFrame(container, text="Log", padx=8, pady=8)
        log_frame.pack(fill="both", expand=False, pady=(8, 0))

        self.log_text = ttk.Treeview(log_frame, columns=("message",), show="headings", height=5)
        self.log_text.heading("message", text="Message")
        self.log_text.column("message", width=850)
        self.log_text.pack(fill="both", expand=True)

    def choose_download_dir(self):
        selected = filedialog.askdirectory(initialdir=self.download_dir_var.get() or str(Path.cwd()))
        if selected:
            self.download_dir_var.set(selected)

    def fetch_clicked(self):
        series_id = self.series_id_var.get().strip()
        if not series_id:
            messagebox.showerror("Missing series ID", "Enter a series ID before fetching seasons.")
            return

        self.set_busy(True, "Fetching series metadata...")
        self.clear_seasons()
        self.clear_downloads()
        self.series_data = None

        def worker():
            try:
                data = fetch_series(series_id)
                self.event_queue.put(("series_loaded", data))
            except Exception as exc:
                self.event_queue.put(("error", f"Failed to fetch series: {exc}"))

        threading.Thread(target=worker, daemon=True).start()

    def download_clicked(self):
        if not self.series_data:
            messagebox.showerror("No series loaded", "Fetch a valid series before downloading.")
            return

        try:
            concurrency = int(self.concurrency_var.get())
        except ValueError:
            messagebox.showerror("Invalid concurrency", "Concurrent downloads must be a number.")
            return

        if concurrency < 1 or concurrency > 16:
            messagebox.showerror("Invalid concurrency", "Use a concurrency value between 1 and 16.")
            return

        destination_root = Path(self.download_dir_var.get()).expanduser()
        if not destination_root:
            messagebox.showerror("Missing download location", "Choose a download location.")
            return

        selected_indices = [
            index for index, season_var in enumerate(self.season_vars) if season_var.get()
        ]
        if not selected_indices:
            messagebox.showerror("No seasons selected", "Select at least one season to download.")
            return

        jobs = self.build_download_jobs(destination_root, selected_indices)
        if not jobs:
            messagebox.showinfo("Nothing to download", "No episodes were found for the selected seasons.")
            return

        self.clear_downloads()
        self.cancel_event.clear()
        self.populate_downloads(jobs)
        self.set_downloading(True)
        self.status_var.set(f"Downloading {len(jobs)} episode(s)...")

        def worker():
            try:
                run_downloads(jobs, concurrency, self.event_queue, self.cancel_event)
                self.event_queue.put(("downloads_finished",))
            except Exception as exc:
                self.event_queue.put(("error", f"Download run failed: {exc}"))

        self.worker_thread = threading.Thread(target=worker, daemon=True)
        self.worker_thread.start()

    def cancel_clicked(self):
        self.cancel_event.set()
        self.status_var.set("Cancelling downloads...")
        self.cancel_button.config(state="disabled")

    def select_all_seasons(self):
        for season_var in self.season_vars:
            season_var.set(True)

    def clear_selected_seasons(self):
        for season_var in self.season_vars:
            season_var.set(False)

    def build_download_jobs(self, destination_root, selected_indices):
        title = safe_path_name(self.series_data["title"])
        jobs = []

        for index in selected_indices:
            season = self.series_data["content"][index]
            season_name = safe_path_name(season["seasonName"])
            season_folder = destination_root / title / season_name

            for episode in season.get("episodes", []):
                link = episode.get("link")
                if not link:
                    continue

                file_name = filename_from_url(link)
                dest_path = season_folder / file_name
                display_name = f"{season_name}/{file_name}"
                jobs.append((link, dest_path, display_name))

        return jobs

    def process_events(self):
        try:
            while True:
                event = self.event_queue.get_nowait()
                event_type = event[0]

                if event_type == "series_loaded":
                    self.handle_series_loaded(event[1])
                elif event_type == "file_status":
                    _, display_name, status, downloaded, total, speed = event
                    self.update_file(display_name, status, downloaded, total, speed)
                elif event_type == "file_progress":
                    _, display_name, downloaded, total, speed = event
                    self.update_file(display_name, "Downloading", downloaded, total, speed)
                elif event_type == "downloads_finished":
                    self.set_downloading(False)
                    if self.cancel_event.is_set():
                        self.status_var.set("Download cancelled.")
                    else:
                        self.status_var.set("Download run finished.")
                elif event_type == "log":
                    self.add_log(event[1])
                elif event_type == "error":
                    self.set_busy(False)
                    self.set_downloading(False)
                    self.add_log(event[1])
                    messagebox.showerror("Error", event[1])
        except queue.Empty:
            pass

        self.root.after(100, self.process_events)

    def handle_series_loaded(self, data):
        self.series_data = data
        self.clear_seasons()

        for season in data["content"]:
            episode_count = len(season.get("episodes", []))
            season_var = BooleanVar(value=False)
            self.season_vars.append(season_var)
            checkbox = ttk.Checkbutton(
                self.seasons_check_frame,
                text=f"{season['seasonName']} ({episode_count} episodes)",
                variable=season_var,
            )
            checkbox.pack(fill="x", anchor="w", pady=2)

        self.download_button.config(state="normal")
        self.set_busy(False, f"Loaded: {data['title']}")
        self.add_log(f"Loaded {data['title']} with {len(data['content'])} season(s).")

    def populate_downloads(self, jobs):
        for _, _, display_name in jobs:
            item_id = self.download_tree.insert(
                "", "end", text=display_name, values=("Queued", "0%", "-", "unknown")
            )
            self.tree_items[display_name] = item_id

    def update_file(self, display_name, status, downloaded, total, speed=None):
        item_id = self.tree_items.get(display_name)
        if not item_id:
            return

        if total:
            progress = min(100, int(downloaded / total * 100)) if downloaded is not None else 0
            size_text = f"{format_bytes(downloaded)} / {format_bytes(total)}"
            progress_text = f"{progress}%"
        else:
            size_text = format_bytes(downloaded)
            progress_text = "..."

        self.download_tree.item(
            item_id, values=(status, progress_text, format_speed(speed), size_text)
        )

    def clear_seasons(self):
        for child in self.seasons_check_frame.winfo_children():
            child.destroy()
        self.season_vars.clear()

    def clear_downloads(self):
        self.download_tree.delete(*self.download_tree.get_children())
        self.tree_items.clear()

    def add_log(self, message):
        self.log_text.insert("", "end", values=(message,))
        children = self.log_text.get_children()
        if children:
            self.log_text.see(children[-1])

    def set_busy(self, busy, status=None):
        self.fetch_button.config(state="disabled" if busy else "normal")
        if status:
            self.status_var.set(status)

    def set_downloading(self, downloading):
        self.fetch_button.config(state="disabled" if downloading else "normal")
        can_download = self.series_data is not None
        self.download_button.config(
            state="disabled" if downloading or not can_download else "normal"
        )
        self.cancel_button.config(state="normal" if downloading else "disabled")


def main():
    root = Tk()
    ttk.Style().theme_use("clam")
    app = DownloaderApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
