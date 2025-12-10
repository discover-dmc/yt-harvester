import pandas as pd
import gspread
import yt_dlp
import time
from datetime import timedelta
from tqdm import tqdm
from concurrent.futures import ThreadPoolExecutor, as_completed
from colorama import Fore, Style, init

# --- CONFIGURATION ---
INPUT_CSV_FILE = 'Dom Snow-videos.csv'
GOOGLE_SHEET_NAME = 'hacklists' # The name of the entire Spreadsheet file
TARGET_TAB_NAME = 'yt_101225'                 # The specific tab (worksheet) name you requested
SERVICE_ACCOUNT_FILE = 'credentials.json'
MAX_WORKERS = 5                               # How many videos to check at once (Speed boost)
# ---------------------

# Initialize colorama for colored output
init(autoreset=True)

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
        # We create a new instance per thread to avoid conflicts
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
        # Return None so we can skip this video in the final output
        return None

def main():
    print(f"\n{Fore.CYAN}{Style.BRIGHT}╔════════════════════════════════════════════════════╗")
    print(f"{Fore.CYAN}{Style.BRIGHT}║   High-Speed YouTube Metadata Fetcher v2.0         ║")
    print(f"{Fore.CYAN}{Style.BRIGHT}╚════════════════════════════════════════════════════╝{Style.RESET_ALL}\n")

    # 1. Connect to Google Sheets
    try:
        print(f"{Fore.YELLOW}Creating connection to Google Sheets...{Style.RESET_ALL}")
        gc = gspread.service_account(filename=SERVICE_ACCOUNT_FILE)
        sh = gc.open(GOOGLE_SHEET_NAME)
        
        # Try to open the specific tab, or create it if it doesn't exist
        try:
            worksheet = sh.worksheet(TARGET_TAB_NAME)
        except gspread.WorksheetNotFound:
            print(f"{Fore.MAGENTA}Tab '{TARGET_TAB_NAME}' not found. Creating it...{Style.RESET_ALL}")
            worksheet = sh.add_worksheet(title=TARGET_TAB_NAME, rows=1000, cols=10)
            
        print(f"{Fore.GREEN}✔ Connected to sheet: {GOOGLE_SHEET_NAME} > {TARGET_TAB_NAME}{Style.RESET_ALL}")
    except Exception as e:
        print(f"{Fore.RED}✘ Error connecting to Google Sheets: {e}{Style.RESET_ALL}")
        return

    # 2. Read CSV
    try:
        print(f"{Fore.YELLOW}Reading input CSV...{Style.RESET_ALL}")
        df = pd.read_csv(INPUT_CSV_FILE)
        video_id_col = df.columns[0]
        video_ids = df[video_id_col].dropna().unique().tolist()
        print(f"{Fore.GREEN}✔ Found {len(video_ids)} unique videos to process.{Style.RESET_ALL}")
    except Exception as e:
        print(f"{Fore.RED}✘ Error reading CSV: {e}{Style.RESET_ALL}")
        return

    # 3. Setup Headers
    headers = ['Video ID', 'URL', 'Artist', 'Title/Track', 'Duration', 'Record Label', 'Category', 'Upload Date']
    
    # Check if header row exists, if not, add it
    existing_data = worksheet.get_all_values()
    if not existing_data:
        worksheet.append_row(headers)
    elif existing_data[0] != headers:
        pass

    # 4. Process Videos in Parallel
    results_to_upload = []
    
    print(f"\n{Fore.CYAN}Starting processing with {MAX_WORKERS} concurrent workers...{Style.RESET_ALL}")
    
    # ThreadPoolExecutor runs multiple downloads at once
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        # Submit all tasks
        future_to_vid = {executor.submit(get_video_metadata, vid): vid for vid in video_ids}
        
        # Custom progress bar format
        # l_bar is left side, bar is the visual bar, r_bar is right side info
        bar_format = "{l_bar}{bar}| {n_fmt}/{total_fmt} [{elapsed}<{remaining}, {rate_fmt}]"
        
        # tqdm creates the progress bar
        pbar = tqdm(as_completed(future_to_vid), total=len(video_ids), 
                   unit="vid", colour="green", bar_format=bar_format)
        
        for future in pbar:
            data = future.result()
            if data:
                # Prepare row for Google Sheet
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
            else:
                # If a video fails, we just continue; the error was caught in the function
                pass

    # 5. Batch Upload to Google Sheets
    if results_to_upload:
        print(f"\n{Fore.YELLOW}Uploading {len(results_to_upload)} rows to Google Sheets...{Style.RESET_ALL}")
        try:
            worksheet.append_rows(results_to_upload)
            print(f"{Fore.GREEN}{Style.BRIGHT}✔ Success! Upload complete.{Style.RESET_ALL}")
        except Exception as e:
            print(f"{Fore.RED}✘ Error uploading data: {e}{Style.RESET_ALL}")
    else:
        print(f"{Fore.RED}No data found to upload.{Style.RESET_ALL}")

    print(f"\n{Fore.CYAN}--- Job Finished ---{Style.RESET_ALL}")

if __name__ == "__main__":
    main()