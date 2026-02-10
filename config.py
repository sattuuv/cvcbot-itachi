import os
from dotenv import load_dotenv

# Load environment variables from a .env file
load_dotenv()

# --- Discord Bot Configuration ---
# Get the bot token from the environment variables.
# This is required for the bot to connect to Discord's API.
DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")

RAPID_API_KEY = os.getenv("RAPID_API_KEY")

APIFY_API_KEY = os.getenv("APIFY_API_KEY")

# Get the YouTube API key from the environment variables.
# This key is required to access the YouTube Data API.
YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY")

# Get a comma-separated list of Discord Guild IDs for command syncing.
# Commands will be synced to these guilds immediately for faster testing/deployment.
# Example: "123456789012345678,987654321098765432"
GUILD_IDS = [int(guild_id) for guild_id in os.getenv("GUILD_IDS", "").split(',') if guild_id]

# --- Firebase Configuration ---
# Path to your Firebase Admin SDK private key file.
# This file is necessary to authenticate with your Firebase project.
FIREBASE_KEY_PATH = os.getenv("FIREBASE_KEY_PATH", "firebase-key.json")

# --- Bot Admin Configuration ---
# A comma-separated list of Discord User IDs who are considered bot admins.
# These users will have access to administrative commands.
# Example: "123456789012345678,987654321098765432"
ADMIN_USER_IDS = [int(user_id) for user_id in os.getenv("ADMIN_USER_IDS", "").split(',') if user_id]

# --- Validation ---
# Ensure that the essential configuration variables are set.
# If the Discord token is missing, the bot cannot start.
if not DISCORD_TOKEN:
    raise ValueError("DISCORD_TOKEN is not set in the environment variables. Please create a .env file and add it.")

if not GUILD_IDS:
    print("Warning: GUILD_IDS is not set. Commands will only be synced globally (which can take up to an hour).")

if not ADMIN_USER_IDS:
    print("Warning: ADMIN_USER_IDS is not set. Admin commands will not be available to any user.")

