import firebase_admin
import uuid
import asyncio
import discord
from discord.ext import commands
from firebase_admin import credentials, firestore
import datetime
from utils.video_utils import (
    extract_youtube_video_id,
    get_youtube_channel_id_from_video,
    get_youtube_video_info,
    get_youtube_video_views,
    get_instagram_reel_info,
    get_tiktok_video_info,
    get_x_video_info
)
from services.tracking_service import get_views_from_url
from config import FIREBASE_KEY_PATH
from utils.verifications import generate_verification_code
from discord import ui,ButtonStyle
import requests
from urllib.parse import urlparse

# Global variable for the Firestore database client
db = None

def initialize_firebase():
    """
    Initializes the Firebase Admin SDK and the Firestore client.
    This function should be called once when the bot starts up.
    """
    global db
    try:
        # Use a service account to authenticate.
        # The credential file path is loaded from the config.
        cred = credentials.Certificate(FIREBASE_KEY_PATH)
        firebase_admin.initialize_app(cred)
        # Get the Firestore client instance.
        db = firestore.client()
        print("Successfully connected to Firestore.")
    except Exception as e:
        print(f"Error initializing Firebase: {e}")
        # If initialization fails, the bot cannot function with the database.
        raise

# --- Campaign Management Functions ---

def verify_account_code(user_id: str, platform: str) -> (bool, str):
    """
    Verifies if the verification code is present in the user's bio/description
    (supports multiple accounts per platform).
    """
    try:
        user_ref = db.collection("users").document(user_id)
        user_doc = user_ref.get()

        if not user_doc.exists:
            return False, "❌ You need to register first."

        global_data = user_doc.to_dict() or {}
        social_accounts = global_data.get("social_accounts", {})

        platform_accounts = social_accounts.get(platform.lower(), [])
        if not platform_accounts:
            return False, f"❌ No {platform} account linked."

        verified_handle = None
        verified = False

        # --- Platform-specific verification ---
        try:
            if platform.lower() == "youtube":
                from utils.verifications import get_youtube_channel_description
                for account in platform_accounts:
                    if account.get("status") == "verified":
                        continue
                    description = get_youtube_channel_description(account.get("channel_id"))
                    if description and account.get("verification_code") in description:
                        account["status"] = "verified"
                        account["verified_at"] = datetime.datetime.now(datetime.timezone.utc)
                        verified_handle = account.get("handle")
                        verified = True
                        break

            elif platform.lower() == "instagram":
                from utils.verifications import get_instagram_bio
                for account in platform_accounts:
                    if account.get("status") == "verified":
                        continue
                    description = get_instagram_bio(account.get("handle"))
                    if description and account.get("verification_code") in description:
                        account["status"] = "verified"
                        account["verified_at"] = datetime.datetime.now(datetime.timezone.utc)
                        verified_handle = account.get("handle")
                        verified = True
                        break

            elif platform.lower() == "tiktok":
                from utils.verifications import get_tiktok_bio
                for account in platform_accounts:
                    if account.get("status") == "verified":
                        continue
                    description = get_tiktok_bio(account.get("handle"))
                    if description and account.get("verification_code") in description:
                        account["status"] = "verified"
                        account["verified_at"] = datetime.datetime.now(datetime.timezone.utc)
                        verified_handle = account.get("handle")
                        verified = True
                        break

            elif platform.lower() == "x":
                from utils.verifications import get_x_bio
                for account in platform_accounts:
                    if account.get("status") == "verified":
                        continue
                    description = get_x_bio(account.get("handle"))
                    if description and account.get("verification_code") in description:
                        account["status"] = "verified"
                        account["verified_at"] = datetime.datetime.now(datetime.timezone.utc)
                        verified_handle = account.get("handle")
                        verified = True
                        break

            else:
                return False, f"❌ Verification not supported for {platform} yet."

        except Exception as e:
            return False, f"❌ Error fetching {platform} bio: {str(e)}"

        if verified:
            # Update Firestore with the verified account
            user_ref.update({"social_accounts": social_accounts})
            # Escape underscores to prevent italics in Discord
            handle_display = f"`{verified_handle}`" if verified_handle else platform
            return True, f"✅ Your {platform.capitalize()} account {handle_display} has been verified."
        else:
            return False, f"❌ Could not verify any {platform} account. Make sure the verification code is in the bio/description."

    except Exception as e:
        return False, f"❌ Unexpected error during verification: {str(e)}"

def setup_channels(guild_id: str, channels: dict) -> (bool, str):
    """
    Sets up or updates channel configuration for a guild.
    
    Path: servers/{guild_id}
    
    Args:
        guild_id (str): The Discord server ID
        channels (dict): Dictionary containing channel IDs for various purposes
    """
    try:
        server_ref = db.collection("servers").document(str(guild_id))
        
        # Update or create the channels configuration
        server_ref.set({
            "channels": channels,
            "updated_at": firestore.SERVER_TIMESTAMP
        }, merge=True)  # Use merge to preserve other fields
        
        return True, "Channel configuration updated successfully"
    except Exception as e:
        return False, f"Error setting up channels: {str(e)}"

def setup_campaign(guild_id: str, settings: dict) -> (bool, str):
    """
    Sets up or updates a campaign under a guild.
    
    Path: servers/{guild_id}/campaigns/{campaign_id}
    """
    try:

        # Reference to campaigns subcollection
        campaign_ref = (
            db.collection("servers")
            .document(str(guild_id))
            .collection("campaigns")
            .document()   # 🔥 auto-generates ID
        )

        campaign_id = campaign_ref.id  # get the auto-generated ID
        target_views = settings["budget"] / float(settings["rpm"]) * 1000 if settings["rpm"] else 0

        # Build campaign data
        campaign_data = {
            "settings": {
                "campaign_name": settings["campaign_name"],
                "rpm": float(settings["rpm"]),
                "requires_approval": settings["requires_approval"],
                "budget": float(settings["budget"]),
                "start_date": firestore.SERVER_TIMESTAMP,
                "platforms": settings["platforms"],
                "min_views": int(settings["min_views"]),
                "target_views": int(target_views),
                "is_active": True
            },
            "stats": {
                "total_clips": 0,
                "total_views": 0,
            },
            "created_at": firestore.SERVER_TIMESTAMP,
            "updated_at": firestore.SERVER_TIMESTAMP
        }

        # Save document
        campaign_ref.set(campaign_data)

        return True, f"Campaign {settings['campaign_name']} created with ID {campaign_id}"
    
    except Exception as e:
        print(f"Error setting up campaign: {str(e)}")
        return False, f"Error setting up campaign: {str(e)}"

def get_campaign_settings(guild_id: str) -> dict:
    """
    Retrieves campaign settings for a Discord server.
    
    Args:
        guild_id (str): The Discord server ID
        
    Returns:
        dict: Campaign settings or None if not found
    """
    try:
        campaign_ref = db.collection('campaigns').document(str(guild_id))
        campaign_doc = campaign_ref.get()
        
        if campaign_doc.exists:
            return campaign_doc.to_dict()
        return None
    except Exception as e:
        print(f"Error getting campaign settings: {str(e)}")
        return None

# --- User Management Functions ---

class VerifyButton(ui.View):
    def __init__(self, guild_id: str, user_id: int, platform: str):
        # ⏳ Set a timeout (e.g., 2 minutes) so button disappears if unused
        super().__init__(timeout=180)
        self.guild_id = guild_id
        self.user_id = user_id
        self.platform = platform

    @ui.button(label="Verify", style=ButtonStyle.green)
    async def verify_button(self, interaction: discord.Interaction, button: ui.Button):
        # ✅ Defer immediately so Discord doesn’t throw “interaction failed”
        await interaction.response.defer(ephemeral=True, thinking=True)

        # Run your verification logic (API call, etc.)
        success, msg = verify_account_code(str(self.user_id), self.platform)

        # Send result after API finishes
        if success:
            await interaction.followup.send(f"✅ Verified: {msg}", ephemeral=True)
        else:
            await interaction.followup.send(f"❌ Verification failed: {msg}", ephemeral=True)
        

def add_social_account(guild_id: str, user_id: int, platform: str, handle: str) -> (bool, str):
    try:
        user_ref = db.collection("users").document(str(user_id))
        user_doc = user_ref.get()

        if not user_doc.exists:
            user_ref.set({
                "username": str(user_id),
                "status": "verified",
                "social_accounts": {},
                "created_at": firestore.SERVER_TIMESTAMP
            })
            global_data = {}
        else:
            global_data = user_doc.to_dict()

        social_accounts = global_data.get("social_accounts", {})

        if platform not in social_accounts:
            social_accounts[platform] = []

        # Check if handle already exists
        for account in social_accounts[platform]:
            if account.get("handle") == handle:
                if account.get("status") == "pending":
                    # If account exists but unverified, return the existing verification code
                    return True, f"This {platform.capitalize()} account is already registered but not verified. Use this verification code: `{account['verification_code']}`"
                else:
                    return False, f"This {platform.capitalize()} account `{handle}` is already verified and linked to your profile."

        verification_code = generate_verification_code()

        # Get campaign settings - Fixed this section
        campaign_refs = (
            db.collection("servers")
            .document(str(guild_id))
            .collection("campaigns")
            .stream()
        )

        # Use datetime.utcnow() for nested timestamps
        account_data = {
            "handle": handle,
            "status": "pending",
            "admin_status": "pending",
            "verification_code": verification_code,
            "added_at": datetime.datetime.now(datetime.timezone.utc)
        }

        if platform.lower() == "youtube":
            from services.tracking_service import get_youtube_channel_id_from_handle
            channel_id = get_youtube_channel_id_from_handle(handle)
            if not channel_id:
                return False, f"Could not find a YouTube channel with the handle `{handle}`."
            account_data["channel_id"] = channel_id

        social_accounts[platform].append(account_data)

        user_ref.update({
            "social_accounts": social_accounts,
        })

        return True, (
            f"Your {platform.capitalize()} account `{handle}` has been added and is pending verification.\n\n"
            f"Please add the following code to your bio/description to verify ownership:\n"
            f"**Verification Code: `{verification_code}`**"
        )

    except Exception as e:
        print(f"Error adding social account: {str(e)}")
        return False, f"An error occurred while adding the account: {str(e)}"

def register_user(user_id: int, username: str, guild_id: int, guild_name: str):
    try:
        user_id = str(user_id)
        guild_id = str(guild_id)

        # Reference to global user profile
        user_ref = db.collection("users").document(user_id)
        user_doc = user_ref.get()

        # Check if user exists and get their status
        if user_doc.exists:
            user_data = user_doc.to_dict()
            current_status = user_data.get("status", "unknown")
            
            # Check if already registered in this server
            server_ref = user_ref.collection("registered_servers").document(guild_id)
            server_doc = server_ref.get()
            
            if server_doc.exists:
                if current_status == "verified":
                    return False, f"✅ You are already verified and registered in {guild_name}!"
                elif current_status == "pending":
                    return False, f"🕒 Your registration in {guild_name} is still pending admin approval."
                else:
                    return False, f"❌ Your previous registration was rejected. Please contact an admin."
            
            # Update username if it changed
            if user_data.get("username") != username:
                user_ref.update({"username": username})
        else:
            # Create new user profile
            user_ref.set({
                "username": username,
                "status": "verified",
                "social_accounts": {},
                "created_at": firestore.SERVER_TIMESTAMP
            })

        # Create server entry
        server_ref = user_ref.collection("registered_servers").document(guild_id)
        server_ref.set({
            "server_name": guild_name,
            "joined_at": firestore.SERVER_TIMESTAMP
        })

        return True, f"✅ Your registration request for {guild_name} is successful."

    except Exception as e:
        print(f"Error registering user: {str(e)}")
        return False, f"❌ Error during registration: {str(e)}"

def get_registered_users():
    """
    Retrieves all globally registered users whose status is 'verified'.

    Returns:
        list: A list of dictionaries containing user information.
    """
    try:
        users_ref = db.collection('users').where("status", "==", "verified")
        users = []

        for doc in users_ref.stream():
            user_data = doc.to_dict()
            user_data['id'] = doc.id  # Discord ID as string
            users.append(user_data)

        return users

    except Exception as e:
        print(f"Error fetching verified users: {e}")
        return []
    
def get_pending_users():
    """
    Retrieves all globally registered users whose status is 'pending'.

    Returns:
        list: A list of dictionaries containing user information.
    """
    try:
        users_ref = db.collection('users').where("status", "==", "pending")
        users = []

        for doc in users_ref.stream():
            user_data = doc.to_dict()
            user_data['id'] = doc.id  # Discord ID as string
            users.append(user_data)

        return users

    except Exception as e:
        print(f"Error fetching verified users: {e}")
        return []
    
def remove_social_account(guild_id: str, user_id: int, platform: str) -> (bool, str):
    """
    Removes a social media account from a user's profile.
    
    Args:
        guild_id (str): The Discord server ID.
        user_id (int): The Discord user ID.
        platform (str): The social media platform to remove.
        
    Returns:
        tuple: (success: bool, message: str)
    """
    try:
        # Ensure platform is a string, in case it's passed as a list
        if isinstance(platform, list):
            if platform:
                platform = platform[0]  # Take the first element if it's a list
            else:
                return False, "Platform not specified."

        platform = str(platform).lower()

        campaign_ref = db.collection('campaigns').document(str(guild_id))
        user_ref = campaign_ref.collection('users').document(str(user_id))
        user_doc = user_ref.get()

        if not user_doc.exists:
            return False, "User not found."

        user_data = user_doc.to_dict()
        social_accounts = user_data.get('social_accounts', {})

        # Match add_social_account: social_accounts is a dict with platform names as keys
        if platform not in social_accounts:
            return False, f"No {platform} account found to remove."

        # Remove the platform key
        del social_accounts[platform]

        user_ref.update({
            'social_accounts': social_accounts
        })

        return True, f"{platform.capitalize()} account successfully removed."

    except Exception as e:
        print(f"Error removing social account: {str(e)}")
        return False, f"Error removing social account: {str(e)}"


# --- Clip and Stats Functions ---

def submit_clip(user_id: int, server_id: int, campaign_id: str, clip_url: str, platform: str) -> (bool, str, dict):
    try:
        platform = platform.lower()
        if platform == 'youtube':
            return submit_youtube_clip(user_id, server_id, campaign_id, clip_url)
        elif platform == 'instagram':
            return submit_instagram_clip(user_id, server_id, campaign_id, clip_url)
        elif platform == 'tiktok':
            return submit_tiktok_clip(user_id, server_id, campaign_id, clip_url)
        elif platform == 'x':
            return submit_x_clip(user_id, server_id, campaign_id, clip_url)
        else:
            return False, f"Unsupported platform: {platform}", {}
    except Exception as e:
        print(f"Error submitting clip: {str(e)}")
        return False, f"Error submitting clip: {str(e)}", {}

def submit_youtube_clip(user_id: int, server_id: str, campaign_id: str, clip_url: str) -> (bool, str, dict):
    try:
        user_id = str(user_id)
        server_id = str(server_id)

        # Campaign reference
        campaign_ref = (
            db.collection("servers")
              .document(server_id)
              .collection("campaigns")
              .document(campaign_id)
        )

        campaign_doc = campaign_ref.get()
        if not campaign_doc.exists:
            return False, "This campaign does not exist.", {}
        
        campaign_data = campaign_doc.to_dict()
        is_active = campaign_data.get("settings", {}).get("is_active", False)
        rpm = campaign_data.get("settings", {}).get("rpm", 0)
        requires_approval = campaign_data.get("settings", {}).get("requires_approval", False)

        if not is_active:
            return False, "This campaign is not active.", {}
            
        # Check if user's account requires admin approval
        user_ref = db.collection("users").document(user_id)
        user_doc = user_ref.get()
        if requires_approval:
            user_data = user_doc.to_dict()
            social_accounts = user_data.get("social_accounts", {})
            youtube_accounts = social_accounts.get("youtube", [])
            if not any(acc.get("admin_status") == "verified" for acc in youtube_accounts):
                return False, "Your YouTube account needs admin approval before submitting clips to this campaign.", {}

        # Check allowed platforms
        allowed_platforms = campaign_data.get("settings", {}).get("platforms", [])
        if "youtube" not in allowed_platforms:
            return False, "YouTube is not allowed in this campaign.", {}

        # Get user profile (global)
        user_ref = db.collection("users").document(user_id)
        user_doc = user_ref.get()
        if not user_doc.exists:
            return False, "User profile does not exist.", {}

        # Check verified YouTube accounts
        user_data = user_doc.to_dict()
        social_accounts = user_data.get("social_accounts", {})
        youtube_accounts = social_accounts.get("youtube", [])

        # Filter for verified accounts
        verified_youtube_accounts = [acc for acc in youtube_accounts if acc.get("status") == "verified"]
        if not verified_youtube_accounts:
            return False, "You need at least one verified YouTube account to submit videos.", {}

        # Validate video info
        video_id = extract_youtube_video_id(clip_url)
        if not video_id:
            return False, "Invalid YouTube video URL.", {}

        video_info = get_youtube_video_info(video_id)
        if not video_info:
            return False, "Could not retrieve YouTube video information.", {}

        video_channel_id = video_info.get("channel_id")
        if not video_channel_id:
            return False, "Could not retrieve YouTube channel ID for the video.", {}

        # Verify ownership against all verified accounts
        if not any(acc.get("channel_id") == video_channel_id for acc in verified_youtube_accounts):
            return False, "The video must be from one of your verified YouTube channels.", {}

        clip_title = video_info.get("title", "Untitled Video")
        channel_title = video_info.get("channel_title", "Unknown Channel")
        initial_views = get_youtube_video_views(video_id)
        earnings = (initial_views / 1000) * rpm if rpm else 0.0
        video_id = clip_url.split("/")[-1].split("?")[0]
        
        # Check for duplicate clip in this campaign
        existing_clip = (
            campaign_ref.collection("clips")
            .where("video_id", "==", video_id)
            .limit(1)
            .stream()
        )

        if any(existing_clip):
            return False, "❌ This reel has already been submitted to this campaign.", {}

        # Generate unique clip_id
        clip_id = db.collection("dummy").document().id

        # Clip data
        clip_data = {
            "user_id": user_id,
            "server_id": server_id,
            "campaign_id": campaign_id,
            "clip_url": clip_url,
            "video_id": video_id,
            "platform": "youtube",
            "submitted_at": firestore.SERVER_TIMESTAMP,
            "views": initial_views,
            "views_last_updated": firestore.SERVER_TIMESTAMP,
            "clip_id": clip_id,
            "title": clip_title,
            "channel_title": channel_title
        }

        # Store clip under server → campaign → clips
        campaign_ref.collection("clips").document(clip_id).set(clip_data)

        # Update user stats under users → registered_servers → campaigns
        user_campaign_ref = (
            user_ref
            .collection("registered_servers")
            .document(server_id)
            .collection("campaigns")
            .document(campaign_id)
        )

        user_campaign_ref.set({
            "campaign_name": campaign_data.get("settings", {}).get("campaign_name", "Unnamed Campaign"),
            "last_updated": firestore.SERVER_TIMESTAMP
        }, merge=True)

        # Increment stats
        user_campaign_ref.update({
            "stats.total_clips": firestore.Increment(1),
            "stats.total_views": firestore.Increment(initial_views),
            "stats.earnings": firestore.Increment(earnings)
        })
        
        # Increment campaign-level stats
        campaign_ref.update({
            "stats.total_clips": firestore.Increment(1),
            "stats.total_views": firestore.Increment(initial_views),
        })

        # Re-fetch updated campaign stats
        updated_campaign_doc = campaign_ref.get()
        updated_campaign_data = updated_campaign_doc.to_dict()
        total_views = updated_campaign_data.get("stats", {}).get("total_views", 0)
        target_views = updated_campaign_data.get("settings", {}).get("target_views", 0)

        if target_views and total_views >= target_views:
            campaign_ref.update({
                "settings.is_active": False,
                "ended_at": firestore.SERVER_TIMESTAMP,
                "ended_by": "SYSTEM",
                "end_reason": "Target views reached"
            })
            return True, "✅ Clip submitted successfully. Campaign has ended as target views were reached.", {
                "campaign_ended": True,
                "campaign_name": campaign_data.get("settings", {}).get("campaign_name", "Unnamed Campaign"),
                "campaign_id": campaign_id,
                "target_views": target_views
            }

        return True, "✅ Clip submitted successfully.", {"campaign_ended": False}
    
    except Exception as e:
        print(f"Error submitting YouTube clip: {str(e)}")
        return False, f"❌ Error submitting YouTube clip: {str(e)}", {}

def submit_instagram_clip(user_id: int, server_id: str, campaign_id: str, clip_url: str) -> (bool, str, dict):
    try:
        user_id = str(user_id)
        server_id = str(server_id)

        # Campaign reference
        campaign_ref = (
            db.collection("servers")
              .document(server_id)
              .collection("campaigns")
              .document(campaign_id)
        )

        # Verify campaign exists and is active
        campaign_doc = campaign_ref.get()
        if not campaign_doc.exists:
            return False, "This campaign does not exist.", {}
        
        campaign_data = campaign_doc.to_dict()
        is_active = campaign_data.get("settings", {}).get("is_active", False)
        rpm = campaign_data.get("settings", {}).get("rpm", 0)
        requires_approval = campaign_data.get("settings", {}).get("requires_approval", False)

        if not is_active:
            return False, "This campaign is not active.", {}
            
        # Check if user's account requires admin approval
        user_ref = db.collection("users").document(user_id)
        user_doc = user_ref.get()
        if requires_approval:
            user_data = user_doc.to_dict()
            social_accounts = user_data.get("social_accounts", {})
            instagram_accounts = social_accounts.get("instagram", [])
            if not any(acc.get("admin_status") == "verified" for acc in instagram_accounts):
                return False, "Your Instagram account needs admin approval before submitting clips to this campaign.", {}

        # Validate platform is allowed
        allowed_platforms = campaign_data.get("settings", {}).get("platforms", [])
        if "instagram" not in allowed_platforms:
            return False, "Instagram is not allowed in this campaign.", {}

        # Get user global profile
        user_ref = db.collection("users").document(user_id)
        user_doc = user_ref.get()
        if not user_doc.exists:
            return False, "User profile does not exist.", {}

        user_data = user_doc.to_dict()
        social_accounts = user_data.get("social_accounts", {})

        # Get all Instagram accounts (list)
        instagram_accounts = social_accounts.get("instagram", [])

        # Filter for verified accounts
        verified_instagram_accounts = [acc for acc in instagram_accounts if acc.get("status") == "verified"]
        if not verified_instagram_accounts:
            return False, "You need at least one verified Instagram account to submit reels.", {}

        # Extract reel info
        from utils.video_utils import extract_instagram_reel_id, get_instagram_reel_info
        reel_id = extract_instagram_reel_id(clip_url)
        if not reel_id:
            return False, "Invalid Instagram reel URL format.", {}

        reel_info = get_instagram_reel_info(clip_url)
        if not reel_info:
            return False, "Could not fetch Instagram reel information.", {}

        initial_views = reel_info.get("views", 0)
        reel_username = reel_info.get("username", "Unknown User").replace("@", "")
        title = reel_info.get("title", "Untitled Reel")
        earnings = (initial_views / 1000) * rpm if rpm else 0.0
        video_id = clip_url.strip("/").split("/")[-1].split("?")[0]

        # Verify ownership: check if reel username matches any verified account
        matching_account = None
        for acc in verified_instagram_accounts:
            registered_handle = acc.get("handle", "").replace("@", "")
            if registered_handle.lower() == reel_username.lower():
                matching_account = acc
                break

        if not matching_account:
            verified_handles = ", ".join([acc.get("handle", "") for acc in verified_instagram_accounts])
            return False, f"The reel must be from one of your verified Instagram accounts: {verified_handles}", {}
        
        # Check for duplicate clip in this campaign
        existing_clip = (
            campaign_ref.collection("clips")
            .where("video_id", "==", video_id)
            .limit(1)
            .stream()
        )

        if any(existing_clip):
            return False, "❌ This reel has already been submitted to this campaign.", {}

        # Generate unique clip_id
        clip_id = db.collection("dummy").document().id

        clip_data = {
            "user_id": user_id,
            "server_id": server_id,
            "campaign_id": campaign_id,
            "clip_url": clip_url,
            "video_id": video_id,
            "platform": "instagram",
            "submitted_at": firestore.SERVER_TIMESTAMP,
            "title": title,
            "views": initial_views,
            "views_last_updated": firestore.SERVER_TIMESTAMP,
            "username": reel_username,
            "clip_id": clip_id
        }

        # Store clip under server → campaign → clips
        campaign_ref.collection("clips").document(clip_id).set(clip_data)

        # Update user stats under users → registered_servers → campaigns
        user_campaign_ref = (
            user_ref
            .collection("registered_servers")
            .document(server_id)
            .collection("campaigns")
            .document(campaign_id)
        )

        user_campaign_ref.set({
            "campaign_name": campaign_data.get("settings", {}).get("campaign_name", "Unnamed Campaign"),
            "last_updated": firestore.SERVER_TIMESTAMP
        }, merge=True)

        # Increment stats
        user_campaign_ref.update({
            "stats.total_clips": firestore.Increment(1),
            "stats.total_views": firestore.Increment(initial_views),
            "stats.earnings": firestore.Increment(earnings)
        })
        
        # Increment campaign-level stats
        campaign_ref.update({
            "stats.total_clips": firestore.Increment(1),
            "stats.total_views": firestore.Increment(initial_views),
        })

        # Re-fetch updated campaign stats
        updated_campaign_doc = campaign_ref.get()
        updated_campaign_data = updated_campaign_doc.to_dict()
        total_views = updated_campaign_data.get("stats", {}).get("total_views", 0)
        target_views = updated_campaign_data.get("settings", {}).get("target_views", 0)
        
        if target_views and total_views >= target_views:
            campaign_ref.update({
                "settings.is_active": False,
                "ended_at": firestore.SERVER_TIMESTAMP,
                "ended_by": "SYSTEM",
                "end_reason": "Target views reached"
            })
            return True, "✅ Clip submitted successfully. Campaign has ended as target views were reached.", {
                "campaign_ended": True,
                "campaign_name": campaign_data.get("settings", {}).get("campaign_name", "Unnamed Campaign"),
                "campaign_id": campaign_id,
                "target_views": target_views,
            }

        return True, "✅ Clip submitted successfully.", {"campaign_ended": False}

    except Exception as e:
        print(f"Error submitting Instagram clip: {str(e)}")
        return False, f"❌ Error submitting Instagram clip: {str(e)}", {}

def submit_tiktok_clip(user_id: int, server_id: str, campaign_id: str, clip_url: str) -> (bool, str, dict):
    try:
        user_id = str(user_id)
        server_id = str(server_id)

        # Campaign reference
        campaign_ref = (
            db.collection("servers")
              .document(server_id)
              .collection("campaigns")
              .document(campaign_id)
        )

        # Verify campaign exists and is active
        campaign_doc = campaign_ref.get()
        if not campaign_doc.exists:
            return False, "This campaign does not exist.", {}
        
        campaign_data = campaign_doc.to_dict()
        is_active = campaign_data.get("settings", {}).get("is_active", False)
        rpm = campaign_data.get("settings", {}).get("rpm", 0)
        requires_approval = campaign_data.get("settings", {}).get("requires_approval", False)

        if not is_active:
            return False, "This campaign is not active.", {}
            
        # Check if user's account requires admin approval
        user_ref = db.collection("users").document(user_id)
        user_doc = user_ref.get()
        if requires_approval:
            user_data = user_doc.to_dict()
            social_accounts = user_data.get("social_accounts", {})
            tiktok_accounts = social_accounts.get("tiktok", [])
            if not any(acc.get("admin_status") == "verified" for acc in tiktok_accounts):
                return False, "Your TikTok account needs admin approval before submitting clips to this campaign.", {}

        # Validate platform is allowed
        allowed_platforms = campaign_data.get("settings", {}).get("platforms", [])
        if "tiktok" not in allowed_platforms:
            return False, "TikTok is not allowed in this campaign.", {}

        # Get user global profile
        user_ref = db.collection("users").document(user_id)
        user_doc = user_ref.get()
        if not user_doc.exists:
            return False, "User profile does not exist.", {}

        user_data = user_doc.to_dict()
        social_accounts = user_data.get("social_accounts", {})

        # Get all TikTok accounts (list)
        tiktok_accounts = social_accounts.get("tiktok", [])

        # Filter for verified accounts
        verified_tiktok_accounts = [acc for acc in tiktok_accounts if acc.get("status") == "verified"]
        if not verified_tiktok_accounts:
            return False, "You need at least one verified TikTok account to submit clips.", {}
        
        parsed = urlparse(clip_url)
        if "vm.tiktok.com" in parsed.netloc or "vt.tiktok.com" in parsed.netloc:
            response = requests.get(clip_url, allow_redirects=True, timeout=10)
            clip_url = response.url  # Final resolved URL

        # Fetch TikTok video info
        from utils.video_utils import get_tiktok_video_info
        video_info = get_tiktok_video_info(clip_url)
        if not video_info:
            return False, "Could not fetch TikTok video information.", {}

        initial_views = video_info.get("views", 0)
        video_username = video_info.get("username", "Unknown User").replace("@", "")
        title = video_info.get("title", "Untitled Video")
        earnings = (initial_views / 1000) * rpm if rpm else 0.0
        video_id = clip_url.split("/")[-1].split("?")[0]

        # Verify ownership: check if video username matches any verified account
        matching_account = None
        for acc in verified_tiktok_accounts:
            registered_handle = acc.get("handle", "").replace("@", "")
            if registered_handle.lower() == video_username.lower():
                matching_account = acc
                break

        if not matching_account:
            verified_handles = ", ".join([acc.get("handle", "") for acc in verified_tiktok_accounts])
            return False, f"The video must be from one of your verified TikTok accounts: {verified_handles}", {}
        
        # Check for duplicate clip in this campaign
        existing_clip = (
            campaign_ref.collection("clips")
            .where("video_id", "==", video_id)
            .limit(1)
            .stream()
        )

        if any(existing_clip):
            return False, "❌ This reel has already been submitted to this campaign.", {}

        # Generate unique clip_id
        clip_id = db.collection("dummy").document().id

        clip_data = {
            "user_id": user_id,
            "server_id": server_id,
            "campaign_id": campaign_id,
            "clip_url": clip_url,
            "video_id": video_id,
            "platform": "tiktok",
            "submitted_at": firestore.SERVER_TIMESTAMP,
            "title": title,
            "views": initial_views,
            "views_last_updated": firestore.SERVER_TIMESTAMP,
            "username": video_username,
            "clip_id": clip_id
        }

        # Store clip under server → campaign → clips
        campaign_ref.collection("clips").document(clip_id).set(clip_data)

        # Update user stats under users → registered_servers → campaigns
        user_campaign_ref = (
            user_ref
            .collection("registered_servers")
            .document(server_id)
            .collection("campaigns")
            .document(campaign_id)
        )

        user_campaign_ref.set({
            "campaign_name": campaign_data.get("settings", {}).get("campaign_name", "Unnamed Campaign"),
            "last_updated": firestore.SERVER_TIMESTAMP
        }, merge=True)

        # Increment stats
        user_campaign_ref.update({
            "stats.total_clips": firestore.Increment(1),
            "stats.total_views": firestore.Increment(initial_views),
            "stats.earnings": firestore.Increment(earnings)
        })
        
        # Increment campaign-level stats
        campaign_ref.update({
            "stats.total_clips": firestore.Increment(1),
            "stats.total_views": firestore.Increment(initial_views),
        })

        # Re-fetch updated campaign stats
        updated_campaign_doc = campaign_ref.get()
        updated_campaign_data = updated_campaign_doc.to_dict()
        total_views = updated_campaign_data.get("stats", {}).get("total_views", 0)
        target_views = updated_campaign_data.get("settings", {}).get("target_views", 0)
        
        if target_views and total_views >= target_views:
            campaign_ref.update({
                "settings.is_active": False,
                "ended_at": firestore.SERVER_TIMESTAMP,
                "ended_by": "SYSTEM",
                "end_reason": "Target views reached"
            })
            return True, "✅ Clip submitted successfully. Campaign has ended as target views were reached.", {
                "campaign_ended": True,
                "campaign_name": campaign_data.get("settings", {}).get("campaign_name", "Unnamed Campaign"),
                "campaign_id": campaign_id,
                "target_views": target_views,
            }

        return True, "✅ Clip submitted successfully.", {"campaign_ended": False}

    except Exception as e:
        print(f"Error submitting TikTok video: {str(e)}")
        return False, f"❌ Error submitting TikTok video: {str(e)}", {}
    
def submit_x_clip(user_id: int, server_id: str, campaign_id: str, clip_url: str) -> (bool, str, dict):
    try:
        user_id = str(user_id)
        server_id = str(server_id)

        # Campaign reference
        campaign_ref = (
            db.collection("servers")
              .document(server_id)
              .collection("campaigns")
              .document(campaign_id)
        )

        # Verify campaign exists and is active
        campaign_doc = campaign_ref.get()
        if not campaign_doc.exists:
            return False, "This campaign does not exist.", {}
        
        campaign_data = campaign_doc.to_dict()
        is_active = campaign_data.get("settings", {}).get("is_active", False)
        rpm = campaign_data.get("settings", {}).get("rpm", 0)
        requires_approval = campaign_data.get("settings", {}).get("requires_approval", False)

        if not is_active:
            return False, "This campaign is not active.", {}
            
        # Check if user's account requires admin approval
        user_ref = db.collection("users").document(user_id)
        user_doc = user_ref.get()
        if requires_approval:
            user_data = user_doc.to_dict()
            social_accounts = user_data.get("social_accounts", {})
            x_accounts = social_accounts.get("x", [])
            if not any(acc.get("admin_status") == "verified" for acc in x_accounts):
                return False, "Your X account needs admin approval before submitting clips to this campaign.", {}

        # Validate platform is allowed
        allowed_platforms = campaign_data.get("settings", {}).get("platforms", [])
        if "x" not in allowed_platforms:
            return False, "X is not allowed in this campaign.", {}

       # Get user global profile
        user_ref = db.collection("users").document(user_id)
        user_doc = user_ref.get()
        if not user_doc.exists:
            return False, "User profile does not exist.", {}

        user_data = user_doc.to_dict()
        social_accounts = user_data.get("social_accounts", {})

        # Get all X accounts (list)
        x_accounts = social_accounts.get("x", [])

        # Filter for verified accounts
        verified_x_accounts = [acc for acc in x_accounts if acc.get("status") == "verified"]
        if not verified_x_accounts:
            return False, "You need at least one verified X account to submit clips.", {}

        # Fetch X video info
        from utils.video_utils import get_x_video_info
        video_info = get_x_video_info(clip_url)
        if not video_info:
            return False, "Could not fetch X video information.", {}

        initial_views = video_info.get("views", 0)
        video_username = video_info.get("username", "Unknown User").replace("@", "")
        title = video_info.get("title", "Untitled Video")
        earnings = (initial_views / 1000) * rpm

        # Verify ownership: check if video username matches any verified account
        matching_account = None
        for acc in verified_x_accounts:
            registered_handle = acc.get("handle", "").replace("@", "")
            if registered_handle.lower() == video_username.lower():
                matching_account = acc
                break

        if not matching_account:
            verified_handles = ", ".join([acc.get("handle", "") for acc in verified_x_accounts])
            return False, f"The video must be from one of your verified X accounts: {verified_handles}", {}
        
        # Check for duplicate clip in this campaign
        existing_clip = (
            campaign_ref.collection("clips")
            .where("clip_url", "==", clip_url)
            .limit(1)
            .stream()
        )

        if any(existing_clip):
            return False, "❌ This reel has already been submitted to this campaign.", {}

        # Generate unique clip_id
        clip_id = db.collection("dummy").document().id

        clip_data = {
            "user_id": user_id,
            "server_id": server_id,
            "campaign_id": campaign_id,
            "clip_url": clip_url,
            "platform": "x",
            "submitted_at": firestore.SERVER_TIMESTAMP,
            "title": title,
            "views": initial_views,
            "views_last_updated": firestore.SERVER_TIMESTAMP,
            "username": video_username,
            "clip_id": clip_id
        }

        # Store clip under server → campaign → clips
        campaign_ref.collection("clips").document(clip_id).set(clip_data)

        # Update user stats under users → registered_servers → campaigns
        user_campaign_ref = (
            user_ref
            .collection("registered_servers")
            .document(server_id)
            .collection("campaigns")
            .document(campaign_id)
        )

        user_campaign_ref.set({
            "campaign_name": campaign_data.get("settings", {}).get("campaign_name", "Unnamed Campaign"),
            "last_updated": firestore.SERVER_TIMESTAMP
        }, merge=True)

        # Increment stats
        user_campaign_ref.update({
            "stats.total_clips": firestore.Increment(1),
            "stats.total_views": firestore.Increment(initial_views),
            "stats.earnings": firestore.Increment(earnings)
        })
        
        # Increment campaign-level stats
        campaign_ref.update({
            "stats.total_clips": firestore.Increment(1),
            "stats.total_views": firestore.Increment(initial_views),
        })

        # Re-fetch updated campaign stats
        updated_campaign_doc = campaign_ref.get()
        updated_campaign_data = updated_campaign_doc.to_dict()
        total_views = updated_campaign_data.get("stats", {}).get("total_views", 0)
        target_views = updated_campaign_data.get("settings", {}).get("target_views", 0)
        
        if target_views and total_views >= target_views:
            campaign_ref.update({
                "settings.is_active": False,
                "ended_at": firestore.SERVER_TIMESTAMP,
                "ended_by": "SYSTEM",
                "end_reason": "Target views reached"
            })
            return True, "✅ Clip submitted successfully. Campaign has ended as target views were reached.", {
                "campaign_ended": True,
                "campaign_name": campaign_data.get("settings", {}).get("campaign_name", "Unnamed Campaign"),
                "campaign_id": campaign_id,
                "target_views": target_views,
            }

        return True, "✅ Clip submitted successfully.", {"campaign_ended": False}

    except Exception as e:
        print(f"Error submitting X video: {str(e)}")
        return False, f"❌ Error submitting X video: {str(e)}", {}

def get_user_clips(user_id: str, server_id: str, campaign_id: str, platform: str = None) -> list:
    """
    Gets all clips submitted by a user in a specific campaign.

    Args:
        user_id (str): The user's ID
        server_id (str): The Discord server ID
        campaign_id (str): The campaign ID
        platform (str, optional): Filter clips by platform. If None, returns clips from all platforms.
        
    Returns:
        list: List of clips with their data
    """
    try:
        clips = []
        clips_ref = (
            db.collection("servers")
              .document(server_id)
              .collection("campaigns")
              .document(campaign_id)
              .collection("clips")
        )

        query = clips_ref.where("user_id", "==", user_id)
        if platform:
            query = query.where("platform", "==", platform.lower())

        for doc in query.stream():
            clip_data = doc.to_dict()
            clip_data["id"] = doc.id
            clips.append(clip_data)

        return clips

    except Exception as e:
        print(f"Error getting user clips: {str(e)}")
        return []


def remove_clip(user_id: str, server_id: str, campaign_id: str, clip_id: str, platform: str, is_admin: bool = True) -> (bool, str):
    try:
        # Get campaign reference
        campaign_ref = (
            db.collection("servers")
            .document(str(server_id))
            .collection("campaigns")
            .document(campaign_id)
        )

        clips_ref = campaign_ref.collection("clips")

        # --- TikTok Fix ---
        # For TikTok, clip_id is always stored directly (not as URL)
        if platform.lower() == "tiktok":
            # 1. Try exact match on clip_id (Firestore key-style ID)
            clips = clips_ref.where("clip_id", "==", clip_id).limit(1).stream()
            clip_docs = list(clips)

            # 2. If not found, try checking inside clip_url (for numeric TikTok IDs)
            if not clip_docs:
                clips = clips_ref.where("platform", "==", "tiktok").stream()
                clip_docs = [doc for doc in clips if clip_id in doc.to_dict().get("clip_url", "")]
        else:
            # Try different ways to find the clip
            clips = clips_ref.where("clip_id", "==", clip_id).limit(1).stream()
            clip_docs = list(clips)

            if not clip_docs:
                clips = clips_ref.where("clip_url", "==", clip_id).limit(1).stream()
                clip_docs = list(clips)

                if not clip_docs and platform.lower() == 'youtube':
                    clips = clips_ref.where("platform", "==", "youtube").stream()
                    clip_docs = [doc for doc in clips if clip_id in doc.to_dict().get("clip_url", "")]

        if not clip_docs:
            return False, f"❌ No {platform} clip found with ID/URL: {clip_id}"

        clip_doc = clip_docs[0]
        clip_data = clip_doc.to_dict()

        # Verify ownership
        if not is_admin and str(clip_data.get("user_id")) != str(user_id):
            return False, "❌ You can only remove your own clips"

        # Verify platform
        clip_platform = clip_data.get("platform", "").lower()
        if platform.lower() != clip_platform:
            return False, f"❌ Platform mismatch: Clip is from {clip_platform}, but received {platform}"

        # Get clip stats
        views = clip_data.get("views", 0)

        # User campaign reference
        user_campaign_ref = (
            db.collection("users")
            .document(str(user_id))
            .collection("registered_servers")
            .document(str(server_id))
            .collection("campaigns")
            .document(campaign_id)
        )

        # Campaign info
        campaign_doc = campaign_ref.get()
        if not campaign_doc.exists:
            return False, "❌ Campaign not found"

        campaign_data = campaign_doc.to_dict()
        rpm = campaign_data.get("settings", {}).get("rpm", 0)
        earnings = (views / 1000) * rpm if rpm else 0.0

        # Use transaction
        transaction = db.transaction()
        @firestore.transactional
        def update_in_transaction(transaction, u_ref, c_ref):
            transaction.update(u_ref, {
                "stats.total_clips": firestore.Increment(-1),
                "stats.total_views": firestore.Increment(-views),
                "stats.earnings": firestore.Increment(-earnings)
            })
            transaction.update(c_ref, {
                "stats.total_clips": firestore.Increment(-1),
                "stats.total_views": firestore.Increment(-views),
            })
            transaction.delete(clip_doc.reference)
            return True

        success = update_in_transaction(transaction, user_campaign_ref, campaign_ref)

        if success:
            platform_display = platform.upper() if platform.lower() == "x" else platform.capitalize()
            return True, f"✅ Successfully removed {platform_display} clip (ID: {clip_id}, Views: {views:,})"
        else:
            return False, "❌ Failed to remove clip"

    except Exception as e:
        print(f"Error removing clip: {str(e)}")
        return False, f"❌ Error removing clip: {str(e)}"

def end_campaign(guild_id: str, campaign_id: str) -> (bool, str):
    try:
        # Reference to campaign document
        campaign_ref = (
            db.collection("servers")
            .document(str(guild_id))
            .collection("campaigns")
            .document(campaign_id)
        )
        
        campaign_doc = campaign_ref.get()
        if not campaign_doc.exists:
            return False, "Campaign not found."
            
        campaign_data = campaign_doc.to_dict()
        if not campaign_data["settings"]["is_active"]:
            return False, "Campaign is already inactive."
        
        # Update campaign to inactive
        campaign_ref.update({
            "settings.is_active": False,
            "updated_at": firestore.SERVER_TIMESTAMP
        })
        
        return True, "Campaign ended successfully."
        
    except Exception as e:
        print(f"Error ending campaign: {str(e)}")
        return False, f"Error ending campaign: {str(e)}"

def get_campaign_payouts(guild_id: str, campaign_id: str) -> list:

    try:
        # Get campaign settings for RPM
        campaign_ref = (
            db.collection("servers")
            .document(str(guild_id))
            .collection("campaigns")
            .document(campaign_id)
        )
        campaign_doc = campaign_ref.get()
        
        if not campaign_doc.exists:
            return []
            
        campaign_data = campaign_doc.to_dict()
        rpm = campaign_data["settings"]["rpm"]
        campaign_name = campaign_data["settings"]["campaign_name"]

        # Get all users
        users_ref = db.collection("users")
        users = users_ref.stream()
        
        payout_data = []
        for user in users:
            user_id = user.id
            user_data = user.to_dict()
            
            # Check if user has stats for this campaign
            campaign_stats_ref = (
                users_ref.document(user_id)
                .collection("registered_servers")
                .document(str(guild_id))
                .collection("campaigns")
                .document(campaign_id)
            )

            stats_doc = campaign_stats_ref.get()
            if not stats_doc.exists:
                continue

            stats_data = stats_doc.to_dict()
            stats = stats_data.get("stats", {})
            total_views = stats.get("total_views", 0)
            total_clips = stats.get("total_clips", 0)
            earnings = stats.get("earnings", 0)

            if total_views > 0:
                payout_data.append({
                    "user_id": user_id,
                    "username": user_data.get("username", "Unknown User"),
                    "total_views": total_views,
                    "total_clips": total_clips,
                    "campaign_name": campaign_name,
                    "earnings": earnings
                })
        
        return payout_data
        
    except Exception as e:
        print(f"Error getting campaign payouts: {str(e)}")
        return []

