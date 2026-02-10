import discord
from discord import app_commands
from discord.ext import commands
import re
from firebase_admin import firestore
from datetime import datetime
from discord.ext import tasks

# Import services
from services import firebase_service, logging_service
from utils.video_utils import get_instagram_reel_info

class UserCommands(commands.Cog):
    """
    A cog containing slash commands for regular users.
    These commands allow users to register, manage their socials, and submit clips.
    """
    REMOVAL_EMOJI = "❌"
    
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        
    async def get_admin_logs_channel(self, guild_id: str) -> discord.TextChannel:
        """Get the admin logs channel for the guild."""
        try:
            server_ref = firebase_service.db.collection("servers").document(str(guild_id))
            server_data = server_ref.get()
            
            if not server_data.exists:
                return None
                
            channels = server_data.to_dict().get("channels", {})
            admin_logs_id = channels.get("admin_logs")
            
            if not admin_logs_id:
                return None
                
            channel = self.bot.get_channel(int(admin_logs_id))
            
            if isinstance(channel, discord.TextChannel) and channel.permissions_for(channel.guild.me).send_messages:
                return channel
                
            return None
            
        except Exception as e:
            print(f"Error getting admin logs channel: {e}")
            return None
            
    async def get_campaign_stats_channel(self, guild_id: str) -> discord.TextChannel:
        """Get the campaign stats channel for the guild."""
        try:
            server_ref = firebase_service.db.collection("servers").document(str(guild_id))
            server_data = server_ref.get()
            
            if not server_data.exists:
                return None
                
            channels = server_data.to_dict().get("channels", {})
            campaign_stats_id = channels.get("campaign_stats")
            
            if not campaign_stats_id:
                return None
                
            channel = self.bot.get_channel(int(campaign_stats_id))
            
            if isinstance(channel, discord.TextChannel) and channel.permissions_for(channel.guild.me).send_messages:
                return channel
                
            return None
            
        except Exception as e:
            print(f"Error getting admin logs channel: {e}")
            return None
        
    async def extract_video_info_from_embed(self, message):
        """Extract video information from the embedded message."""
        if not message.embeds:
            return None

        embed = message.embeds[0]
        if embed.title != "🎥 New Video Upload":
            return None

        video_info = {}
        for field in embed.fields:
            if field.name == "Uploader":
                video_info['discord_username'] = field.value
            elif field.name == "Platform":
                video_info['platform'] = field.value.lower()
            elif field.name == "Link":
                video_info['link'] = field.value.strip()  # Ensure no whitespace in link
            elif field.name == "Campaign ID":
                video_info['campaign_id'] = field.value
            elif field.name == "Campaign Name":
                video_info['campaign_name'] = field.value

        # must have all required keys
        required = ['discord_username', 'platform', 'link', 'campaign_id']
        return video_info if all(k in video_info for k in required) else None
        
    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload):
        """Handle reactions on video tracking messages."""
        try:
            # ✅ Ignore bot's own reaction
            if payload.user_id == self.bot.user.id:
                return
                
            # Get the admin logs channel for this guild
            admin_channel = await self.get_admin_logs_channel(str(payload.guild_id))
            if not admin_channel or payload.channel_id != admin_channel.id:
                return

            channel = self.bot.get_channel(payload.channel_id)
            if not channel:
                return

            message = await channel.fetch_message(payload.message_id)
            if not message or not message.embeds:
                return

            # Must be ❌ emoji
            if str(payload.emoji) != self.REMOVAL_EMOJI:
                return

            # Check permissions
            member = await channel.guild.fetch_member(payload.user_id)
            if not member or not member.guild_permissions.manage_messages:
                await message.remove_reaction(payload.emoji, member)
                return

            guild = channel.guild

            # Extract video info
            video_info = await self.extract_video_info_from_embed(message)
            if not video_info:
                print("Could not extract video info from embed")
                return

            video_username = video_info['discord_username']
            
            # --- Find the user ---
            target_user = None
            
            # Try to extract user ID from mention
            match = re.match(r'<@!?(\d+)>', video_username)
            if match:
                user_id = int(match.group(1))
                target_user = guild.get_member(user_id)
                if not target_user:
                    try:
                        target_user = await self.bot.fetch_user(user_id)
                    except discord.NotFound:
                        pass  # User not found
            
            # Fallback to username search if mention parsing fails or user not found
            if not target_user:
                target_user = discord.utils.find(
                    lambda m: m.name == video_username or str(m) == video_username,
                    guild.members
                )
            if not target_user:
                await channel.send(f"❌ Could not find user: {video_username}")
                return

            video_username = str(target_user)  # Update for display purposes

            platform = video_info['platform']
            video_url = video_info['link']
            campaign_id = video_info['campaign_id']
            campaign_name = video_info.get('campaign_name', campaign_id)

            # --- Extract video ID based on platform ---
            video_id = None
            if platform == 'youtube':
                from utils.video_utils import extract_youtube_video_id
                video_id = extract_youtube_video_id(video_url)
            elif platform == 'instagram':
                # For Instagram, use the full URL as the ID
                video_id = video_url
            elif platform == 'tiktok':
                video_id = re.search(r'video/(\d+)', video_url)
                video_id = video_id.group(1) if video_id else None
            elif platform == 'x':
                video_id = re.search(r'status/(\d+)', video_url)
                video_id = video_id.group(1) if video_id else None
            else:
                video_id = video_url.rstrip('/').split('/')[-1]

            if not video_id:
                await channel.send(f"❌ Could not extract video ID from URL: {video_url}")
                return

            print(f"Attempting removal: user={target_user.id}, guild={guild.id}, "
                f"campaign={campaign_id}, platform={platform}, video_id={video_id}")

            # --- Call Firestore remove ---
            success, message_text = firebase_service.remove_clip(
                str(target_user.id),
                str(guild.id),
                str(campaign_id),
                str(video_id),
                platform,
                is_admin=True
            )

            if success:
                # Update embed → processing
                try:
                    processing_embed = discord.Embed(
                        title="🎥 Video Under Review",
                        description="Processing removal...",
                        color=discord.Color.orange()
                    )
                    await message.edit(embed=processing_embed)
                except Exception as e:
                    print(f"Embed update error: {e}")

                # DM user
                try:
                    dm_embed = discord.Embed(
                        title="❌ Video Removed from Campaign",
                        description="Your video has been removed from campaign tracking because it did not meet the requirements.",
                        color=discord.Color.red()
                    )
                    dm_embed.add_field(name="Video Link", value=video_url, inline=False)
                    dm_embed.add_field(name="Platform", value=platform.capitalize(), inline=True)
                    dm_embed.add_field(name="Campaign", value=campaign_name, inline=True)
                    await target_user.send(embed=dm_embed)
                except discord.Forbidden:
                    await channel.send(f"⚠️ Could not DM {video_username}, but removal succeeded.")

                # Final embed
                try:
                    removed_embed = discord.Embed(
                        title="🎥 Video Removed",
                        description="This video has been removed from campaign tracking.",
                        color=discord.Color.red()
                    )
                    removed_embed.add_field(name="Platform", value=platform.capitalize(), inline=True)
                    removed_embed.add_field(name="Campaign", value=campaign_name, inline=True)
                    removed_embed.add_field(name="Uploader", value=video_username, inline=True)
                    await message.edit(embed=removed_embed)
                    await message.add_reaction("✅")
                except Exception as e:
                    await channel.send(f"⚠️ Removed but message update failed: {e}")
            else:
                await channel.send(f"❌ Failed to remove video: {message_text}")

        except Exception as e:
            await channel.send(f"❌ An error occurred: {str(e)}")
            print(f"on_raw_reaction_add error: {e}")
        
    @app_commands.command(name="register", description="Register yourself with the bot to participate in campaigns.")
    async def register(self, interaction: discord.Interaction):
        """
        Allows a user to register their Discord account.
        """
        await interaction.response.defer(ephemeral=True)

        user_id = interaction.user.id
        username = str(interaction.user)
        guild_id = str(interaction.guild_id)
        guild_name = interaction.guild.name
        
        success, message = firebase_service.register_user(user_id, username, guild_id, guild_name)

        if success:
            embed = discord.Embed(
                title="✅ Registration Successful",
                description="You have been registered!.",
                color=discord.Color.gold()
            )
            embed.add_field(name="Server", value=guild_name, inline=False)
            embed.add_field(name="Status", value="✅ Verified", inline=True)
        else:
            # Handle cases like already registered
            embed = discord.Embed(
                title="Registration Status",
                description=message,
                color=discord.Color.green()
            )
            embed.add_field(name="Server", value=guild_name, inline=False)
        
        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(
        name="upload",
        description="Upload one or more social media post links for tracking (max 10, comma-separated, no spaces)"
    )
    @app_commands.describe(
        links="Comma-separated list of post links (max 10, no spaces)"
    )
    async def upload(self, interaction: discord.Interaction, links: str):
        user_id = str(interaction.user.id)
        server_id = str(interaction.guild_id)

        # ---------------- Validate links ---------------- #
        link_list = links.split(",")
        if len(link_list) > 10:
            await interaction.response.send_message(
                "❌ You can upload a maximum of 10 links per command.", ephemeral=True
            )
            return

        invalid_links = [l for l in link_list if not re.match(r'https?://\S+', l)]
        if invalid_links:
            await interaction.response.send_message(
                f"❌ Invalid URL(s) provided: {', '.join(invalid_links)}", ephemeral=True
            )
            return

        # ---------------- Fetch campaigns ---------------- #
        campaigns_ref = (
            firebase_service.db.collection("servers")
            .document(server_id)
            .collection("campaigns")
        )
        campaigns = [c for c in campaigns_ref.stream()]
        if not campaigns:
            await interaction.response.send_message("❌ No campaigns available in this server.", ephemeral=True)
            return

        options = []
        campaign_map = {}  # campaign_id -> campaign_name
        for c in campaigns:
            c_data = c.to_dict()
            if not c_data.get("settings", {}).get("is_active", False):
                continue

            campaign_name = c_data.get("settings", {}).get("campaign_name", f"Campaign {c.id}")
            campaign_map[c.id] = campaign_name

            options.append(
                discord.SelectOption(
                    label=campaign_name,
                    value=c.id,
                    description="Active campaign"
                )
            )
        if not options:
            await interaction.response.send_message("❌ No active campaigns available.", ephemeral=True)
            return

        # ---------------- Campaign selection UI ---------------- #
        class CampaignSelect(discord.ui.View):
            def __init__(self):
                super().__init__(timeout=60)
                self.value = None

                self.select = discord.ui.Select(
                    placeholder="Choose a campaign",
                    min_values=1,
                    max_values=1,
                    options=options
                )
                self.select.callback = self.select_callback
                self.add_item(self.select)

            async def select_callback(self, select_interaction: discord.Interaction):
                self.value = self.select.values[0]
                campaign_name = campaign_map.get(self.value, self.value)  # fallback to ID if name missing
                await select_interaction.response.send_message(
                    f"✅ Campaign selected: **{campaign_name}**. Processing your upload...",
                    ephemeral=True
                )
                self.stop()

        view = CampaignSelect()
        await interaction.response.send_message(
            "📌 Please select a campaign to upload your clips into:",
            view=view,
            ephemeral=True
        )

        # ---------------- Wait for selection ---------------- #
        await view.wait()
        if not view.value:
            await interaction.followup.send("⏰ You did not select a campaign in time.", ephemeral=True)
            return

        campaign_id = view.value

        # ---------------- Upload logic ---------------- #
        def detect_platform(url: str):
            url = url.lower()
            if "youtube.com" in url or "youtu.be" in url or "/shorts/" in url:
                return "youtube"
            elif "tiktok.com" in url:
                return "tiktok"
            elif "instagram.com" in url:
                return "instagram"
            elif "x.com" in url:
                return "x"
            return None

        results = []
        campaign_name = campaign_id

        for link in link_list:
            platform = detect_platform(link)
            if not platform:
                results.append((link, False, "Unsupported platform."))
                continue

            success, message, meta = firebase_service.submit_clip(user_id, server_id, campaign_id, link, platform)
            results.append((link, success, message))

            # If upload was successful, post to tracking and logs
            if success:
                tracking_channel = await self.get_admin_logs_channel(str(interaction.guild_id))
                if tracking_channel:
                    campaign_ref = (
                        firebase_service.db.collection("servers")
                        .document(str(interaction.guild_id))
                        .collection("campaigns")
                        .document(campaign_id)
                    )
                    campaign_doc = campaign_ref.get()
                    if campaign_doc.exists:
                        campaign_name = campaign_doc.to_dict().get("settings", {}).get("campaign_name", campaign_id)

                    await logging_service.log_video_submitted(
                        self.bot,
                        str(interaction.guild_id),
                        interaction.user,
                        platform,
                        campaign_name,
                        video_url=link,
                        campaign_id=campaign_id,
                    )
                    
                # ✅ Handle campaign ended case
                if meta.get("campaign_ended"):
                    await logging_service.log_campaign_ended(
                        self.bot,
                        str(interaction.guild_id),
                        "SYSTEM",  
                        meta["campaign_name"],
                        meta["campaign_id"],
                        f"Reached target views of {meta['target_views']:,}"
                    )

        # ---------------- Results summary ---------------- #
        embed = discord.Embed(
            title="📤 Upload Results",
            description=f"Results for uploading {len(link_list)} post(s) to campaign `{campaign_name}`:",
            color=discord.Color.green() if all(s for _, s, _ in results) else discord.Color.gold()
        )
        for link, success, message in results:
            status = "✅ Success" if success else "❌ Failed"
            embed.add_field(name=link, value=f"{status}: {message}", inline=False)

        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="add-account", description="Link a social media account to your profile.")
    @app_commands.describe(
        platform="Select the social media platform",
        handle="Your handle on that platform (e.g., @YourChannel)"
    )
    @app_commands.choices(platform=[
        app_commands.Choice(name="YouTube", value="youtube"),
        app_commands.Choice(name="TikTok", value="tiktok"),
        app_commands.Choice(name="Instagram", value="instagram"),
        app_commands.Choice(name="X (Twitter)", value="x")
    ])
    async def add_account(self, interaction: discord.Interaction, platform: app_commands.Choice[str], handle: str):
        """
        Allows users to link their social media accounts.
        """
        await interaction.response.defer(ephemeral=True)
        
        platform_value = platform.value
        
        # Add the social media account
        success, message = firebase_service.add_social_account(
            str(interaction.guild_id),
            interaction.user.id,
            platform_value,
            handle
        )
        
        if success:
            # Log to public and admin channels
            await logging_service.log_social_account_added(
                self.bot,
                str(interaction.guild_id),
                interaction.user,
                platform_value,
                handle=handle
            )
            
            embed = discord.Embed(
                title="✅ Account Added!",
                description=message,
                color=discord.Color.gold()
            )
            embed.add_field(name="Platform", value=platform_value.capitalize(), inline=True)
            embed.add_field(name="Handle", value=discord.utils.escape_markdown(handle), inline=True)
            embed.add_field(name="Status", value="🕒 Pending Approval", inline=True)
            
            # Add platform-specific instructions
            platform_tips = {
                "youtube": "Make sure your YouTube handle is correct (@YourChannel). Make sure you can see your updated description on YouTube before clicking 'Verify' button",
                "tiktok": "Your TikTok handle should match your profile (@username). Make sure you can see your updated bio on TikTok before clicking 'Verify' button",
                "instagram": "Your Instagram handle should match your profile (@username). Make sure you can see your updated bio on Instagram before clicking 'Verify' button",
                "x": "Your X handle should match your profile (@username). Make sure you can see your updated bio on X before clicking 'Verify' button"
            }
            embed.add_field(
                name="Note",
                value=platform_tips[platform_value],
                inline=False
            )
            
            # Add a verify button
            from services.firebase_service import VerifyButton
            view = VerifyButton(str(interaction.guild_id), str(interaction.user.id), platform_value)
            await interaction.followup.send(embed=embed, view=view, ephemeral=True)
        else:
            embed = discord.Embed(
                title="❌ Failed to Add Account",
                description=message,
                color=discord.Color.red()
            )
            await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="account-info", description="Display information about your account and connected social media platforms.")
    async def account_info(self, interaction: discord.Interaction):
        """
        Displays information about the user's account including connected social accounts and verification status.
        """
        await interaction.response.defer(ephemeral=True)
        user_id = str(interaction.user.id)  # Convert to string for comparison
        guild_id = str(interaction.guild_id)

        try:
            # Fetch user document directly from Firebase
            user_ref = firebase_service.db.collection('users').document(user_id)
            user_doc = user_ref.get()

            if not user_doc.exists:
                await interaction.followup.send("❌ You are not registered for this campaign.", ephemeral=True)
                return

            user = user_doc.to_dict()

            # Create the main embed
            status_emojis = {
                'pending': '🕒',
                'verified': '✅',
                'denied': '❌',
                'unknown': '❓'
            }
            status = user.get('status', 'unknown').lower()
            status_emoji = status_emojis.get(status, '❓')
            embed = discord.Embed(
                title="🔎 Account Information",
                description=f"**Account Status:** {status_emoji} {status.capitalize()}\n\n",
            )

            # Add user info section
            created_at = user.get('created_at', 'Unknown')
            wallet = user.get('wallet_address', 'Not set')
            
            try:
                if isinstance(created_at, datetime):
                    # Directly format datetime object from Firestore
                    created_at = created_at.strftime("%B %d, %Y")
                elif isinstance(created_at, dict) and "_seconds" in created_at:
                    # Convert Firestore timestamp dictionary (fallback for specific serialization)
                    created_at = datetime.fromtimestamp(created_at["_seconds"]).strftime("%B %d, %Y")
                elif isinstance(created_at, str):
                    # Parse ISO format timestamp string (fallback for string representation)
                    # The current parsing `'%Y-%m-%d %H:%M:%S'` is for ISO, not "August 25, 2025 at 3:09:39 PM UTC+5:30"
                    # If the string is indeed "August 25, 2025 at 3:09:39 PM UTC+5:30", then this block needs to be updated.
                    # However, the primary issue seems to be that it's a datetime object.
                    date_obj = datetime.strptime(created_at.split('+')[0].split('.')[0], '%Y-%m-%d %H:%M:%S')
                    created_at = date_obj.strftime("%B %d, %Y")
                else:
                    created_at = 'Unknown'
            except Exception as e:
                print(f"Date parsing error: {e}")
                created_at = 'Unknown'

            embed.add_field(
                name="👤 User Information",
                value=(
                    f"**Username:** {user.get('username', 'Unknown')}\n"
                    f"**Registered At:** {created_at}\n"
                    f"**Server:** {interaction.guild.name}\n"
                    f"**Wallet Address:** {wallet}\n"
                ),
                inline=False
            )
            
            campaigns_ref = (
                user_ref.collection("registered_servers")
                .document(guild_id)
                .collection("campaigns")
            )

            campaign_docs = campaigns_ref.stream()
            campaign_names = [doc.to_dict().get("campaign_name", "Unknown") for doc in campaign_docs]

            if campaign_names:
                embed.add_field(
                    name="📢 Registered Campaigns",
                    value="\n".join(f"- {name}" for name in campaign_names),
                    inline=False
                )
            else:
                embed.add_field(
                    name="📢 Registered Campaigns",
                    value="No campaigns registered",
                    inline=False
                )

            # Add social accounts section
            social_accounts = user.get('social_accounts', {})
            if social_accounts:
                social_accounts_text = ""

                for platform, accounts in social_accounts.items():
                    if platform not in ['youtube', 'instagram', 'tiktok', 'x']:
                        continue

                    # Ensure it's a list (multiple accounts) – if dict, convert
                    if isinstance(accounts, dict):
                        accounts = [accounts]

                    platform_icon = (
                        "▶️" if platform == "youtube" 
                        else "📸" if platform == "instagram" 
                        else "🎬" if platform == "tiktok" 
                        else "🐦" if platform == "x" 
                        else "🌐"
                    )

                    for acc in accounts:
                        handle = acc.get('handle', 'unknown')
                        account_status = acc.get('status', 'unknown')
                        status_icon = "✅" if account_status == "verified" else "⏳" if account_status == "pending" else "❌"
                        

                        social_accounts_text += (
                            f"{platform_icon} **{platform.capitalize()}** ({discord.utils.escape_markdown(handle)}):\n"
                            f"├ {status_icon} Status: {account_status.capitalize()}\n"
                        )

                embed.add_field(
                    name="📱 Connected Social Accounts",
                    value=social_accounts_text or "No active platforms",
                    inline=False
                )
            else:
                embed.add_field(
                    name="📱 Connected Social Accounts",
                    value="No accounts connected",
                    inline=False
                )

            await interaction.followup.send(embed=embed, ephemeral=True)

        except Exception as e:
            await interaction.followup.send(
                f"❌ An error occurred while fetching your account information: {str(e)}",
                ephemeral=True
            )

    @app_commands.command(name="add-payout-method", description="Add your Solana wallet address for USDT payouts.")
    @app_commands.describe(
        wallet_address="Enter your USDT-Solana address"
    )
    async def add_payout_method(self, interaction: discord.Interaction, wallet_address: str):
        """
        Allows users to add or update their Solana wallet address for USDT payouts.
        """
        await interaction.response.defer(ephemeral=True)
            
        try:
            # Update the user's document with the payout information
            user_ref = firebase_service.db.collection("users").document(str(interaction.user.id))
            
            user_ref.set({
                "wallet_address": wallet_address,
                "wallet_updated_at": firestore.SERVER_TIMESTAMP
            }, merge=True)    
            
            embed = discord.Embed(
                title="💳 Payout Method Updated",
                description="Your USDT (Solana) payout wallet has been successfully updated.",
                color=discord.Color.green()
            )
            embed.add_field(name="Wallet Address", value=f"`{wallet_address}`", inline=True)
            
            await interaction.followup.send(embed=embed, ephemeral=True)
            
        except Exception as e:
            print(f"Error updating payout method: {str(e)}")
            await interaction.followup.send("❌ An error occurred while updating your payout information. Please try again later.", ephemeral=True)
            
    @app_commands.command(name="account-stats", description="Display your campaign statistics.")
    async def account_stats(self, interaction: discord.Interaction):
        """
        Displays user's statistics including total clips, views, and earnings.
        """
        await interaction.response.defer(ephemeral=True)
        user_id = str(interaction.user.id)
        guild_id = str(interaction.guild_id)

        # Reference to this user's campaign stats
        user_ref = (
            firebase_service.db.collection("users")
            .document(user_id)
            .collection("registered_servers")
            .document(guild_id)
        )

        # Fetch all campaigns this user is registered in for this server
        campaigns_ref = user_ref.collection("campaigns")
        campaign_docs = campaigns_ref.stream()

        embeds = []
        for campaign_doc in campaign_docs:
            campaign_data = campaign_doc.to_dict()
            campaign_name = campaign_data.get("campaign_name", "Unnamed Campaign")

            # Get stored stats object
            stats = campaign_data.get("stats", {})
            total_clips = stats.get("total_clips", 0)
            total_views = stats.get("total_views", 0)
            total_earned = stats.get("earnings", 0.0)

            # Create embed for this campaign
            embed = discord.Embed(
                title=f"📊 Campaign Statistics - {campaign_name}",
                description=f"Statistics for {interaction.guild.name}",
                color=discord.Color.blue()
            )

            embed.add_field(name="📼 Clips", value=f"{total_clips:,}", inline=True)
            embed.add_field(name="👀 Views", value=f"{total_views:,}", inline=True)
            embed.add_field(name="💰 Earnings", value=f"${total_earned:.2f}", inline=True)

            if total_clips > 0:
                avg_views = total_views / total_clips
                avg_earned = total_earned / total_clips
                embed.add_field(
                    name="📈 Averages",
                    value=f"Views per Clip: {avg_views:,.0f}\n"
                        f"Earnings per Clip: ${avg_earned:.2f}",
                    inline=False
                )

            embeds.append(embed)

        if not embeds:
            await interaction.followup.send("❌ No campaign stats found for your account.", ephemeral=True)
            return

        # Send all embeds (one per campaign)
        for embed in embeds:
            await interaction.followup.send(embed=embed, ephemeral=True)


    @app_commands.command(name="leaderboard", description="Display the campaign leaderboard.")
    async def leaderboard(self, interaction: discord.Interaction):
        """
        Displays the campaign leaderboard ranked by total views.
        """
        await interaction.response.defer(ephemeral=True)
        guild_id = str(interaction.guild_id)

        try:
            # Get all active campaigns first
            campaigns_ref = (
                firebase_service.db.collection("servers")
                .document(guild_id)
                .collection("campaigns")
            )
            
            campaigns = [c for c in campaigns_ref.stream()]
            if not campaigns:
                await interaction.followup.send("❌ No campaigns found in this server.", ephemeral=True)
                return

            # Create campaign selection view
            options = []
            for c in campaigns:
                c_data = c.to_dict()
                if not c_data.get("settings", {}).get("is_active", False):
                    continue
                    
                campaign_name = c_data.get("settings", {}).get("campaign_name", f"Campaign {c.id}")
                options.append(
                    discord.SelectOption(
                        label=campaign_name,
                        value=c.id,
                        description="Active campaign"
                    )
                )

            if not options:
                await interaction.followup.send("❌ No active campaigns available.", ephemeral=True)
                return

            class CampaignSelect(discord.ui.View):
                def __init__(self):
                    super().__init__(timeout=30)
                    self.value = None
                    
                    select = discord.ui.Select(
                        placeholder="Choose a campaign...",
                        options=options
                    )
                    
                    async def select_callback(interaction: discord.Interaction):
                        self.value = select.values[0]
                        self.stop()
                        await interaction.response.defer()
                    
                    select.callback = select_callback
                    self.add_item(select)

            view = CampaignSelect()
            await interaction.followup.send(
                "📊 Select a campaign to view its leaderboard:",
                view=view,
                ephemeral=True
            )

            # Wait for selection
            await view.wait()
            if not view.value:
                await interaction.followup.send("⏰ You did not select a campaign in time.", ephemeral=True)
                return

            campaign_id = view.value

            # Get all clips for the campaign
            clips_ref = (
                firebase_service.db.collection("servers")
                .document(guild_id)
                .collection("campaigns")
                .document(campaign_id)
                .collection("clips")
            )
            
            clips = [c.to_dict() for c in clips_ref.stream()]
            
            # Group clips by user and sum their views
            user_stats = {}
            for clip in clips:
                user_id = clip.get("user_id")
                views = clip.get("views", 0)
                
                if user_id not in user_stats:
                    user_stats[user_id] = {
                        "total_views": 0,
                        "total_clips": 0,
                        "username": None
                    }
                
                user_stats[user_id]["total_views"] += views
                user_stats[user_id]["total_clips"] += 1

            # Get usernames
            for user_id in user_stats:
                try:
                    member = await interaction.guild.fetch_member(int(user_id))
                    user_stats[user_id]["username"] = str(member)
                except:
                    user_stats[user_id]["username"] = f"Unknown User ({user_id})"

            # Sort users by total views
            sorted_users = sorted(
                user_stats.items(),
                key=lambda x: x[1]["total_views"],
                reverse=True
            )

            # Create leaderboard embed
            embed = discord.Embed(
                title="📊 Campaign Leaderboard",
                description="Top performers ranked by total views",
                color=discord.Color.gold()
            )

            # Get campaign name
            campaign_doc = campaigns_ref.document(campaign_id).get()
            campaign_data = campaign_doc.to_dict()
            campaign_name = campaign_data.get("settings", {}).get("campaign_name", "Unknown Campaign")
            embed.add_field(name="Campaign", value=campaign_name, inline=False)

            # Add top 10 users
            for i, (user_id, stats) in enumerate(sorted_users[:10], 1):
                medal = {1: "🥇", 2: "🥈", 3: "🥉"}.get(i, "")
                username = stats["username"]
                total_views = f"{stats['total_views']:,}"
                total_clips = stats["total_clips"]
                
                embed.add_field(
                    name=f"{medal} #{i} {username}",
                    value=f"Views: {total_views}\nClips: {total_clips}",
                    inline=False
                )

            await interaction.followup.send(embed=embed, ephemeral=True)

        except Exception as e:
            await interaction.followup.send(f"❌ An error occurred: {str(e)}", ephemeral=True)
            print(f"Error in leaderboard command: {str(e)}")

    @app_commands.command(name="campaign-stats", description="Display statistics for a campaign.")
    async def campaign_stats(self, interaction: discord.Interaction):
        """
        Displays aggregated statistics for a selected campaign.
        """
        await interaction.response.defer(ephemeral=True)
        server_id = str(interaction.guild_id)

        try:
            # Get all campaigns for this server
            campaigns_ref = (
                firebase_service.db.collection("servers")
                .document(server_id)
                .collection("campaigns")
            )
            campaigns = [c for c in campaigns_ref.stream()]
            if not campaigns:
                await interaction.followup.send("❌ No campaigns found in this server.", ephemeral=True)
                return

            # Create campaign selection options
            options = []
            for c in campaigns:
                c_data = c.to_dict()
                campaign_name = c_data.get("settings", {}).get("campaign_name", f"Campaign {c.id}")
                is_active = c_data.get("settings", {}).get("is_active", False)
                options.append(
                    discord.SelectOption(
                        label=campaign_name,
                        value=c.id,
                        description="Active campaign" if is_active else "Inactive campaign",
                        emoji="🟢" if is_active else "🔴"
                    )
                )

            # Campaign selection UI
            class CampaignSelect(discord.ui.View):
                def __init__(self):
                    super().__init__(timeout=60)
                    self.value = None

                    self.select = discord.ui.Select(
                        placeholder="Choose a campaign",
                        min_values=1,
                        max_values=1,
                        options=options
                    )
                    self.select.callback = self.select_callback
                    self.add_item(self.select)

                async def select_callback(self, select_interaction: discord.Interaction):
                    self.value = self.select.values[0]
                    await select_interaction.response.defer(ephemeral=True)
                    self.stop()

            view = CampaignSelect()
            await interaction.followup.send(
                "📌 Please select a campaign to view stats for:",
                view=view,
                ephemeral=True
            )

            # Wait for selection
            await view.wait()
            if not view.value:
                await interaction.followup.send("⏰ Selection timed out.", ephemeral=True)
                return

            campaign_id = view.value
            campaign_doc = campaigns_ref.document(campaign_id).get()
            campaign_data = campaign_doc.to_dict()
            settings = campaign_data.get('settings', {})
            
            campaign_name = settings.get('campaign_name', f"Campaign {campaign_id}")
            campaign_rpm = settings.get('rpm', 0)
            campaign_budget = settings.get('budget', 0)
            campaign_start = settings.get('start_date', None)
            
            if campaign_start:
                # Convert Firestore Timestamp → datetime
                if hasattr(campaign_start, "to_datetime"):
                    campaign_start_dt = campaign_start.to_datetime()
                else:
                    campaign_start_dt = campaign_start  # already datetime

                # Discord timestamp format
                campaign_start_str = f"<t:{int(campaign_start_dt.timestamp())}:F>"
            else:
                campaign_start_str = "Unknown"

            # Get all clips for this campaign
            total_clips = 0
            total_views = 0
            user_count = 0

            users_ref = firebase_service.db.collection("users").stream()
            for user_doc in users_ref:
                # Check if the user has registered this server
                server_doc = user_doc.reference.collection("registered_servers").document(server_id).get()
                if server_doc.exists:
                    user_count += 1


            # Get clips from each platform
            total_clips = campaign_data.get('stats', {}).get('total_clips', 0)
            total_views = campaign_data.get('stats', {}).get('total_views', 0)

            # Create the stats embed
            embed = discord.Embed(
                title=f"📊 Campaign Statistics: {campaign_name}",
                description=f"Statistics for the selected campaign in {interaction.guild.name}.",
                color=discord.Color.purple()
            )

            # Progress Bar and stats if RPM and budget are set
            if campaign_rpm > 0 and campaign_budget > 0:
                target_views = (campaign_budget / campaign_rpm) * 1000
                progress_percentage = (total_views / target_views) * 100 if target_views > 0 else 0
                progress_percentage = min(progress_percentage, 100)
                
                # Calculate budget spent & left
                budget_spent = (total_views / 1000) * campaign_rpm
                budget_left = max(campaign_budget - budget_spent, 0)

                def create_youtube_progress_bar(progress: float, length: int = 14) -> str:
                    filled = int(length * progress / 100)
                    empty = length - filled
                    return "🟩" * filled + "⬜" * empty

                progress_bar = create_youtube_progress_bar(progress_percentage)
                embed.add_field(
                    name="📈 Campaign Progress",
                    value=(
                        f"**Start Date:** {campaign_start_str}\n"
                        f"**Total Views:** `{total_views:,}`\n"
                        f"**Target Views:** `{int(target_views):,}`\n"
                        f"**Budget Spent:** `${budget_spent:,.2f}`\n"
                        f"**Budget Left:** `${budget_left:,.2f}`\n"
                        f"**Goal Progress:** `{progress_percentage:.1f}%`\n"
                        f"\n"
                        f"{progress_bar}"
                    ),
                    inline=False
                )

            embed.add_field(
                name="👥 Active Participants",
                value=f"`{user_count:,}`",
                inline=True
            )

            embed.add_field(
                name="📼 Total Clips",
                value=f"`{total_clips:,}`",
                inline=True
            )

            # Campaign status
            status_emoji = "🟢" if settings.get('is_active', False) else "🔴"
            status_text = "Active" if settings.get('is_active', False) else "Inactive"
            
            embed.set_footer(
                text=f"{status_emoji} Campaign Status: {status_text} • Stats as of {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
            )

            await interaction.followup.send(embed=embed, ephemeral=True)

        except Exception as e:
            error_message = f"❌ An error occurred while fetching campaign stats: {str(e)}"
            await interaction.followup.send(error_message, ephemeral=True)

class CampaignStats(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.daily_campaign_stats.start()

    def cog_unload(self):
        self.daily_campaign_stats.cancel()

    @tasks.loop(hours=24)
    async def daily_campaign_stats(self):
        """Post daily stats for all active campaigns in the configured channel."""
        servers_ref = firebase_service.db.collection("servers")
        for server_doc in servers_ref.stream():
            server_id = server_doc.id
            server_data = server_doc.to_dict()
            
            user_commands = self.bot.get_cog("UserCommands")
            if not user_commands:
                continue
                
            # Get the configured stats channel
            channel = await user_commands.get_campaign_stats_channel(server_id)
            if not channel:
                continue

            try:
                campaigns_ref = server_doc.reference.collection("campaigns")
                active_campaigns = [
                    c for c in campaigns_ref.stream()
                    if c.to_dict().get("settings", {}).get("is_active", False)
                ]

                if not active_campaigns:
                    continue

                for campaign in active_campaigns:
                    campaign_data = campaign.to_dict()
                    settings = campaign_data.get('settings', {})
                    campaign_name = settings.get('campaign_name', f"Campaign {campaign.id}")
                    campaign_rpm = settings.get('rpm', 0)
                    campaign_budget = settings.get('budget', 0)

                    total_clips = 0
                    total_views = 0
                    user_count = 0

                    users_ref = firebase_service.db.collection("users").stream()
                    for user_doc in users_ref:
                        server_doc = user_doc.reference.collection("registered_servers").document(server_id).get()
                        if server_doc.exists:
                            user_count += 1

                    total_clips = campaign_data.get('stats', {}).get('total_clips', 0)
                    total_views = campaign_data.get('stats', {}).get('total_views', 0)

                    embed = discord.Embed(
                        title=f"📊 Daily Campaign Update: {campaign_name}",
                        description=f"Current campaign statistics as of {datetime.now().strftime('%Y-%m-%d')}",
                        color=discord.Color.purple()
                    )

                    if campaign_rpm > 0 and campaign_budget > 0:
                        target_views = (campaign_budget / campaign_rpm) * 1000
                        progress_percentage = (total_views / target_views) * 100 if target_views > 0 else 0
                        progress_percentage = min(progress_percentage, 100)

                        def create_youtube_progress_bar(progress: float, length: int = 14) -> str:
                            filled = int(length * progress / 100)
                            empty = length - filled
                            return "🟩" * filled + "⬜" * empty

                        progress_bar = create_youtube_progress_bar(progress_percentage)
                        embed.add_field(
                            name="📈 Campaign Progress",
                            value=(
                                f"**Total Views:** `{total_views:,}`\n"
                                f"**Target Views:** `{int(target_views):,}`\n"
                                f"**Goal Progress:** `{progress_percentage:.1f}%`\n"
                                f"\n"
                                f"{progress_bar}"
                            ),
                            inline=False
                        )

                    embed.add_field(name="👥 Active Participants", value=f"`{user_count:,}`", inline=True)
                    embed.add_field(name="📼 Total Clips", value=f"`{total_clips:,}`", inline=True)

                    await channel.send(embed=embed)

            except Exception as e:
                print(f"Error in daily campaign stats for server {server_id}: {str(e)}")

    @daily_campaign_stats.before_loop
    async def before_daily_campaign_stats(self):
        await self.bot.wait_until_ready()

async def setup(bot: commands.Bot):
    """
    The setup function is called by discord.py when the cog is loaded.
    """
    await bot.add_cog(UserCommands(bot))
    await bot.add_cog(CampaignStats(bot))
