import discord
from discord import app_commands, File
from discord.ext import commands
import datetime
import openpyxl
from openpyxl.styles import Font, PatternFill
import tempfile
import os
import json

# Import services and utilities
from services import firebase_service
from utils import permissions

class CampaignSelectionView(discord.ui.View):
    """View for selecting a campaign from a dropdown menu."""
    def __init__(self, campaigns):
        super().__init__(timeout=60)
        self.selected_campaign = None
        self.message = None
        
        # Create select menu with campaign options
        options = []
        for campaign_id, campaign in campaigns.items():
            settings = campaign.get("settings", {})
            name = settings.get("campaign_name", "Unnamed Campaign")
            status = "🟢 Active" if settings.get("is_active", False) else "🔴 Ended"
            created_at = campaign.get("created_at")
            date_str = created_at.strftime("%Y-%m-%d") if created_at else "Unknown date"
            
            options.append(
                discord.SelectOption(
                    label=f"{name} ({status})",
                    description=f"Created: {date_str}",
                    value=campaign_id
                )
            )
            
        if options:
            select = discord.ui.Select(
                placeholder="Choose a campaign...",
                options=options,
                min_values=1,
                max_values=1
            )
            
            async def callback(interaction: discord.Interaction):
                self.selected_campaign = select.values[0]
                await interaction.response.defer()
                self.stop()

            select.callback = callback
            self.add_item(select)
        else:
            self.selected_campaign = None
            
    async def on_timeout(self):
        if self.message:
            await self.message.edit(view=None)

class AdminCommands(commands.Cog):
    """
    A cog containing slash commands for bot administrators.
    These commands are used for managing campaigns, users, and payouts.
    """
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="setup-channels", description="Configure channel IDs for different bot functionalities")
    @app_commands.describe(
        campaign_stats="Channel ID for campaign statistics",
        admin_logs="Channel ID for admin-only logs",
        public_logs="Channel ID for public logs"
    )
    @app_commands.check(permissions.is_admin)
    async def setup_channels(
        self,
        interaction: discord.Interaction,
        campaign_stats: str,
        admin_logs: str,
        public_logs: str
    ):
        """Configure channels for different bot functionalities."""
        try:
            # Verify that the provided IDs are valid channels
            try:
                campaign_stats_channel = await interaction.guild.fetch_channel(int(campaign_stats))
                admin_logs_channel = await interaction.guild.fetch_channel(int(admin_logs))
                public_logs_channel = await interaction.guild.fetch_channel(int(public_logs))
                
                # Verify channel types
                if not all(isinstance(channel, discord.TextChannel) 
                          for channel in [campaign_stats_channel, admin_logs_channel, public_logs_channel]):
                    await interaction.response.send_message(
                        "❌ All channels must be text channels.",
                        ephemeral=True
                    )
                    return
                
            except (ValueError, discord.NotFound):
                await interaction.response.send_message(
                    "❌ One or more channel IDs are invalid. Please provide valid channel IDs.",
                    ephemeral=True
                )
                return
            
            await interaction.response.defer(ephemeral=True)
            
            # Structure channel data
            channel_config = {
                "campaign_stats": campaign_stats,
                "admin_logs": admin_logs,
                "public_logs": public_logs
            }
            
            # Save to Firebase
            success, message = firebase_service.setup_channels(str(interaction.guild_id), channel_config)
            
            if success:
                embed = discord.Embed(
                    title="✅ Channel Configuration Updated",
                    description="The following channels have been configured:",
                    color=discord.Color.green()
                )
                embed.add_field(
                    name="Campaign Stats",
                    value=f"<#{campaign_stats}>",
                    inline=True
                )
                embed.add_field(
                    name="Admin Logs",
                    value=f"<#{admin_logs}>",
                    inline=True
                )
                embed.add_field(
                    name="Public Logs",
                    value=f"<#{public_logs}>",
                    inline=True
                )
                await interaction.followup.send(embed=embed)
            else:
                await interaction.followup.send(
                    f"❌ Error: {message}",
                    ephemeral=True
                )
                
        except Exception as e:
            print(f"Error in /setup-channels: {e}")
            await interaction.followup.send(
                "❌ An unexpected error occurred while setting up the channels.",
                ephemeral=True
            )
            
    @app_commands.command(name="setup-campaign", description="Set up campaign settings for this server.")
    @app_commands.describe(
        campaign_name="Name of the campaign",
        platforms="Comma-separated list of platforms (youtube,tiktok,instagram,x)",
        rpm="Revenue Per Mille (cost per 1000 views)",
        approval="Does the campaign need social account approval?",
        budget="Total budget for the campaign",
        min_views="Minimum required views per clip",
    )
    
    @app_commands.check(permissions.is_admin)
    async def setup_campaign(
        self, 
        interaction: discord.Interaction, 
        campaign_name: str,
        platforms: str,
        rpm: float,
        approval: bool,
        budget: float,
        min_views: int,
    ):
        """
        Set up or update campaign settings for the current Discord server.
        """
        try:
            # Validate platforms
            valid_platforms = ["youtube", "tiktok", "instagram","x"]
            platform_list = [p.strip().lower() for p in platforms.split(',')]
            
            if not all(p in valid_platforms for p in platform_list):
                await interaction.response.send_message(
                    "❌ Invalid platforms. Please use a comma-separated list of: youtube, tiktok, instagram",
                    ephemeral=True
                )
                return

            # Validate numerical values
            if rpm <= 0 or budget <= 0 or min_views <= 0:
                await interaction.response.send_message(
                    "❌ RPM, budget, and minimum views must be greater than 0.",
                    ephemeral=True
                )
                return

            await interaction.response.defer(ephemeral=True)

            # Set up campaign settings
            settings = {
                'campaign_name': campaign_name,
                'rpm': rpm,
                'requires_approval': approval,
                'budget': budget,
                'min_views': min_views,
                'platforms': platform_list,
            }
            
            success, message = firebase_service.setup_campaign(str(interaction.guild_id), settings)
            
            if success:
                embed = discord.Embed(
                    title="✅ Campaign Settings Configured!",
                    description=f"Campaign has been set up for {campaign_name}",
                    color=discord.Color.green()
                )
                embed.add_field(name="Name", value=campaign_name, inline=True)
                embed.add_field(name="Platforms", value=platforms, inline=True)
                embed.add_field(name="RPM", value=f"${rpm:.2f}", inline=True)
                embed.add_field(name="Requires Approval", value="Yes" if approval else "No", inline=True)
                embed.add_field(name="Budget", value=f"${budget:,.2f}", inline=True)
                embed.add_field(name="Minimum Views", value=f"{min_views:,}", inline=True)
                embed.set_footer(text="Users can now register for this campaign!")
                
                await interaction.followup.send(embed=embed)
            else:
                await interaction.followup.send(f"❌ Error: {message}", ephemeral=True)

        except Exception as e:
            print(f"Error in /setup-campaign: {e}")
            await interaction.followup.send(
                "❌ An unexpected error occurred while setting up the campaign.",
                ephemeral=True
            )
            
    class CampaignSelectionView(discord.ui.View):
        def __init__(self, campaigns):
            super().__init__(timeout=60)
            self.add_item(discord.ui.Select(
                placeholder="Choose a campaign to end...",
                min_values=1,
                max_values=1,
                options=[
                    discord.SelectOption(
                        label=campaign.get("settings", {}).get("campaign_name", "Unnamed Campaign"),
                        value=campaign_id
                    )
                    for campaign_id, campaign in campaigns.items()
                    if campaign.get("settings", {}).get("is_active", False)
                ],
                custom_id="campaign_select"
            ))
            self.message = None

        async def interaction_check(self, interaction: discord.Interaction) -> bool:
            return True

    @app_commands.command(name="end-campaign", description="End an active campaign")
    @app_commands.check(permissions.is_admin)
    async def end_campaign(self, interaction: discord.Interaction):
        """
        Shows a list of active campaigns and allows admin to end one.
        """
        await interaction.response.defer(ephemeral=True)
        
        try:
            # Get all active campaigns for this guild
            campaign_ref = (
                firebase_service.db.collection("servers")
                .document(str(interaction.guild_id))
                .collection("campaigns")
            )
            
            campaigns = {}
            async_query = campaign_ref.where("settings.is_active", "==", True).get()
            campaign_docs = list(async_query)
            
            if not campaign_docs:
                await interaction.followup.send("❌ No active campaigns found.", ephemeral=True)
                return
                
            for doc in campaign_docs:
                campaigns[doc.id] = doc.to_dict()

            # Create campaign selection view
            view = CampaignSelectionView(campaigns)
            embed = discord.Embed(
                title="🎯 End Campaign",
                description="Select the campaign you want to end from the dropdown menu below.",
                color=discord.Color.blue()
            )
            
            # Add a select menu callback
            async def select_callback(interaction: discord.Interaction):
                campaign_id = interaction.data["values"][0]
                # Defer the response immediately
                await interaction.response.defer(ephemeral=True)
                
                try:
                    campaign = campaigns[campaign_id]
                    settings = campaign.get('settings', {})
                    campaign_name = settings.get('campaign_name', 'Unnamed Campaign')
                    
                    success, message = firebase_service.end_campaign(str(interaction.guild_id), campaign_id)
                    
                    if success:
                        # Calculate final stats for logging
                        campaign_ref = (
                            firebase_service.db.collection("servers")
                            .document(str(interaction.guild_id))
                            .collection("campaigns")
                            .document(campaign_id)
                        )
                        clips_ref = campaign_ref.collection("clips")
                        clips = list(clips_ref.stream())
                        
                        stats = {
                            'total_clips': len(clips),
                            'total_views': sum(clip.to_dict().get('views', 0) for clip in clips),
                            'total_participants': len(set(clip.to_dict().get('user_id') for clip in clips))
                        }
                        
                        # Log the campaign end
                        from services import logging_service
                        await logging_service.log_campaign_ended(
                            self.bot,
                            str(interaction.guild_id),
                            interaction.user,
                            campaign_name,
                            campaign_id,
                            stats
                        )
                        
                        success_embed = discord.Embed(
                            title="✅ Campaign Ended",
                            description=f"The campaign has been successfully ended.\n{message}",
                            color=discord.Color.green()
                        )
                        # Disable the select menu
                        for child in view.children:
                            child.disabled = True
                        # Use edit_original_response since we deferred
                        await interaction.edit_original_response(embed=success_embed, view=view)
                    else:
                        # Use followup since we deferred
                        await interaction.followup.send(f"❌ Error: {message}", ephemeral=True)
                        
                except Exception as e:
                    # Use followup since we deferred
                    await interaction.followup.send(
                        f"❌ An error occurred while ending the campaign: {str(e)}",
                        ephemeral=True
                    )
            
            # Attach the callback to the select menu
            view.children[0].callback = select_callback
            
            # Send the initial message with the view
            view.message = await interaction.followup.send(embed=embed, view=view, ephemeral=True)

        except Exception as e:
            print(f"Error in /end-campaign: {e}")
            await interaction.followup.send("❌ An unexpected error occurred while loading campaigns.", ephemeral=True)

        async def on_timeout(self):
            if self.message:
                await self.message.edit(view=None)

    @app_commands.command(name="send-payout-messages", description="Send payout messages to all users in a campaign")
    @app_commands.check(permissions.is_admin)
    async def send_payout_messages(self, interaction: discord.Interaction):
        """
        Send payout messages to all users in a selected campaign.
        """
        await interaction.response.defer(ephemeral=True)
        guild_id = str(interaction.guild_id)
        
        try:
            # Get all active campaigns
            campaigns_ref = firebase_service.db.collection("servers").document(guild_id).collection("campaigns")
            campaigns = {doc.id: doc.to_dict() for doc in campaigns_ref.stream()}

            if not campaigns:
                await interaction.followup.send("No campaigns found for this server.", ephemeral=True)
                return

            # Create campaign selection view
            view = CampaignSelectionView(campaigns)
            initial_embed = discord.Embed(
                title="💰 Send Payout Messages",
                description="Select a campaign to send payout messages for.",
                color=discord.Color.blue()
            )

            view.message = await interaction.followup.send(embed=initial_embed, view=view, ephemeral=True)

            await view.wait()  # Wait for selection
            if not view.selected_campaign:
                await interaction.followup.send("No campaign selected or timed out.", ephemeral=True)
                return

            # Get payout data for selected campaign
            payout_data = firebase_service.get_campaign_payouts(guild_id, view.selected_campaign)
            if not payout_data:
                await interaction.followup.send("No payout data found for this campaign.", ephemeral=True)
                return

            # Send payout messages to users
            success_count = 0
            for user in payout_data:
                try:
                    discord_user = await self.bot.fetch_user(int(user["user_id"]))
                    if not discord_user:
                        continue

                    embed = discord.Embed(
                        title="💰 Campaign Payout Information",
                        color=discord.Color.green()
                    )
                    embed.add_field(
                        name="Campaign Stats for " + user['campaign_name'],
                        value=(
                            f"Total Views: {user['total_views']:,}\n"
                            f"Total Clips: {user['total_clips']}\n"
                            f"**Total Earnings: ${user['earnings']:.2f}**"
                        ),
                        inline=False
                    )

                    await discord_user.send(embed=embed)
                    success_count += 1
                except Exception as e:
                    print(f"Error sending message to user {user['user_id']}: {str(e)}")
                    continue

            await interaction.followup.send(
                f"Successfully sent payout messages to {success_count} out of {len(payout_data)} users.",
                ephemeral=True
            )

        except Exception as e:
            await interaction.followup.send(f"An error occurred: {str(e)}", ephemeral=True)

    @app_commands.command(name="admin-approve", description="Approve social accounts for users in a campaign")
    @app_commands.check(permissions.is_admin)
    async def admin_approve(self, interaction: discord.Interaction):
        """
        Approve social accounts for users in a campaign that requires approval.
        Shows a selection menu of campaigns that require approval.
        """
        await interaction.response.defer(ephemeral=True)
        guild_id = str(interaction.guild_id)
        
        try:
            # Get campaigns that require approval
            campaigns_ref = (
                firebase_service.db.collection("servers")
                .document(guild_id)
                .collection("campaigns")
            )
            
            # Get campaigns where requires_approval is true
            campaigns = {
                doc.id: doc.to_dict() 
                for doc in campaigns_ref.stream()
                if doc.to_dict().get("settings", {}).get("requires_approval", False)
            }
            
            if not campaigns:
                await interaction.followup.send(
                    "❌ No campaigns found that require approval.",
                    ephemeral=True
                )
                return

            # Create campaign selection view
            view = CampaignSelectionView(campaigns)
            initial_embed = discord.Embed(
                title="👥 Social Account Approval",
                description="Select a campaign to manage social account approvals.",
                color=discord.Color.blue()
            )
            
            # Send the view and wait for selection
            sent_message = await interaction.followup.send(embed=initial_embed, view=view, ephemeral=True)
            view.message = sent_message
            
            # Wait for selection
            try:
                await view.wait()
                if not view.selected_campaign:
                    await interaction.followup.send("❌ No campaign selected or the selection timed out.", ephemeral=True)
                    return
            except Exception as e:
                await interaction.followup.send("❌ An error occurred during campaign selection.", ephemeral=True)
                return
            
            campaign_id = view.selected_campaign
            campaign_data = campaigns[campaign_id]
            
            # Get all users in the campaign with pending social accounts
            users_ref = firebase_service.db.collection("users")
            users = users_ref.stream()
            
            pending_accounts = []
            for user_doc in users:
                user_data = user_doc.to_dict()
                social_accounts = user_data.get("social_accounts", {})
                
                for platform, accounts in social_accounts.items():
                    for account in accounts:
                        if account.get("admin_status") == "pending":
                            pending_accounts.append({
                                "user_id": user_doc.id,
                                "username": user_data.get("username", "Unknown User"),
                                "platform": platform,
                                "handle": account.get("handle", "Unknown Handle"),
                                "added_at": account.get("added_at", "Unknown Date")
                            })
            
            if not pending_accounts:
                await interaction.followup.send(
                    "✅ No pending social accounts found for this campaign.",
                    ephemeral=True
                )
                return
            
            # Create approval buttons view
            class ApprovalView(discord.ui.View):
                def __init__(self, account_data):
                    super().__init__(timeout=300)
                    self.account_data = account_data
                    self.status = None

                @discord.ui.button(label="✅ Approve", style=discord.ButtonStyle.green)
                async def approve(self, interaction: discord.Interaction, button: discord.ui.Button):
                    self.status = "verified"
                    await interaction.response.defer()
                    self.stop()

                @discord.ui.button(label="❌ Reject", style=discord.ButtonStyle.red)
                async def reject(self, interaction: discord.Interaction, button: discord.ui.Button):
                    self.status = "rejected"
                    await interaction.response.defer()
                    self.stop()
            
            for account in pending_accounts:
                embed = discord.Embed(
                    title="Social Account Approval",
                    description=f"Please review the following social account:",
                    color=discord.Color.blue()
                )

                safehandle = account['handle'].replace("_", "\\_")

                embed.add_field(name="User", value=f"<@{account['user_id']}> ({account['username']})", inline=False)
                embed.add_field(name="Platform", value=account['platform'].title(), inline=True)
                embed.add_field(name="Handle", value=safehandle, inline=True)
                embed.add_field(name="Added", value=account['added_at'].strftime("%Y-%m-%d %H:%M UTC") if isinstance(account['added_at'], datetime.datetime) else account['added_at'], inline=True)
                
                view = ApprovalView(account)
                await interaction.followup.send(embed=embed, view=view, ephemeral=True)
                await view.wait()
                
                if view.status:
                    # Update the account status in Firebase
                    user_ref = users_ref.document(account['user_id'])
                    user_data = user_ref.get().to_dict()
                    social_accounts = user_data.get("social_accounts", {})
                    
                    platform_accounts = social_accounts.get(account['platform'], [])
                    for acc in platform_accounts:
                        if acc.get("handle") == account['handle']:
                            acc["admin_status"] = view.status
                            break
                    
                    user_ref.update({"social_accounts": social_accounts})
                    
                    status_emoji = "✅" if view.status == "verified" else "❌"
                    await interaction.followup.send(
                        f"{status_emoji} {account['platform'].title()} account `{account['handle']}` has been {view.status}.",
                        ephemeral=True
                    )
        
        except Exception as e:
            print(f"Error in admin-approve: {str(e)}")
            await interaction.followup.send(f"An error occurred: {str(e)}", ephemeral=True)

    @app_commands.command(name="admin-campaign-stats", description="Generate detailed statistics for a campaign")
    @app_commands.check(permissions.is_admin)
    async def admin_campaign_stats(self, interaction: discord.Interaction):
        """
        Generate detailed statistics and reports for a campaign.
        Shows a selection menu of all campaigns in the server.
        """
        await interaction.response.defer(ephemeral=True)
        guild_id = str(interaction.guild_id)
        
        try:
            # Let user select from campaigns
            campaigns_ref = (
                firebase_service.db.collection("servers")
                .document(guild_id)
                .collection("campaigns")
            )
            
            # Get all campaigns
            campaigns = {
                doc.id: doc.to_dict() 
                for doc in campaigns_ref.stream()
            }
            
            if not campaigns:
                await interaction.followup.send("❌ No campaigns found for this server.", ephemeral=True)
                return

            # Create view for campaign selection
            class CampaignStatsView(discord.ui.View):
                def __init__(self):
                    super().__init__(timeout=60)
                    self.selected_campaign = None
                    
                    select = discord.ui.Select(
                        placeholder="Choose a campaign...",
                        options=[
                            discord.SelectOption(
                                label=campaign.get("settings", {}).get("campaign_name", "Unnamed Campaign"),
                                description=f"Created: {campaign.get('created_at', 'Unknown').strftime('%Y-%m-%d') if campaign.get('created_at') else 'Unknown'}",
                                value=campaign_id
                            )
                            for campaign_id, campaign in campaigns.items()
                        ]
                    )
                    
                    async def select_callback(interaction: discord.Interaction):
                        self.selected_campaign = select.values[0]
                        for child in self.children:
                            child.disabled = True
                        await interaction.response.edit_message(view=self)
                        self.stop()
                        
                    select.callback = select_callback
                    self.add_item(select)
            
            view = CampaignStatsView()
            initial_embed = discord.Embed(
                title="📊 Campaign Statistics",
                description="Select a campaign to view statistics.",
                color=discord.Color.blue()
            )
            
            message = await interaction.followup.send(embed=initial_embed, view=view, ephemeral=True)
            await view.wait()
            
            if not view.selected_campaign:
                await interaction.followup.send("❌ No campaign selected or the selection timed out.", ephemeral=True)
                return
                
            campaign_id = view.selected_campaign
            
            # Fetch campaign data
            campaign_ref = (
                firebase_service.db.collection("servers")
                .document(guild_id)
                .collection("campaigns")
                .document(campaign_id)
            )
            campaign_doc = campaign_ref.get()
            
            if not campaign_doc.exists:
                await interaction.followup.send("Campaign not found.", ephemeral=True)
                return
                
            campaign_data = campaign_doc.to_dict()
            settings = campaign_data.get("settings", {})
            stats = campaign_data.get("stats", {})
            
            # Fetch all clips for this campaign
            clips_ref = campaign_ref.collection("clips")
            clips = list(clips_ref.stream())
            clip_data = [doc.to_dict() for doc in clips]
            
            # Get unique participants
            participant_ids = list(set(clip["user_id"] for clip in clip_data))
            participants = []
            
            # Fetch participant usernames
            for user_id in participant_ids:
                user_ref = firebase_service.db.collection("users").document(user_id)
                user_doc = user_ref.get()
                if user_doc.exists:
                    user_data = user_doc.to_dict()
                    participants.append({
                        "id": user_id,
                        "username": user_data.get("username", "Unknown User"),
                        "wallet_address": user_data.get("wallet_address", "Not set"),
                        "clips": [clip for clip in clip_data if clip["user_id"] == user_id]
                    })
            
            # Create campaign summary embed
            embed = discord.Embed(
                title=f"📊 Campaign Statistics: {settings.get('campaign_name', 'Unnamed Campaign')}",
                color=discord.Color.green() if settings.get("is_active", False) else discord.Color.red()
            )
            
            # Add status field
            status = "🟢 Active" if settings.get("is_active", False) else "🔴 Ended"
            embed.add_field(name="Status", value=status, inline=True)
            
            # Add views progress
            total_views = stats.get("total_views", 0)
            target_views = settings.get("target_views", 0)
            views_progress = f"{total_views:,} / {target_views:,}"
            embed.add_field(name="Views Progress", value=views_progress, inline=True)
            
            # Add clip count
            embed.add_field(name="Total Clips", value=f"{len(clips):,}", inline=True)
            
            # Add participants field
            participant_text = "\n".join([f"• {p['username']}" for p in participants[:10]])
            if len(participants) > 10:
                participant_text += f"\n...and {len(participants) - 10} more"
            embed.add_field(name=f"Participants ({len(participants)})", value=participant_text or "No participants yet", inline=False)
            
            # Generate Excel file
            workbook = openpyxl.Workbook()
            sheet = workbook.active
            sheet.title = "Campaign Clips"
            
            # Set up headers with styling
            headers = ["Clip URL", "Discord Username", "Platform", "Social Handle", "Views", "Submission Date"]
            for col, header in enumerate(headers, 1):
                cell = sheet.cell(row=1, column=col)
                cell.value = header
                cell.font = Font(bold=True)
                cell.fill = PatternFill(start_color="CCCCCC", end_color="CCCCCC", fill_type="solid")
            
            # Add clip data
            row = 2
            for clip in clip_data:
                user = next((p for p in participants if p["id"] == clip["user_id"]), None)
                sheet.cell(row=row, column=1, value=clip.get("clip_url", "N/A"))
                sheet.cell(row=row, column=2, value=user["username"] if user else "Unknown User")
                sheet.cell(row=row, column=3, value=clip.get("platform", "N/A"))
                sheet.cell(row=row, column=4, value=clip.get("username", "N/A"))
                sheet.cell(row=row, column=5, value=clip.get("views", 0))
                submission_date = clip.get("submitted_at")
                sheet.cell(row=row, column=6, value=submission_date.strftime("%Y-%m-%d %H:%M UTC") if submission_date else "N/A")
                row += 1
            
            # Generate payout summary
            payout_lines = []
            rpm = settings.get("rpm", 0)
            
            for participant in participants:
                total_views = sum(clip.get("views", 0) for clip in participant["clips"])
                earnings = (total_views / 1000) * rpm if rpm else 0
                
                payout_lines.append(
                    f"User: {participant['username']}\n"
                    f"Videos: {len(participant['clips'])}\n"
                    f"Total Views: {total_views:,}\n"
                    f"Earnings: ${earnings:.2f}\n"
                    f"Wallet: {participant['wallet_address']}\n"
                    "-------------------"
                )
            
            # Save files to temp directory
            with tempfile.TemporaryDirectory() as temp_dir:
                # Save Excel file
                excel_path = os.path.join(temp_dir, "campaign_clips.xlsx")
                workbook.save(excel_path)
                
                # Save payout text file
                txt_path = os.path.join(temp_dir, "campaign_payouts.txt")
                with open(txt_path, "w", encoding="utf-8") as f:
                    f.write("\n".join(payout_lines))
                
                # Send embed with file attachments
                await interaction.followup.send(
                    embed=embed,
                    files=[
                        File(excel_path, "campaign_clips.xlsx"),
                        File(txt_path, "campaign_payouts.txt")
                    ]
                )
                
        except Exception as e:
            print(f"Error in admin-campaign-stats: {str(e)}")
            await interaction.followup.send(f"An error occurred: {str(e)}", ephemeral=True)

async def setup(bot: commands.Bot):
    """
    The setup function is called by discord.py when the cog is loaded.
    """
    await bot.add_cog(AdminCommands(bot))  # No guild parameter

