import discord
from discord import app_commands

# Import the admin user IDs from the main config file
from config import ADMIN_USER_IDS

def is_admin(interaction: discord.Interaction) -> bool:
    """
    A check function for discord.py app commands to verify if the
    user invoking the command is a bot administrator.

    It checks if the user's ID is present in the ADMIN_USER_IDS list
    loaded from the configuration.

    Args:
        interaction (discord.Interaction): The interaction object that
                                           represents the command invocation.

    Returns:
        bool: True if the user is an admin, False otherwise.
    """
    # The list of admin IDs is sourced from the .env file via config.py
    return interaction.user.id in ADMIN_USER_IDS

