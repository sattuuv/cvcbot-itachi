import sys
import os
import datetime
import json
import time

# Import Firebase Admin SDK components
import firebase_admin
from firebase_admin import credentials, firestore

# Add the project root to the Python path to find your services
# This assumes your 'services' directory is one level above the 'cron_jobs' directory
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Import your custom service functions
from utils.video_utils import (
    get_youtube_video_views,
    extract_youtube_video_id,
    get_instagram_reel_info,
    get_tiktok_video_info,
    get_x_video_info
)

def initialize_firebase():
    """
    Initializes the Firebase Admin SDK using credentials from environment variables.
    This is the recommended approach for CI/CD environments like GitHub Actions.
    """
    try:
        # Get the JSON credential string from the environment variable
        creds_json_str = os.getenv('FIREBASE_CREDENTIALS')
        if not creds_json_str:
            raise ValueError("The FIREBASE_CREDENTIALS environment variable is not set.")

        # Parse the JSON string into a Python dictionary
        creds_dict = json.loads(creds_json_str)

        # Initialize the Firebase app with the credentials
        cred = credentials.Certificate(creds_dict)
        firebase_admin.initialize_app(cred)
        print("✅ Firebase initialized successfully.")
        
    except Exception as e:
        print(f"❌ Error initializing Firebase: {e}")
        # Re-raise the exception to stop the script
        raise

def update_all_clip_views():
    """
    Fetches and updates the view count for all clips across all platforms in active campaigns.
    """
    print("🚀 Starting clip view update job for all platforms...")
    
    # Get the Firestore client
    db = firestore.client()
    
    # Get API Keys from environment variables
    youtube_api_key = os.getenv('YOUTUBE_API_KEY')
    if not youtube_api_key:
        raise ValueError("The YOUTUBE_API_KEY environment variable is not set.")

    # Fetch all active campaigns
    server_refs = db.collection('servers').stream()

    for server in server_refs:
        server_id = server.id
        print(f"Processing server: {server_id}")
        
        # Get all campaigns for this server
        campaigns_ref = (db.collection('servers')
                        .document(server_id)
                        .collection('campaigns')
                        .where('settings.is_active', '==', True)
                        .stream())

        for campaign in campaigns_ref:
            campaign_id = campaign.id
            campaign_data = campaign.to_dict()
            rpm = campaign_data.get('settings', {}).get('rpm', 0)
            print(f"Processing campaign: {campaign_id}")
            
            clips_ref = (db.collection('servers')
                        .document(server_id)
                        .collection('campaigns')
                        .document(campaign_id)
                        .collection('clips'))

            # Process all clips
            clips = clips_ref.stream()
            for clip in clips:
                clip_data = clip.to_dict()
                clip_id = clip.id
                clip_url = clip_data.get('clip_url')
                platform = clip_data.get('platform')
                user_id = clip_data.get('user_id')
                current_views = clip_data.get('views', 0)

                if not clip_url or not platform:
                    continue

                print(f"Processing {platform} clip: {clip_id}")
                views = None

                # Get views based on platform
                if platform == 'youtube':
                    video_id = extract_youtube_video_id(clip_url)
                    if video_id:
                        views = get_youtube_video_views(video_id, youtube_api_key)
                
                elif platform == 'instagram':
                    info = get_instagram_reel_info(clip_url)
                    if info:
                        views = info.get('views', 0)
                
                elif platform == 'tiktok':
                    info = get_tiktok_video_info(clip_url)
                    if info:
                        views = info.get('views', 0)
                
                elif platform == 'x':
                    info = get_x_video_info(clip_url)
                    if info:
                        views = info.get('views', 0)

                if views is not None:
                    # Calculate new earnings
                    view_difference = views - current_views
                    new_earnings = (view_difference / 1000) * rpm if rpm else 0

                    update_payload = {
                        'views': views,
                        'views_last_updated': firestore.SERVER_TIMESTAMP
                    }
                    
                    # Update the campaign's clip document
                    clips_ref.document(clip_id).update(update_payload)
                    print(f"  - Updated views for {platform} clip {clip_id} to {views}")

                    # Update user campaign stats if views increased
                    if view_difference > 0 and user_id:
                        user_campaign_ref = (
                            db.collection('users')
                            .document(str(user_id))
                            .collection('registered_servers')
                            .document(server_id)
                            .collection('campaigns')
                            .document(campaign_id)
                        )

                        # Update user stats
                        user_campaign_ref.update({
                            'stats.total_views': firestore.Increment(view_difference),
                            'stats.earnings': firestore.Increment(new_earnings)
                        })
                        print(f"  - Updated user stats for {user_id}")

                        # Update campaign-level stats
                        campaign_ref = (db.collection('servers')
                                      .document(server_id)
                                      .collection('campaigns')
                                      .document(campaign_id))
                        
                        campaign_ref.update({
                            'stats.total_views': firestore.Increment(view_difference)
                        })

                # Add delay between processing clips
                time.sleep(60)  # 1-minute delay

if __name__ == "__main__":
    try:
        initialize_firebase()
        update_all_clip_views()
        print("✅ All platforms view update job finished successfully.")
    except Exception as e:
        print(f"❌ An error occurred during the job: {e}")
        # Exit with a non-zero status code to make the GitHub Action fail
        sys.exit(1)