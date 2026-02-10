import random
import string
import discord
import requests
from config import YOUTUBE_API_KEY, RAPID_API_KEY, APIFY_API_KEY
import http.client
import json
from apify_client import ApifyClient

def generate_verification_code():
    return str(random.randint(1000, 9999))

def get_youtube_channel_description(channel_id: str) -> str:
    from googleapiclient.discovery import build
    youtube = build("youtube", "v3", developerKey=YOUTUBE_API_KEY)
    req = youtube.channels().list(part="snippet", id=channel_id)
    res = req.execute()
    if "items" in res and len(res["items"]) > 0:
        return res["items"][0]["snippet"]["description"]
    return ""

# def get_instagram_bio(username: str) -> str | None:
#     """
#     Fetches the Instagram bio for a given username.
#     """
#     try:
#         conn = http.client.HTTPSConnection("instagram-looter2.p.rapidapi.com")
#         headers = {
#             "x-rapidapi-key": RAPID_API_KEY,
#             "x-rapidapi-host": "instagram-looter2.p.rapidapi.com"
#         }
#         conn.request("GET", f"/profile?username={username}", headers=headers)
#         res = conn.getresponse()
#         data = res.read().decode("utf-8")
#         json_data = json.loads(data)
#         bio = json_data.get("biography")
#         print(bio)  # ✅ Direct field
#         return bio
#     except Exception as e:
#         print(f"Error fetching Instagram bio for {username}: {e}")
#         return None

def get_instagram_bio(username: str) -> str | None:
    """
    Fetches the Instagram bio for a given username using Apify's Instagram Scraper.
    """
    try:
        client = ApifyClient(APIFY_API_KEY)

        run_input = {
            "directUrls": [f"https://www.instagram.com/{username}/"],
            "searchType": "user",
            "resultsType": "details",  # 👈 only profile details
        }

        run = client.actor("apify/instagram-scraper").call(run_input=run_input)

        # Iterate dataset and extract biography
        for item in client.dataset(run["defaultDatasetId"]).iterate_items():
            bio = item.get("biography", "")
            print("User Bio:", bio)
            return bio

        return None  # No bio found
    except Exception as e:
        print(f"Error fetching Instagram bio for {username}: {e}")
        return None
    
def get_x_bio(username: str) -> str | None:
    """
    Fetches the Twitter (X) bio for a given username.
    """
    try:
        conn = http.client.HTTPSConnection("twitter241.p.rapidapi.com")

        headers = {
            "x-rapidapi-key": RAPID_API_KEY,
            "x-rapidapi-host": "twitter241.p.rapidapi.com"
        }

        conn.request("GET", f"/user?username={username}", headers=headers)
        res = conn.getresponse()
        data = res.read().decode("utf-8")

        json_data = json.loads(data)
        # ✅ Navigate into the nested structure safely
        bio = (
            json_data.get("result", {})
                     .get("data", {})
                     .get("user", {})
                     .get("result", {})
                     .get("legacy", {})
                     .get("description")
        )
        print(bio)
        return bio
    except Exception as e:
        print(f"Error fetching Twitter bio for {username}: {e}")
        return None
    
def get_tiktok_bio(username: str) -> str | None:
    """
    Fetch TikTok bio/description for a given username.
    Returns the bio if found, else None.
    """
    try:
        conn = http.client.HTTPSConnection("tiktok-api-fast-reliable-data-scraper.p.rapidapi.com")
        headers = {
            'x-rapidapi-key': RAPID_API_KEY,
            'x-rapidapi-host': "tiktok-api-fast-reliable-data-scraper.p.rapidapi.com"
        }

        conn.request("GET", f"/user/{username}", headers=headers)
        res = conn.getresponse()
        data = res.read().decode("utf-8")
        conn.close()

        json_data = json.loads(data)
        return json_data.get("data", {}).get("user", {}).get("signature")

    except Exception as e:
        print(f"Error fetching TikTok bio: {e}")
        return None