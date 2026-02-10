from utils.video_utils import (
    extract_youtube_video_id,
    get_youtube_video_views,
    get_youtube_channel_id_from_video
)
from config import YOUTUBE_API_KEY
from googleapiclient.discovery import build

def get_youtube_channel_id_from_handle(handle: str) -> str | None:
    """
    Fetches the YouTube channel ID from a given handle (username or custom URL)
    using the YouTube Data API.
    """
    if not YOUTUBE_API_KEY:
        print("YouTube API key is not configured.")
        return None

    try:
        youtube = build('youtube', 'v3', developerKey=YOUTUBE_API_KEY)
        
        # Remove '@' if present for handle search
        search_handle = handle.lstrip('@')

        # Try searching by forHandle (for modern @handles)
        request = youtube.channels().list(
            part="id",
            forHandle=search_handle
        )
        response = request.execute()

        if response and 'items' in response and len(response['items']) > 0:
            return response['items'][0]['id']
        
        # If not found by handle, try searching by forUsername (for legacy usernames)
        request = youtube.channels().list(
            part="id",
            forUsername=search_handle
        )
        response = request.execute()

        if response and 'items' in response and len(response['items']) > 0:
            return response['items'][0]['id']

        return None
    except Exception as e:
        print(f"Error fetching YouTube channel ID for handle {handle}: {e}")
        return None

def get_views_from_url(url: str) -> int:
    """
    Helper to determine the platform from a URL and fetch views.
    """
    # This is a stub. You would implement API calls here.
    if "youtube.com" in url or "youtu.be" in url:
        video_id = extract_youtube_video_id(url)
        if video_id:
            return get_youtube_video_views(video_id)
    elif "tiktok.com" in url:
        # Call TikTok API
        pass
    # Add other platforms as needed...
    return 0 # Return 0 as a placeholder
