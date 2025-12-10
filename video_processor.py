import pandas as pd
import gspread
import yt_dlp
import time
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed

# New "Creative" UI Library
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, BarColumn, TextColumn, TimeElapsedColumn
from rich.panel import Panel
from rich.table import Table
from rich.layout import Layout
from rich import box

# --- CONFIGURATION ---
INPUT_CSV_FILE = 'Dom Snow-videos.csv'
GOOGLE_SHEET_NAME = 'YouTube Metadata Export'
TARGET_TAB_NAME = 'yt_101225'
SERVICE_ACCOUNT_FILE = 'credentials.json'
MAX_WORKERS = 5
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

    except Exception as e:
        return None

def main():
    # 1. Creative Banner
    console.print(Panel.fit(
        "[bold cyan]YouTube Metadata Harvester[/bold cyan]\n"
        "[italic white]High-Speed Concurrent Processor[/italic white]",
        border_style="cyan",
        box=box.DOUBLE,
        padding=(1, 4)
    ))

    # 2. Connect to Google Sheets (with Spinner)
    worksheet = None
    with console.status("[bold green]Authenticating with Google...[/bold green]", spinner="dots"):
        try:
            gc = gspread.service_account(filename=SERVICE_ACCOUNT_FILE)
            sh = gc.open(GOOGLE_SHEET_NAME)
            try:
                worksheet = sh.worksheet(TARGET_TAB_NAME)
            except gspread.WorksheetNotFound:
                console.log(f"[yellow]Tab '{TARGET_TAB_NAME}' not found. Creating it...[/yellow]")
                worksheet = sh.add_worksheet(title=TARGET_TAB_NAME, rows=1000, cols=10)
            console.log(f"[green]✔ Connected to: [bold]{GOOGLE_SHEET_NAME}[/bold] > [bold]{TARGET_TAB_NAME}[/bold][/green]")
        except Exception as e:
            console.print(f"[bold red]✘ Connection Failed:[/bold red] {e}")
            return

    # 3. Read CSV
    video_ids = []
    with console.status("[bold blue]Reading CSV file...[/bold blue]", spinner="simpleDotsScrolling"):
        try:
            df = pd.read_csv(INPUT_CSV_FILE)
            video_id_col = df.columns[0]
            video_ids = df[video_id_col].dropna().unique().tolist()
            time.sleep(0.5) # Slight pause for visual effect
            console.log(f"[green]✔ Loaded {len(video_ids)} unique videos from {INPUT_CSV_FILE}[/green]")
        except Exception as e:
            console.print(f"[bold red]✘ CSV Error:[/bold red] {e}")
            return

    # Setup Headers if needed
    headers = ['Video ID', 'URL', 'Artist', 'Title/Track', 'Duration', 'Record Label', 'Category', 'Upload Date']
    if not worksheet.get_all_values():
        worksheet.append_row(headers)

    # 4. Processing Loop (The Creative Part)
    results_to_upload = []
    
    # Custom Progress Bar Configuration
    job_progress = Progress(
        SpinnerColumn("earth"), # Earth spinning animation
        TextColumn("[bold blue]{task.description}", justify="right"),
        BarColumn(bar_width=None, style="cyan", complete_style="bold blue"),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        TimeElapsedColumn(),
        console=console,
        expand=True
    )

    console.print(f"\n[bold white]Starting {MAX_WORKERS} concurrent workers...[/bold white]")
    
    with job_progress:
        task_id = job_progress.add_task("Fetching Metadata...", total=len(video_ids))
        
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            future_to_vid = {executor.submit(get_video_metadata, vid): vid for vid in video_ids}
            
            for future in as_completed(future_to_vid):
                data = future.result()
                if data:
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
                
                # Advance progress bar
                job_progress.advance(task_id)

    # 5. Batch Upload (with Summary Table)
    if results_to_upload:
        with console.status("[bold magenta]Uploading data to Cloud...[/bold magenta]", spinner="bouncingBall"):
            try:
                worksheet.append_rows(results_to_upload)
                
                # Create a Summary Table
                table = Table(title="Execution Summary", box=box.ROUNDED)
                table.add_column("Metric", style="cyan", no_wrap=True)
                table.add_column("Value", style="magenta")

                table.add_row("Total Processed", str(len(video_ids)))
                table.add_row("Successful Fetches", str(len(results_to_upload)))
                table.add_row("Failed/Skipped", str(len(video_ids) - len(results_to_upload)))
                table.add_row("Target Sheet", TARGET_TAB_NAME)

                console.print("\n")
                console.print(table)
                console.print(f"[bold green]✔ Job Complete![/bold green]")
                
            except Exception as e:
                console.print(f"[bold red]✘ Upload Failed:[/bold red] {e}")
    else:
        console.print("[bold red]No data found to upload.[/bold red]")

if __name__ == "__main__":
    main()