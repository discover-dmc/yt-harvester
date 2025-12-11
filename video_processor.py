import pandas as pd
import gspread
import yt_dlp
import time
import argparse
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, BarColumn, TextColumn, TimeElapsedColumn
from rich.panel import Panel
from rich.table import Table
from rich.layout import Layout
from rich import box
from rich.live import Live
from rich.rule import Rule
from pyfiglet import figlet_format
import json
import os


# --- CONFIGURATION ---
INPUT_CSV_FILE = 'Dom Snow-videos.csv'
GOOGLE_SHEET_NAME = 'hacklists'
TARGET_TAB_NAME = 'yt_101225'
SERVICE_ACCOUNT_FILE = 'credentials.json'
MAX_WORKERS = 5
OUTPUT_FORMAT = 'google_sheets'  # 'google_sheets', 'csv', 'json'
# ---------------------


# Initialize Rich Console
console = Console()


def get_video_metadata(video_id):
    """
    Fetches rich metadata for a YouTube video using yt-dlp.
    """
    url = f"https://www.youtube.com/watch?v={video_id}"
    ydl_opts = {
        'quiet': True,
        'no_warnings': True,
        'skip_download': True,
        'extract_flat': False,
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)

            duration_seconds = info.get('duration', 0)
            duration_str = str(timedelta(seconds=duration_seconds))

            metadata = {
                'Video ID': video_id,
                'URL': url,
                'Title': info.get('track', info.get('title')),
                'Artist': info.get('artist', info.get('uploader')),
                'Duration': duration_str,
                'Category': info.get('categories', ['Unknown'])[0] if info.get('categories') else 'Unknown',
                'Record Label': 'N/A',
                'Upload Date': info.get('upload_date', 'N/A')
            }

            if 'record_label' in info and info['record_label']:
                metadata['Record Label'] = info['record_label']
            elif 'publisher' in info and info['publisher']:
                metadata['Record Label'] = info['publisher']

            return metadata

    except yt_dlp.utils.DownloadError as e:
        if 'Private video' in str(e) or 'Video unavailable' in str(e):
            return {'error': 'Private/Unavailable'}
        else:
            return {'error': 'DownloadError'}
    except Exception as e:
        return {'error': str(e)}


def main():
    # Parse CLI arguments
    parser = argparse.ArgumentParser(description="YouTube Metadata Harvester")
    parser.add_argument("--input", default=INPUT_CSV_FILE, help="CSV file with video IDs")
    parser.add_argument("--sheet", default=GOOGLE_SHEET_NAME, help="Google Sheets name")
    parser.add_argument("--tab", default=TARGET_TAB_NAME, help="Target sheet tab")
    parser.add_argument("--creds", default=SERVICE_ACCOUNT_FILE, help="Service account JSON file")
    parser.add_argument("--workers", type=int, default=MAX_WORKERS, help="Number of concurrent workers")
    parser.add_argument("--format", choices=['google_sheets', 'csv', 'json'], default=OUTPUT_FORMAT, help="Output format")
    args = parser.parse_args()

    # ASCII Art Banner
    console.print(figlet_format("YouTube Harvester", font="slant"), style="cyan")

    # Creative Banner Panel
    console.print(Panel.fit(
        "[bold cyan]YouTube Metadata Harvester[/bold cyan]\n"
        "[italic white]High-Speed Concurrent Processor[/italic white]",
        border_style="cyan",
        box=box.DOUBLE,
        padding=(1, 4)
    ))

    # Connect to Google Sheets (if needed)
    worksheet = None
    if args.format == 'google_sheets':
        with console.status("[bold green]Authenticating with Google...[/bold green]", spinner="dots"):
            try:
                gc = gspread.service_account(filename=args.creds)
                sh = gc.open(args.sheet)
                try:
                    worksheet = sh.worksheet(args.tab)
                except gspread.WorksheetNotFound:
                    console.log(f"[yellow]Tab '{args.tab}' not found. Creating it...[/yellow]")
                    worksheet = sh.add_worksheet(title=args.tab, rows=1000, cols=10)
                console.log(f"[green]✔ Connected to: [bold]{args.sheet}[/bold] > [bold]{args.tab}[/bold][/green]")
            except Exception as e:
                console.print(f"[bold red]✘ Connection Failed:[/bold red] {e}")
                return

    # Read CSV
    video_ids = []
    with console.status("[bold blue]Reading CSV file...[/bold blue]", spinner="simpleDotsScrolling"):
        try:
            df = pd.read_csv(args.input)
            video_id_col = df.columns[0]
            video_ids = df[video_id_col].dropna().unique().tolist()
            time.sleep(0.5)
            console.log(f"[green]✔ Loaded {len(video_ids)} unique videos from {args.input}[/green]")
        except Exception as e:
            console.print(f"[bold red]✘ CSV Error:[/bold red] {e}")
            return

    # Setup Live Table for real-time updates
    table = Table(title="Live Results", box=box.ROUNDED)
    table.add_column("Video ID")
    table.add_column("Title")
    table.add_column("Status")
    live = Live(table, refresh_per_second=4)
    live.start()

    # Processing Loop
    results_to_upload = []
    failed = []

    job_progress = Progress(
        SpinnerColumn("moon"),  # Try "moon", "earth", "monkey"
        TextColumn("[bold blue]{task.description}", justify="right"),
        BarColumn(bar_width=None, style="cyan", complete_style="bold blue"),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        TimeElapsedColumn(),
        console=console,
        expand=True
    )

    console.print(f"\n[bold white]Starting {args.workers} concurrent workers...[/bold white]")

    with job_progress:
        task_id = job_progress.add_task("Fetching Metadata...", total=len(video_ids))
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            future_to_vid = {executor.submit(get_video_metadata, vid): vid for vid in video_ids}
            for future in as_completed(future_to_vid):
                data = future.result()
                if data and 'error' not in data:
                    row = [
                        data['Video ID'],
                        data['URL'],
                        data['Artist'],
                        data['Title'],
                        data['Duration'],
                        data['Record Label'],
                        data['Category'],
                        data['Upload Date']
                    ]
                    results_to_upload.append(row)
                    table.add_row(data['Video ID'], data['Title'], "[green]Success")
                else:
                    failed.append(data)
                    table.add_row(future_to_vid[future], "N/A", "[red]Failed")
                job_progress.advance(task_id)
                live.update(table)

    live.stop()

    # Output results
    headers = ['Video ID', 'URL', 'Artist', 'Title/Track', 'Duration', 'Record Label', 'Category', 'Upload Date']

    if args.format == 'csv':
        df_output = pd.DataFrame(results_to_upload, columns=headers)
        df_output.to_csv('metadata_output.csv', index=False)
        console.print(f"[bold green]✔ Saved {len(results_to_upload)} records to metadata_output.csv[/bold green]")
    elif args.format == 'json':
        json_output = [dict(zip(headers, row)) for row in results_to_upload]
        with open('metadata_output.json', 'w') as f:
            json.dump(json_output, f, indent=2)
        console.print(f"[bold green]✔ Saved {len(results_to_upload)} records to metadata_output.json[/bold green]")
    elif args.format == 'google_sheets':
        if results_to_upload:
            console.rule("[bold red]Uploading Data to Google Sheets[/bold red]")
            with console.status("[bold magenta]Uploading data to Cloud...[/bold magenta]", spinner="bouncingBall"):
                try:
                    if not worksheet.get_all_values():
                        worksheet.append_row(headers)
                    worksheet.batch_update([{
                        "range": f"A2:{chr(ord('A') + len(headers) - 1)}{len(results_to_upload) + 1}",
                        "values": results_to_upload
                    }])
                    console.print(f"[bold green]✔ Uploaded {len(results_to_upload)} records to Google Sheets[/bold green] :tada:")
                except Exception as e:
                    console.print(f"[bold red]✘ Upload Failed:[/bold red] {e}")
        else:
            console.print("[bold red]No data found to upload.[/bold red]")

    # Execution Summary Table
    summary_table = Table(title="Execution Summary", box=box.ROUNDED, row_styles=["dim", ""], header_style="bold cyan")
    summary_table.add_column("Metric", style="cyan", no_wrap=True)
    summary_table.add_column("Value", style="magenta")

    summary_table.add_row("Total Processed", str(len(video_ids)))
    summary_table.add_row("Successful Fetches", str(len(results_to_upload)))
    summary_table.add_row("Failed/Skipped", str(len(failed)))
    summary_table.add_row("Output Format", args.format)

    console.print("\n")
    console.print(summary_table)
    console.print(f"[bold green]✔ Job Complete![/bold green] :tada:")

    # Textual TUI Dashboard (Optional: uncomment for interactive dashboard)
    # from textual.app import App
    # from textual.widgets import Static, Header, Footer
    # class Dashboard(App):
    #     def compose(self):
    #         yield Header()
    #         yield Static("YouTube Harvester Dashboard", id="welcome")
    #         yield Footer()
    # Dashboard().run()


if __name__ == "__main__":
    main()
