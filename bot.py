"""
Discord Bot — Organizer + PFP Scraper
======================================
Features:
  • /organize         — manually move images/messages to the right channel
  • Auto-scan         — bot watches new messages and moves misplaced images
  • Reaction move     — react with 📌 to move a message to the right channel
  • /pfp [user]       — fetch & post a user's full-size profile picture

Setup:
  1. pip install discord.py aiohttp Pillow
  2. Fill in your BOT_TOKEN below
  3. Edit CATEGORY_CHANNELS to match your server's channel names + keywords
  4. Run: python bot.py
"""

import discord
from discord.ext import commands
from discord import app_commands
import aiohttp
import io
import re
from PIL import Image

# ─────────────────────────────────────────────
#  CONFIGURATION — edit these to match your server
# ─────────────────────────────────────────────

BOT_TOKEN = "YOUR_BOT_TOKEN_HERE"  # 🔑 Paste your bot token here

# Map channel names → keywords that belong there.
# If a message contains any keyword (case-insensitive), it gets moved to that channel.
CATEGORY_CHANNELS = {
    "memes":        ["meme", "lol", "funny", "lmao", "😂", "💀"],
    "art":          ["art", "drawing", "sketch", "fanart", "painting"],
    "screenshots":  ["screenshot", "clip", "highlight", "ss"],
    "music":        ["music", "song", "playlist", "spotify", "album"],
    "gaming":       ["game", "gaming", "fps", "minecraft", "fortnite"],
    "food":         ["food", "recipe", "cook", "eat", "restaurant"],
    # Add more channels + keywords as you like ↑
}

# Channel where /pfp results are posted (must exist in your server)
PFP_OUTPUT_CHANNEL = "profile-pictures"

# Channel where the bot posts when it auto-moves something
BOT_LOG_CHANNEL = "bot-logs"   # set to None to disable log messages

# Emoji used to trigger a reaction-based move
MOVE_REACTION_EMOJI = "📌"

# ─────────────────────────────────────────────
#  BOT SETUP
# ─────────────────────────────────────────────

intents = discord.Intents.default()
intents.message_content = True
intents.members = True
intents.reactions = True
intents.guilds = True

bot = commands.Bot(command_prefix="!", intents=intents)
tree = bot.tree


# ─────────────────────────────────────────────
#  HELPERS
# ─────────────────────────────────────────────

def detect_target_channel(message: discord.Message) -> str | None:
    """Return the channel name a message belongs in, or None if undetermined."""
    combined = (message.content or "").lower()

    # Also check filenames of any attachments
    for att in message.attachments:
        combined += " " + att.filename.lower()

    for channel_name, keywords in CATEGORY_CHANNELS.items():
        for kw in keywords:
            if kw.lower() in combined:
                return channel_name
    return None


async def move_message(message: discord.Message, target_channel_name: str, reason: str = ""):
    """Copy a message to the target channel, then delete the original."""
    guild = message.guild
    target = discord.utils.get(guild.text_channels, name=target_channel_name)

    if target is None:
        return False  # Channel doesn't exist

    if message.channel.name == target_channel_name:
        return False  # Already in the right place

    # Build embed to preserve context
    embed = discord.Embed(
        description=message.content or "*[no text]*",
        color=discord.Color.blurple(),
        timestamp=message.created_at,
    )
    embed.set_author(
        name=message.author.display_name,
        icon_url=message.author.display_avatar.url,
    )
    embed.set_footer(text=f"Moved from #{message.channel.name} • {reason}")

    files = []
    for att in message.attachments:
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(att.url) as resp:
                    data = await resp.read()
                    files.append(discord.File(io.BytesIO(data), filename=att.filename))
        except Exception:
            pass

    await target.send(embed=embed, files=files)
    await message.delete()

    # Log it
    if BOT_LOG_CHANNEL:
        log_ch = discord.utils.get(guild.text_channels, name=BOT_LOG_CHANNEL)
        if log_ch:
            await log_ch.send(
                f"📦 Moved a message by **{message.author.display_name}** "
                f"from #{message.channel.name} → #{target_channel_name}. Reason: {reason}"
            )
    return True


# ─────────────────────────────────────────────
#  SLASH COMMAND: /organize
# ─────────────────────────────────────────────

@tree.command(name="organize", description="Scan this channel and move misplaced messages to the right channels.")
@app_commands.checks.has_permissions(manage_messages=True)
async def organize(interaction: discord.Interaction, limit: int = 50):
    await interaction.response.defer(ephemeral=True)
    moved = 0

    async for msg in interaction.channel.history(limit=limit):
        if msg.author.bot:
            continue
        target = detect_target_channel(msg)
        if target:
            success = await move_message(msg, target, reason="/organize command")
            if success:
                moved += 1

    await interaction.followup.send(
        f"✅ Done! Scanned the last **{limit}** messages and moved **{moved}** to their correct channels.",
        ephemeral=True,
    )


# ─────────────────────────────────────────────
#  AUTO-SCAN: watch every new message
# ─────────────────────────────────────────────

@bot.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return

    target = detect_target_channel(message)
    if target:
        await move_message(message, target, reason="auto-scan")

    await bot.process_commands(message)


# ─────────────────────────────────────────────
#  REACTION MOVE: react with 📌 to move a message
# ─────────────────────────────────────────────

@bot.event
async def on_reaction_add(reaction: discord.Reaction, user: discord.User):
    if user.bot:
        return
    if str(reaction.emoji) != MOVE_REACTION_EMOJI:
        return

    # Only mods/admins can trigger reaction moves
    member = reaction.message.guild.get_member(user.id)
    if not member or not member.guild_permissions.manage_messages:
        return

    target = detect_target_channel(reaction.message)
    if target:
        await move_message(reaction.message, target, reason=f"📌 reacted by {user.display_name}")
    else:
        # If no keyword matches, DM the user asking which channel
        try:
            channel_list = ", ".join(f"#{c}" for c in CATEGORY_CHANNELS.keys())
            await user.send(
                f"I couldn't auto-detect where to move that message.\n"
                f"Available channels: {channel_list}\n"
                f"Reply with the channel name to move it manually."
            )
        except discord.Forbidden:
            pass


# ─────────────────────────────────────────────
#  SLASH COMMAND: /pfp
# ─────────────────────────────────────────────

@tree.command(name="pfp", description="Fetch a user's full-size profile picture.")
@app_commands.describe(member="The user whose profile picture you want")
async def pfp(interaction: discord.Interaction, member: discord.Member):
    await interaction.response.defer()

    avatar_url = member.display_avatar.url

    # Download the avatar
    async with aiohttp.ClientSession() as session:
        async with session.get(str(avatar_url)) as resp:
            if resp.status != 200:
                await interaction.followup.send("❌ Couldn't download that profile picture.", ephemeral=True)
                return
            img_data = await resp.read()

    # Open with Pillow and resize to 512×512 (standard Discord full size)
    img = Image.open(io.BytesIO(img_data)).convert("RGBA")
    img = img.resize((512, 512), Image.LANCZOS)

    output_buffer = io.BytesIO()
    img.save(output_buffer, format="PNG")
    output_buffer.seek(0)

    filename = f"{member.display_name}_pfp.png"
    file = discord.File(output_buffer, filename=filename)

    # Post to the designated pfp channel
    pfp_channel = discord.utils.get(interaction.guild.text_channels, name=PFP_OUTPUT_CHANNEL)
    embed = discord.Embed(
        title=f"{member.display_name}'s Profile Picture",
        color=discord.Color.og_blurple(),
    )
    embed.set_image(url=f"attachment://{filename}")
    embed.add_field(name="User", value=member.mention)
    embed.add_field(name="User ID", value=str(member.id))

    if pfp_channel:
        await pfp_channel.send(embed=embed, file=file)
        await interaction.followup.send(
            f"✅ Profile picture posted in {pfp_channel.mention}!", ephemeral=True
        )
    else:
        # Fallback: post in the current channel
        await interaction.followup.send(embed=embed, file=file)


# ─────────────────────────────────────────────
#  BOT READY
# ─────────────────────────────────────────────

@bot.event
async def on_ready():
    await tree.sync()
    print(f"✅ Bot is online as {bot.user} (ID: {bot.user.id})")
    print(f"   Watching {len(CATEGORY_CHANNELS)} channel categories.")
    print(f"   Reaction trigger: {MOVE_REACTION_EMOJI}")


bot.run(BOT_TOKEN)
