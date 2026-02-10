"""
This module contains utility functions for handling video URLs and IDs.
"""
import re
import http.client
import json
from urllib.parse import quote
from googleapiclient.discovery import build
from config import YOUTUBE_API_KEY, RAPID_API_KEY, APIFY_API_KEY
from apify_client import ApifyClient

def extract_instagram_reel_id(url: str) -> str | None:
    """
    Extracts the Instagram reel ID from a given URL.
    """
    # Support /reel/, /p/, and /share/reel/ URLs
    patterns = [
        r"(?:https?://)?(?:www\.)?instagram\.com/reel/([A-Za-z0-9_-]+)",
        r"(?:https?://)?(?:www\.)?instagram\.com/p/([A-Za-z0-9_-]+)",
        r"(?:https?://)?(?:www\.)?instagram\.com/share/reel/([A-Za-z0-9_-]+)"
    ]
    for pat in patterns:
        match = re.search(pat, url)
        if match:
            return match.group(1)
    return None

def get_instagram_reel_info(url: str) -> dict | None:
    """
    Fetches Instagram reel information using Apify's Instagram Scraper.
    Works with URLs like: https://www.instagram.com/reel/{code}
    Returns {'views': int, 'username': str, 'url': str, 'title': str}
    """
    if not APIFY_API_KEY:
        print("Error: APIFY_API_KEY is not configured")
        return None

    try:
        url = (url or "").strip()
        if not url:
            print("Error: Empty URL provided")
            return None

        if not url.startswith(("http://", "https://")):
            url = "https://" + url

        # Initialize Apify client
        client = ApifyClient(APIFY_API_KEY)

        # Run actor with the reel URL
        run_input = {"directUrls": [url]}
        run = client.actor("apify/instagram-scraper").call(run_input=run_input)

        dataset_id = run.get("defaultDatasetId")
        if not dataset_id:
            print("Error: No dataset ID returned by Apify")
            return None

        # Fetch dataset items
        dataset_client = client.dataset(dataset_id)
        items = list(dataset_client.iterate_items())

        if not items:
            print("Error: No data found in dataset")
            return None

        item = items[0]  # take first reel data
        return {
            "views": item.get("videoPlayCount", 0) or 0,
            "username": (item.get("ownerUsername") or "").lstrip("@"),
            "url": item.get("url", url),
            "title": item.get("caption", ""),
        }

    except Exception as e:
        print(f"Error fetching Instagram reel info: {type(e).__name__}: {e}")
        return None

def get_tiktok_video_info(url: str) -> dict | None:
    """
    Fetches TikTok video information using the RapidAPI endpoint.
    Works with URLs like: https://www.tiktok.com/@username/video/{id}
    Returns {'views': int, 'username': str, 'url': str, 'title': str}
    """
    if not RAPID_API_KEY:
        print("Error: RAPID_API_KEY is not configured")
        return None

    conn = None
    try:
        url = (url or "").strip()
        if not url:
            print("Error: Empty URL provided")
            return None

        if not url.startswith(("http://", "https://")):
            url = "https://" + url

        conn = http.client.HTTPSConnection("tiktok-api-fast-reliable-data-scraper.p.rapidapi.com")
        headers = {
            'x-rapidapi-key': RAPID_API_KEY,
            'x-rapidapi-host': "tiktok-api-fast-reliable-data-scraper.p.rapidapi.com"
        }

        print("Debug - Sending request to RapidAPI host")
        video_id = url.split("/")[-1].split("?")[0]
        conn.request("GET", f"/video/{video_id}", headers=headers)
        try:
            res = conn.getresponse()
        except Exception as e:
            print(f"Error getting response: {e}")
            return None

        print(f"Debug - Received response status: {res.status}")
        if res.status != 200:
            print(f"Error: API returned status {res.status}")
            try:
                conn.close()
            except Exception:
                pass
            return None

        try:
            raw_data = res.read()
        except Exception as e:
            print(f"Error reading response: {e}")
            return None

        try:
            text = raw_data.decode("utf-8", errors="replace")
        except Exception as e:
            print(f"Error decoding response text: {e}")
            print(f"Raw response: {raw_data[:200]}...")
            return None

        try:
            data = json.loads(text)
        except Exception as e:
            print(f"Error decoding API response: {e}\nResponse text: {text[:500]}...")
            return None

        if not data:
            print("No data received from API")
            return None

        result = data.get("result", {})
        username = data.get("data", {}).get("aweme_detail", {}).get("author", {}).get("unique_id", "")
        if not username:
            print(f"Error: Could not find username in API response.\nFull response: {json.dumps(data, indent=2)[:500]}")
            return None

        views = data.get("data", {}).get("aweme_detail", {}).get("statistics", {}).get("play_count", 0)
        try:
            views = int(views)
        except (ValueError, TypeError):
            views = 0

        title = data.get("data", {}).get("aweme_detail", {}).get("desc", "")
        if not title:
            print(f"Error: Could not find title in API response.\nFull response: {json.dumps(data, indent=2)[:500]}")
            return None

        return {
            "views": views,
            "username": username.lstrip("@"),
            "url": url,
            "title": title,
        }
    except Exception as e:
        print(f"Error fetching Instagram reel info: {type(e).__name__}: {e}")
        return None
    finally:
        try:
            if conn:
                conn.close()
        except Exception:
            pass
        
def get_x_video_info(url: str) -> dict | None:
    """
    Fetches X video information using the RapidAPI endpoint.
    Works with URLs like: https://www.x.com/@username/video/{id}
    Returns {'views': int, 'username': str, 'url': str, 'title': str}
    """
    if not RAPID_API_KEY:
        print("Error: RAPID_API_KEY is not configured")
        return None

    conn = None
    try:
        url = (url or "").strip()
        if not url:
            print("Error: Empty URL provided")
            return None

        if not url.startswith(("http://", "https://")):
            url = "https://" + url

        conn = http.client.HTTPSConnection("twitter241.p.rapidapi.com")
        
        headers = {
            'x-rapidapi-key': RAPID_API_KEY,
            'x-rapidapi-host': "twitter241.p.rapidapi.com"
        }

        print("Debug - Sending request to RapidAPI host")
        
        # ✅ Extract tweet ID (xid) from URL
        match = re.search(r"status/(\d+)", url)
        if match:
            xid = match.group(1)
        else:
            raise ValueError("Invalid X URL")
        
        conn.request("GET", f"/tweet-v2?pid={xid}", headers=headers)
        try:
            res = conn.getresponse()
        except Exception as e:
            print(f"Error getting response: {e}")
            return None

        print(f"Debug - Received response status: {res.status}")
        if res.status != 200:
            print(f"Error: API returned status {res.status}")
            try:
                conn.close()
            except Exception:
                pass
            return None

        try:
            raw_data = res.read()
        except Exception as e:
            print(f"Error reading response: {e}")
            return None

        try:
            text = raw_data.decode("utf-8", errors="replace")
        except Exception as e:
            print(f"Error decoding response text: {e}")
            print(f"Raw response: {raw_data[:200]}...")
            return None

        try:
            data = json.loads(text)
        except Exception as e:
            print(f"Error decoding API response: {e}\nResponse text: {text[:500]}...")
            return None

        if not data:
            print("No data received from API")
            return None

        result = data.get("result", {})
        username = data.get("result", {}).get("tweetResult", {}).get("result", {}).get("core", {}).get("user_results", {}).get("result", {}).get("legacy", {}).get("screen_name", "")
        if not username:
            print(f"Error: Could not find username in API response.\nFull response: {json.dumps(data, indent=2)[:500]}")
            return None

        views = data.get("result", {}).get("tweetResult", {}).get("result", {}).get("views", {}).get("count", 0)
        try:
            views = int(views)
        except (ValueError, TypeError):
            views = 0

        title = data.get("result", {}).get("tweetResult", {}).get("result", {}).get("legacy", {}).get("full_text", "")
        if not title:
            print(f"Error: Could not find title in API response.\nFull response: {json.dumps(data, indent=2)[:500]}")
            return None

        return {
            "views": views,
            "username": username.lstrip("@"),
            "url": url,
            "title": title,
        }
    except Exception as e:
        print(f"Error fetching X video info: {type(e).__name__}: {e}")
        return None
    finally:
        try:
            if conn:
                conn.close()
        except Exception:
            pass

def extract_youtube_video_id(url: str) -> str | None:
    """
    Extracts the YouTube video ID from a given URL.
    Supports standard YouTube URLs and shortened youtu.be URLs.
    """
    # Regex for standard YouTube URLs
    youtube_regex = r"(?:https?://)?(?:www\.)?(?:m\.)?(?:youtube\.com|youtu\.be)/(?:watch\?v=|embed/|v/|shorts/)([\w-]{11})(?:\S+)?"
    match = re.search(youtube_regex, url)
    if match:
        return match.group(1)
    return None

def get_youtube_video_views(video_id: str, api_key: str = None) -> int:
    """
    Fetches the view count for a given YouTube video ID using the YouTube Data API.
    
    Args:
        video_id (str): The YouTube video ID
        api_key (str, optional): YouTube API key. If not provided, uses YOUTUBE_API_KEY from config
    """
    # Use provided API key or fall back to config
    youtube_api_key = api_key or YOUTUBE_API_KEY
    
    if not youtube_api_key:
        print("YouTube API key is not configured.")
        return 0

    try:
        youtube = build('youtube', 'v3', developerKey=youtube_api_key)
        request = youtube.videos().list(
            part="statistics",
            id=video_id
        )
        response = request.execute()

        if response and 'items' in response and len(response['items']) > 0:
            statistics = response['items'][0].get('statistics', {})
            view_count = int(statistics.get('viewCount', 0))
            return view_count
        return 0
    except Exception as e:
        print(f"Error fetching YouTube video views for ID {video_id}: {e}")
        return 0

def get_youtube_video_info(video_id: str) -> dict | None:
    """
    Fetches the YouTube video information (title, channel ID) for a given video ID using the YouTube Data API.
    """
    if not YOUTUBE_API_KEY:
        print("YouTube API key is not configured.")
        return None

    try:
        youtube = build('youtube', 'v3', developerKey=YOUTUBE_API_KEY)
        request = youtube.videos().list(
            part="snippet",
            id=video_id
        )
        response = request.execute()

        if response and 'items' in response and len(response['items']) > 0:
            snippet = response['items'][0].get('snippet', {})
            return {
                'channel_id': snippet.get('channelId'),
                'title': snippet.get('title'),
                'channel_title': snippet.get('channelTitle')
            }
        return None
    except Exception as e:
        print(f"Error fetching YouTube video info for ID {video_id}: {e}")
        return None

def get_youtube_channel_id_from_video(video_id: str) -> str | None:
    """
    Fetches the YouTube channel ID for a given video ID using the YouTube Data API.
    """
    video_info = get_youtube_video_info(video_id)
    return video_info.get('channel_id') if video_info else None

# def get_instagram_reel_info(url: str) -> dict | None:
    """
    Fetches Instagram reel information using the RapidAPI endpoint.
    Works with URLs like: https://www.instagram.com/reel/{code}
    Returns {'views': int, 'username': str, 'url': str, 'title': str}
    """
#    if not RAPID_API_KEY:
#        print("Error: RAPID_API_KEY is not configured")
#        return None

#    conn = None
#    try:
#        url = (url or "").strip()
#        if not url:
#            print("Error: Empty URL provided")
#            return None

#        if not url.startswith(("http://", "https://")):
#            url = "https://" + url

#        reel_id = extract_instagram_reel_id(url)
#        if not reel_id:
#            print("Error: Invalid Instagram reel URL format")
#            return None

#        conn = http.client.HTTPSConnection("instagram-social-api.p.rapidapi.com")
#        headers = {
#            'x-rapidapi-key': RAPID_API_KEY,
#            'x-rapidapi-host': "instagram-social-api.p.rapidapi.com"
#        }

#        print("Debug - Sending request to RapidAPI host")
#        encoded_url = quote(url)
#        conn.request("GET", f"/v1/post_info?code_or_id_or_url={encoded_url}", headers=headers)
#        try:
#            res = conn.getresponse()
#        except Exception as e:
#            print(f"Error getting response: {e}")
#            return None

#        print(f"Debug - Received response status: {res.status}")
#        if res.status != 200:
#            print(f"Error: API returned status {res.status}")
#            try:
#                conn.close()
#            except Exception:
#                pass
#            return None

#        try:
#            raw_data = res.read()
#        except Exception as e:
#            print(f"Error reading response: {e}")
#            return None

#        try:
#            text = raw_data.decode("utf-8", errors="replace")
#        except Exception as e:
#            print(f"Error decoding response text: {e}")
#            print(f"Raw response: {raw_data[:200]}...")
#            return None

#        try:
#            data = json.loads(text)
#        except Exception as e:
#            print(f"Error decoding API response: {e}\nResponse text: {text[:500]}...")
#            return None

#        if not data:
#            print("No data received from API")
#            return None

#        result = data.get("result", {})
#        username = data.get("data", {}).get("user", {}).get("username", "")
#        if not username:
#            print(f"Error: Could not find username in API response.\nFull response: {json.dumps(data, indent=2)[:500]}")
#            return None

#        views = data.get("data", {}).get("metrics", {}).get("play_count", 0)
#        try:
#            views = int(views)
#        except (ValueError, TypeError):
#            views = 0

#        title = data.get("data", {}).get("caption", {}).get("text", "")
#        if not title:
#            print(f"Error: Could not find title in API response.\nFull response: {json.dumps(data, indent=2)[:500]}")
#            return None

#        return {
#            "views": views,
#            "username": username.lstrip("@"),
#            "url": url,
#            "title": title,
#        }
#    except Exception as e:
#        print(f"Error fetching Instagram reel info: {type(e).__name__}: {e}")
#        return None
#    finally:
#        try:
#            if conn:
#                conn.close()
#        except Exception:
#            pass
