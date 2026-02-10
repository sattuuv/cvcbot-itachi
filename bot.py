import discord
from discord.ext import commands
import os
import asyncio
from discord import app_commands

# Import configuration and services
from config import DISCORD_TOKEN, GUILD_IDS
from services.firebase_service import initialize_firebase
from keep_alive import keep_alive

# --- Bot Initialization ---

# Define the intents for the bot.
# Intents specify which events the bot wants to receive from Discord.
# The default intents are sufficient for slash commands, but we add `members`
# to be able to resolve user information.
intents = discord.Intents.default()
intents.members = True
intents.message_content = True # Required for some interactions

# Create the bot instance.
# `command_prefix` is not strictly needed for a slash-command-only bot,
# but it's good practice to have it.
# We pass the defined intents to the bot.
bot = commands.Bot(command_prefix="/", intents=intents)

class GlobalCooldown:
    def __init__(self, rate: int, per: float):
        self.rate = rate
        self.per = per
        self.last_interaction = {}

    async def __call__(self, interaction: discord.Interaction) -> bool:
        now = discord.utils.utcnow().timestamp()
        user_id = interaction.user.id
        
        if user_id in self.last_interaction:
            elapsed = now - self.last_interaction[user_id]
            if elapsed < self.per:
                # If on cooldown, send ephemeral message and return False
                remaining = round(self.per - elapsed)
                try:
                    if not interaction.response.is_done():
                        await interaction.response.send_message(
                            f"Please wait {remaining} seconds before using another command.", 
                            ephemeral=True
                        )
                except discord.errors.NotFound:
                    # Interaction expired or unknown, ignore or log if needed
                    pass
                return False
                
        self.last_interaction[user_id] = now
        return True

# Add this after bot initialization but before events
bot.tree.interaction_check = GlobalCooldown(1, 5)

# --- Cog Loading ---

async def load_cogs():
    """
    Dynamically loads all command cogs from the 'commands' directory.
    Cogs are how discord.py organizes commands, listeners, and other functionality.
    """
    print("Loading command cogs...")
    for filename in os.listdir('./commands'):
        # We only want to load python files and ignore special files like __pycache__
        if filename.endswith('.py') and not filename.startswith('__'):
            try:
                # The cog is loaded using its Python module path.
                # Example: 'commands.admin_commands'
                await bot.load_extension(f'commands.{filename[:-3]}')
                print(f"  -> Successfully loaded '{filename}'")
            except Exception as e:
                print(f"  -> Failed to load cog '{filename}': {e}")
    print("All cogs loaded.")


# --- Bot Events ---

@bot.event
async def on_ready():
    """
    Event handler that is called when the bot has successfully connected
    to Discord and is ready to operate.
    """
    print(f'Logged in as {bot.user.name} (ID: {bot.user.id})')
    print('Bot is ready and online.')
    
    # Synchronize commands only to specified guilds if GUILD_IDS are provided
    if GUILD_IDS:
        for guild_id in GUILD_IDS:
            try:
                guild = discord.Object(id=guild_id)
                # Clear existing guild commands to prevent duplicates
                bot.tree.clear_commands(guild=guild)
                # Copy global commands to the guild's command tree
                bot.tree.copy_global_to(guild=guild)
                # Sync the commands for this specific guild
                await bot.tree.sync(guild=guild)
                print(f"Commands synced to guild {guild_id}")
            except Exception as e:
                print(f"Error syncing commands to guild {guild_id}: {e}")
    else:
        print("Warning: No GUILD_IDS provided. Commands will not be synced to any specific guilds.")
        print("If you intend to use slash commands, please add GUILD_IDS to your .env file.")
        


# --- Main Execution Block ---

async def main():
    """
    The main function to set up and run the bot.
    """
    # Initialize the connection to the Firebase Firestore database.
    print("Initializing Firebase...")
    initialize_firebase()
    print("Firebase initialized successfully.")

    # Load all the command cogs before starting the bot.
    await load_cogs()
    
    # START THE WEB SERVER TO KEEP THE BOT ALIVE
    keep_alive()
    # <-- ADD THIS LINE BEFORE THE BOT STARTS

    # Start the bot and connect to Discord using the token.
    # The bot will run until the process is stopped.
    await bot.start(DISCORD_TOKEN)

if __name__ == "__main__":
    # This block ensures the bot is run only when the script is executed directly.
    # It uses asyncio.run() to start the asynchronous main function.
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Bot is shutting down.")


if __name__ == "__main__":
    # This block ensures the bot is run only when the script is executed directly.
    # It uses asyncio.run() to start the asynchronous main function.
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Bot is shutting down.")

