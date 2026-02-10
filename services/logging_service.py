"""Service for handling logging to Discord channels."""
import discord
from services import firebase_service
from datetime import datetime
from typing import Optional, Tuple

async def get_log_channels(bot: discord.Client, guild_id: str) -> Tuple[Optional[discord.TextChannel], Optional[discord.TextChannel]]:
    """
    Get both public and admin log channels for a guild.
    
    Args:
        bot: The Discord bot instance
        guild_id: The ID of the guild
        
    Returns:
        Tuple of (public_channel, admin_channel), either may be None if not configured or inaccessible
    """
    try:
        # Get server data from Firebase
        server_ref = firebase_service.db.collection("servers").document(str(guild_id))
        server_data = server_ref.get()
        
        if not server_data.exists:
            return None, None, None
            
        channels = server_data.to_dict().get("channels", {})
        public_logs_id = channels.get("public_logs")
        admin_logs_id = channels.get("admin_logs")
        campaign_stats_id = channels.get("campaign_stats")
        
        public_channel = None
        admin_channel = None
        
        
        campaign_stats_channel = None
        
        # Try to fetch public logs channel
        if public_logs_id:
            channel = bot.get_channel(int(public_logs_id))
            if isinstance(channel, discord.TextChannel) and channel.permissions_for(channel.guild.me).send_messages:
                public_channel = channel
                
        # Try to fetch admin logs channel
        if admin_logs_id:
            channel = bot.get_channel(int(admin_logs_id))
            if isinstance(channel, discord.TextChannel) and channel.permissions_for(channel.guild.me).send_messages:
                admin_channel = channel
                
        if campaign_stats_id:
            channel = bot.get_channel(int(campaign_stats_id))
            if isinstance(channel, discord.TextChannel) and channel.permissions_for(channel.guild.me).send_messages:
                campaign_stats_channel = channel

        return public_channel, admin_channel, campaign_stats_channel

    except Exception as e:
        print(f"Error getting log channels: {e}")
        return None, None, None

async def get_public_logs_channel(bot: discord.Client, guild_id: str) -> discord.TextChannel:
    """
    Get the public logs channel for a guild.
    
    Args:
        bot: The Discord bot instance
        guild_id: The ID of the guild
        
    Returns:
        The public logs channel if found and accessible, None otherwise
    """
    try:
        # Get server data from Firebase
        server_ref = firebase_service.db.collection("servers").document(str(guild_id))
        server_data = server_ref.get()
        
        if not server_data.exists:
            return None
            
        channels = server_data.to_dict().get("channels", {})
        public_logs_id = channels.get("public_logs")
        
        if not public_logs_id:
            return None
            
        # Try to fetch the channel
        channel = bot.get_channel(int(public_logs_id))
        
        # Verify it's a text channel and the bot has permission to send messages
        if isinstance(channel, discord.TextChannel) and channel.permissions_for(channel.guild.me).send_messages:
            return channel
            
        return None
        
    except Exception as e:
        print(f"Error getting public logs channel: {e}")
        return None

async def log_social_account_added(
    bot: discord.Client,
    guild_id: str,
    user: discord.Member,
    platform: str,
    handle: str = None,
    account_id: str = None
) -> None:
    """Log when a user adds a social media account."""
    try:
        # Get both channels
        public_channel, admin_channel, campaign_stats_channel = await get_log_channels(bot, guild_id)
        
        # Log to public channel if available
        if public_channel:
            public_embed = discord.Embed(
                title="👤 New Social Account Added",
                description=f"{user.mention} linked their {platform.title()} account",
                color=discord.Color.green(),
                timestamp=discord.utils.utcnow()
            )
            await public_channel.send(embed=public_embed)
            
        # Log to admin channel if available
        if admin_channel:
            admin_embed = discord.Embed(
                title="👤 Social Account Added [ADMIN]",
                description=f"New social account linked by {user.mention}",
                color=discord.Color.green(),
                timestamp=discord.utils.utcnow()
            )
            
            safe_handle=handle.replace("_","\\_")
            
            # Add detailed fields for admin logging
            admin_embed.add_field(name="User", value=f"{user.mention} (`{user.id}`)", inline=True)
            admin_embed.add_field(name="Platform", value=platform.title(), inline=True)
            
            if handle:
                admin_embed.add_field(name="Handle", value=safe_handle, inline=True)
            if account_id:
                admin_embed.add_field(name="Account ID", value=account_id, inline=True)
            
            # Add timestamp footer
            admin_embed.set_footer(text=f"Added at {discord.utils.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}")
            
            await admin_channel.send(embed=admin_embed)
            
    except Exception as e:
        print(f"Error logging social account addition: {e}")

async def log_video_submitted(
    bot: discord.Client,
    guild_id: str,
    user: discord.Member,
    platform: str,
    campaign_name: str,
    video_url: str = None,
    video_title: str = None,
    campaign_id: str = None,
) -> None:
    """Log when a user submits a video."""
    try:
        # Get both channels
        public_channel, admin_channel, campaign_stats_channel = await get_log_channels(bot, guild_id)
        
        # Log to public channel if available
        if public_channel:
            public_embed = discord.Embed(
                title="🎥 New Video Submitted",
                description=f"{user.mention} submitted a {platform.title()} video for campaign: {campaign_name}",
                color=discord.Color.blue(),
                timestamp=discord.utils.utcnow()
            )
            await public_channel.send(embed=public_embed)
            
        # Log to admin channel if available
        if admin_channel:
            admin_embed = discord.Embed(
                title="🎥 New Video Upload",
                color=discord.Color.blue(),
                timestamp=discord.utils.utcnow()
            )
            
            # Add detailed fields for admin logging
            admin_embed.add_field(name="Uploader", value=f"<@{user.id}>", inline=True)
            admin_embed.add_field(name="Campaign Name", value=campaign_name, inline=True)
            admin_embed.add_field(name="Platform", value=platform.title(), inline=True)
            admin_embed.add_field(name="Campaign ID", value=campaign_id, inline=True)
            admin_embed.add_field(name="Link", value=video_url, inline=False)
            
            # Send embed and add removal reaction
            message = await admin_channel.send(embed=admin_embed)
            
            return message  # Return the message for reference
            
    except Exception as e:
        print(f"Error logging video submission: {e}")
        return None
            
    except Exception as e:
        print(f"Error logging video submission: {e}")

async def log_campaign_ended(
    bot: discord.Client,
    guild_id: str,
    admin: discord.Member | str | None,
    campaign_name: str,
    campaign_id: str,
    reason: str = None
) -> None:
    """Log when a campaign ends, either by admin action or automatically."""
    try:
        # Get both channels
        public_channel, admin_channel, campaign_stats_channel = await get_log_channels(bot, guild_id)

        timestamp = discord.utils.utcnow()
        
        # Determine who ended the campaign
        if isinstance(admin, discord.Member):
            ended_by_display = admin.mention
            ended_by_admin = f"{admin.name} (`{admin.id}`)"
        elif isinstance(admin, str):  # e.g. "SYSTEM"
            ended_by_display = admin
            ended_by_admin = admin
        else:
            ended_by_display = "SYSTEM"
            ended_by_admin = "SYSTEM"

        # -------- Public log --------
        if campaign_stats_channel:
            desc = f"Campaign **{campaign_name}** has been ended."
                
            public_embed = discord.Embed(
                title="🔚 Campaign Ended",
                description=desc,
                color=discord.Color.orange(),
                timestamp=timestamp
            )
            await campaign_stats_channel.send(embed=public_embed)
            
        # -------- Admin log --------
        if admin_channel:
            desc = f"Campaign was ended by {ended_by_display}"
            if reason:
                desc += f"\nReason: {reason}"
                
            admin_embed = discord.Embed(
                title="🔚 Campaign Ended [ADMIN]",
                description=desc,
                color=discord.Color.orange(),
                timestamp=timestamp
            )
            
            admin_embed.add_field(name="Campaign Name", value=campaign_name, inline=True)
            admin_embed.add_field(name="Campaign ID", value=campaign_id, inline=True)
            admin_embed.add_field(name="Ended By", value=ended_by_admin, inline=True)
            admin_embed.set_footer(text=f"Ended at {timestamp.strftime('%Y-%m-%d %H:%M:%S UTC')}")
            
            await admin_channel.send(embed=admin_embed)
            
    except Exception as e:
        print(f"Error logging campaign end: {e}")

async def log_video_removed(
    bot: discord.Client,
    guild_id: str,
    removed_by: discord.Member,
    target_user: discord.Member,
    video_url: str,
    platform: str,
    campaign_id: str,
    reason: str = None
) -> None:
    """Log when a video is removed."""
    try:
        public_channel, admin_channel, campaign_stats_channel = await get_log_channels(bot, guild_id)
        if not admin_channel:
            return
            
        embed = discord.Embed(
            title="🗑️ Video Removed [ADMIN]",
            description=f"Video removed by {removed_by.mention}",
            color=discord.Color.red(),
            timestamp=discord.utils.utcnow()
        )
        
        embed.add_field(name="User", value=f"{target_user.mention} (`{target_user.id}`)", inline=True)
        embed.add_field(name="Platform", value=platform.title(), inline=True)
        embed.add_field(name="Campaign ID", value=campaign_id, inline=True)
        embed.add_field(name="Video URL", value=video_url, inline=False)
        
        if reason:
            embed.add_field(name="Reason", value=reason, inline=False)
            
        embed.set_footer(text=f"Removed at {discord.utils.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}")
        
        await admin_channel.send(embed=embed)
        
    except Exception as e:
        print(f"Error logging video removal: {e}")
