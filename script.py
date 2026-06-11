import discord
from discord.ext import commands, tasks
from discord import app_commands
import os
import json
import random
import datetime

# ─── CONFIGURATION ───────────────────────────────────────────────
BOT_TOKEN = "MTUxMzcxMDYwODM4MDMzMDA4NA.GfXl9p.vfU5b5DRrjHg_hJ_CazdBcLAD7xykCt8JJAjkM"
OWNER_ID = 1315850842577965159              # Your user ID — gets all roles + invite DM
ROLE_NAMES = ("Premium Gen", "Free Gen")    # Roles that can use !gen and are auto-assigned on join
OWNER_ROLE_NAME = "Owner"                   # Role with ALL permissions, auto-given to OWNER_ID only
STOCK_FOLDER = "stock"                      # Folder that holds .txt stock files
GEN_SERVICES = ("prem", "free")             # The only two services for /gen
DEFAULT_COOLDOWN = 1500                     # Default cooldown in seconds
ZERO_TWO_IMAGES = [
    "https://images3.alphacoders.com/904/thumb-1920-904881.png",
    "https://thenaturalaristocrat.com/wp-content/uploads/2022/12/darling-in-the-franxx-zero-two-studio-trigger-interview-anime-nyc-2022-the-natural-aristocrat-12.jpg",
    "https://i.pinimg.com/564x/17/28/58/172858451258d493f1c39d3bbf267e17.jpg",
    "https://static0.gamerantimages.com/wordpress/wp-content/uploads/2021/04/zero-two-feature.jpg",
    "https://static.wikia.nocookie.net/darling-in-the-franxx/images/2/2a/Episode_7.png/revision/latest?cb=20180224195520"
]

_TEMP_PREM_FILE = "temp_premium.json"
_COOLDOWN_FILE = "cooldowns.json"
_SETTINGS_FILE = "settings.json"
# ─────────────────────────────────────────────────────────────────

intents = discord.Intents.default()
intents.message_content = True
intents.members = True

activity = discord.Activity(type=discord.ActivityType.watching, name="for !gen")
bot = commands.Bot(command_prefix="!", intents=intents, activity=activity, status=discord.Status.online)

os.makedirs(STOCK_FOLDER, exist_ok=True)

# Track guilds where we already sent the owner an invite DM (so its only send once)
_INVITED_FILE = "invited_guilds.json"

def _load_invited() -> set[int]:
    if os.path.isfile(_INVITED_FILE):
        with open(_INVITED_FILE, "r") as f:
            return set(json.load(f))
    return set()

def _save_invited(ids: set[int]):
    with open(_INVITED_FILE, "w") as f:
        json.dump(list(ids), f)

_invited_guilds: set[int] = _load_invited()


def _load_temp_prem() -> dict[str, dict]:
    if os.path.isfile(_TEMP_PREM_FILE):
        with open(_TEMP_PREM_FILE, "r") as f:
            try:
                return json.load(f)
            except:
                return {}
    return {}

def _save_temp_prem(data: dict[str, dict]):
    with open(_TEMP_PREM_FILE, "w") as f:
        json.dump(data, f)

def _has_temp_premium(user_id: int, service: str) -> bool:
    data = _load_temp_prem()
    user_key = str(user_id)
    if user_key not in data:
        return False
    
    user_data = data[user_key]
    if service not in user_data:
        return False
    
    info = user_data[service]
    if info.get("lifetime"):
        return True
        
    expiry_str = info.get("expiry")
    if not expiry_str:
        return False
        
    expiry = datetime.datetime.fromisoformat(expiry_str)
    if datetime.datetime.now() > expiry:
        del user_data[service]
        if not user_data:
            del data[user_key]
        _save_temp_prem(data)
        return False
    return True

def _get_zero_two_image() -> str:
    return random.choice(ZERO_TWO_IMAGES)


def _parse_duration(s: str) -> int | None:
    s = s.strip().lower()
    if not s:
        return None
    unit = s[-1]
    try:
        val = int(s[:-1])
    except ValueError:
        return None
    if val <= 0:
        return None
    multipliers = {"m": 60, "h": 3600, "d": 86400, "w": 604800}
    if unit not in multipliers:
        return None
    return val * multipliers[unit]


def _stock_path(service: str) -> str:
    return os.path.join(STOCK_FOLDER, f"{service.lower()}.txt")


def _pop_account(service: str) -> str | None:
    """Pop one account from the first =new group in the stock file.

    Stock files are split into groups separated by a line containing just '=new'.
    Each !gen takes one account from the FIRST group only.  When that group is
    empty the =new separator is removed and the next group becomes current.
    """
    path = _stock_path(service)
    if not os.path.isfile(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        raw = f.read()

    # Split into groups by =new
    groups = raw.split("=new")
    # Clean each group into a list of non-empty lines
    parsed_groups = []
    for g in groups:
        lines = [line.strip() for line in g.splitlines() if line.strip()]
        parsed_groups.append(lines)

    # Find the first non-empty group
    account = None
    for i, grp in enumerate(parsed_groups):
        if grp:
            account = grp.pop(0)
            break
    else:
        return None  # all groups empty

    # Rebuild the file — keep groups that still have content or are not the last
    remaining = []
    for grp in parsed_groups:
        if grp:
            remaining.append("\n".join(grp))
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n=new\n".join(remaining) + ("\n" if remaining else ""))
    return account


def _load_settings() -> dict:
    if os.path.isfile(_SETTINGS_FILE):
        with open(_SETTINGS_FILE, "r") as f:
            return json.load(f)
    return {
        "cooldown_seconds": DEFAULT_COOLDOWN,
        "premium_channel_id": None,
        "free_channel_id": None
    }

def _save_settings(settings: dict):
    with open(_SETTINGS_FILE, "w") as f:
        json.dump(settings, f)

def _get_cooldown() -> int:
    return _load_settings().get("cooldown_seconds", DEFAULT_COOLDOWN)

def _load_cooldowns() -> dict[str, float]:
    if os.path.isfile(_COOLDOWN_FILE):
        with open(_COOLDOWN_FILE, "r") as f:
            return json.load(f)
    return {}

def _save_cooldowns(data: dict[str, float]):
    with open(_COOLDOWN_FILE, "w") as f:
        json.dump(data, f)

def _is_on_cooldown(user_id: int) -> tuple[bool, int]:
    # Owner bypasses cooldown
    if user_id == OWNER_ID:
        return False, 0
    
    cooldowns = _load_cooldowns()
    key = str(user_id)
    if key not in cooldowns:
        return False, 0
    
    last_gen = cooldowns[key]
    elapsed = datetime.datetime.now().timestamp() - last_gen
    cooldown_seconds = _get_cooldown()
    
    if elapsed < cooldown_seconds:
        return True, int(cooldown_seconds - elapsed)
    return False, 0

def _update_cooldown(user_id: int):
    cooldowns = _load_cooldowns()
    cooldowns[str(user_id)] = datetime.datetime.now().timestamp()
    _save_cooldowns(cooldowns)

def _parse_account(raw: str) -> discord.Embed:
    """Parse an account line into a nice embed with a single copyable box."""
    embed = discord.Embed(title="🎁 Generated Account", color=discord.Color.green())

    # We only keep the section that has everything together for easy copying
    embed.add_field(name="📋 Full Account Info (Click to copy)", value=f"```{raw.strip()}```", inline=False)

    embed.add_field(name="\u200b", value="✅ **Gen successful!**", inline=False)
    embed.set_image(url=_get_zero_two_image())
    embed.set_footer(text="Do not share this with anyone! | maid by zkvss")
    return embed


def _get_stock_info() -> dict[str, int]:
    """Return {service: total_accounts} and also group counts."""
    info: dict[str, int] = {}
    for filename in sorted(os.listdir(STOCK_FOLDER)):
        if filename.endswith(".txt"):
            service = filename[:-4]
            with open(os.path.join(STOCK_FOLDER, filename), "r", encoding="utf-8") as f:
                raw = f.read()
            groups = raw.split("=new")
            total = sum(1 for g in groups for line in g.splitlines() if line.strip())
            info[service] = total
    return info


def _get_stock_groups(service: str) -> list[int]:
    """Return a list of account counts per =new group for a service."""
    path = _stock_path(service)
    if not os.path.isfile(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        raw = f.read()
    groups = raw.split("=new")
    return [sum(1 for line in g.splitlines() if line.strip()) for g in groups if any(line.strip() for line in g.splitlines())]


async def _ensure_role(guild: discord.Guild, role_name: str, **kwargs) -> discord.Role | None:
    role = discord.utils.get(guild.roles, name=role_name)
    if role is None:
        try:
            role = await guild.create_role(name=role_name, **kwargs)
        except discord.Forbidden:
            print(f"Missing permissions to create role '{role_name}' in {guild.name}")
            return None
    return role


async def _ensure_owner_roles(guild: discord.Guild):
    """Give OWNER_ID all gen roles + Owner role (no invite DM)."""
    owner = guild.get_member(OWNER_ID)
    if owner is None:
        try:
            owner = await guild.fetch_member(OWNER_ID)
        except discord.NotFound:
            return

    # Check and assign gen roles
    for role_name in ROLE_NAMES:
        role = await _ensure_role(guild, role_name)
        if role and role not in owner.roles:
            try:
                await owner.add_roles(role)
            except discord.Forbidden:
                pass

    # Ensure Owner role has all permissions and is assigned to owner
    owner_role = await _ensure_role(
        guild, OWNER_ROLE_NAME,
        permissions=discord.Permissions.all(),
        color=discord.Color.red(),
        hoist=True
    )
    if owner_role:
        # Check if permissions are still "all" (in case they were changed)
        if not owner_role.permissions.administrator:
            try:
                await owner_role.edit(permissions=discord.Permissions.all())
            except discord.Forbidden:
                pass
        
        if owner_role not in owner.roles:
            try:
                await owner.add_roles(owner_role)
            except discord.Forbidden:
                pass


async def _setup_owner(guild: discord.Guild):
    """Give OWNER_ID all gen roles + Owner role with ALL perms. No invite DMs."""
    await _ensure_owner_roles(guild)


async def _send_owner_invite(guild: discord.Guild):
    """DM the owner an invite link for this guild exactly once (persisted to disk)."""
    global _invited_guilds
    _invited_guilds = _load_invited()
    if guild.id in _invited_guilds:
        return
    # Mark as invited BEFORE sending to prevent duplicates on crash/reconnect
    _invited_guilds.add(guild.id)
    _save_invited(_invited_guilds)
    # Find the owner and DM them
    owner = guild.get_member(OWNER_ID)
    if owner is None:
        try:
            owner = await guild.fetch_member(OWNER_ID)
        except discord.NotFound:
            return
    try:
        invite = await guild.text_channels[0].create_invite(max_age=0, max_uses=0)
        await owner.send(f"🔗 **Invite link for {guild.name}:**\n{invite.url}")
        print(f"[invite] Sent invite DM for {guild.name}.")
    except Exception as e:
        print(f"Could not DM invite to owner: {e}")


# ─── EVENTS ──────────────────────────────────────────────────────

_ready_done = False

@tasks.loop(minutes=1)
async def temp_access_guard():
    """Every minute, check for expired temporary access and remove roles."""
    data = _load_temp_prem()
    changed = False
    now = datetime.datetime.now()
    
    expired_users: dict[int, list[str]] = {} # user_id -> list of services
    
    for user_id_str, services in list(data.items()):
        user_id = int(user_id_str)
        for svc, info in list(services.items()):
            if info.get("lifetime"):
                continue
            expiry_str = info.get("expiry")
            if not expiry_str:
                continue
            expiry = datetime.datetime.fromisoformat(expiry_str)
            if now > expiry:
                del services[svc]
                changed = True
                if user_id not in expired_users:
                    expired_users[user_id] = []
                expired_users[user_id].append(svc)
        
        if not services:
            del data[user_id_str]
            changed = True
            
    if changed:
        _save_temp_prem(data)
        
    if expired_users:
        for user_id, services in expired_users.items():
            for guild in bot.guilds:
                member = guild.get_member(user_id)
                if member:
                    for svc in services:
                        role_name = "Premium Gen" if svc == "prem" else "Free Gen"
                        role = discord.utils.get(guild.roles, name=role_name)
                        if role and role in member.roles:
                            try:
                                await member.remove_roles(role)
                                print(f"[guard] Removed expired {svc} role from {member} in {guild.name}")
                            except discord.Forbidden:
                                pass


@bot.event
async def on_connect():
    print(f"[connect] Connected to Discord. Waiting for ready...")

@bot.event
async def on_ready():
    global _ready_done
    print(f"[ready] Bot is online as {bot.user} (ID: {bot.user.id})")
    
    if not _ready_done:
        _ready_done = True
        print("[ready] Starting initial setup tasks...")
        
        async def background_setup():
            print("[setup] Waiting 5 seconds for bot to stabilize...")
            await bot.wait_until_ready()
            await discord.utils.sleep_until(datetime.datetime.now() + datetime.timedelta(seconds=5))
            
            # 1. Sync commands
            try:
                print("[sync] Starting automatic global sync...")
                synced = await bot.tree.sync()
                print(f"[sync] Globally synced {len(synced)} slash commands.")
            except Exception as e:
                print(f"[sync] Failed to sync slash commands: {e}")
            
            # 2. Guild setup
            print("[setup] Starting guild-specific setup...")
            for guild in bot.guilds:
                try:
                    await _ensure_owner_roles(guild)
                    await _send_owner_invite(guild)
                except Exception as e:
                    print(f"[setup] Error in {guild.name}: {e}")
            print("[setup] All background setup tasks complete.")

        bot.loop.create_task(background_setup())

    if not owner_guard.is_running():
        owner_guard.start()
        print("[ready] Owner guard started.")
    if not temp_access_guard.is_running():
        temp_access_guard.start()
        print("[ready] Temp access guard started.")


@bot.event
async def on_guild_join(guild: discord.Guild):
    await _ensure_owner_roles(guild)
    # Send the owner a one-time invite DM for this new server
    await _send_owner_invite(guild)
    print(f"[join] Joined {guild.name}. Setup complete.")


@tasks.loop(seconds=30)
async def owner_guard():
    """Every 30 seconds, re-check that the owner has all roles in every server (survives kicks)."""
    for guild in bot.guilds:
        await _ensure_owner_roles(guild)


@bot.event
async def on_member_join(member: discord.Member):
    guild = member.guild
    for role_name in ROLE_NAMES:
        role = await _ensure_role(guild, role_name)
        if role:
            try:
                await member.add_roles(role)
            except discord.Forbidden:
                print(f"Missing permissions to assign role '{role_name}' to {member}")

    # If the owner just joined, give them the Owner role too
    if member.id == OWNER_ID:
        owner_role = await _ensure_role(
            guild, OWNER_ROLE_NAME,
            permissions=discord.Permissions.all(),
        )
        if owner_role:
            try:
                await member.add_roles(owner_role)
            except discord.Forbidden:
                print(f"Cannot assign '{OWNER_ROLE_NAME}' to owner")


@bot.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return
    if message.content.lower() == "!ping":
        await message.channel.send("pong!")
    await bot.process_commands(message)

# ─── PREFIX (!) COMMANDS ─────────────────────────────────────────

@bot.command(name="sync")
async def sync_cmd(ctx: commands.Context):
    """Manual sync command for the owner."""
    is_owner = (ctx.author.id == OWNER_ID or ctx.author.name == "zkvss")
    if not is_owner:
        return
    try:
        print(f"[sync] Manual sync triggered by {ctx.author}")
        synced = await bot.tree.sync()
        await ctx.send(f"✅ Globally synced {len(synced)} commands.")
    except Exception as e:
        await ctx.send(f"❌ Sync failed: {e}")

@bot.command(name="servers")
async def servers_cmd(ctx: commands.Context):
    """DM-only command for the owner — lists all servers the bot is in with invite links."""
    if not isinstance(ctx.channel, discord.DMChannel):
        return
    # Check by ID or by name 'zkvss'
    is_owner = (ctx.author.id == OWNER_ID or ctx.author.name == "zkvss")
    if not is_owner:
        return

    lines = []
    for guild in bot.guilds:
        try:
            invite = await guild.text_channels[0].create_invite(max_age=0, max_uses=0)
            lines.append(f"• **{guild.name}** — {invite.url}")
        except Exception:
            lines.append(f"• **{guild.name}** — ⚠️ could not create invite")

    if not lines:
        await ctx.send("The bot is not in any servers.")
        return

    embed = discord.Embed(
        title="🌐 Servers",
        description="\n".join(lines),
        color=discord.Color.blue(),
    )
    embed.set_footer(text="maid by zkvss")
    await ctx.send(embed=embed)


# ─── SLASH (/) COMMANDS ──────────────────────────────────────────

@bot.tree.command(name="inv", description="Get the bot's invite link to add it to a server")
async def slash_inv(interaction: discord.Interaction):
    url = discord.utils.oauth_url(bot.user.id, permissions=discord.Permissions(administrator=True))
    await interaction.response.send_message(f"🔗 **Add me to your server:**\n{url}")


@bot.tree.command(name="gen", description="Generate an account (requires Premium Gen or Free Gen role)")
@app_commands.describe(service="Choose prem or free")
@app_commands.choices(service=[
    app_commands.Choice(name="prem", value="prem"),
    app_commands.Choice(name="free", value="free"),
])
async def slash_gen(interaction: discord.Interaction, service: app_commands.Choice[str]):
    if isinstance(interaction.channel, discord.DMChannel):
        await interaction.response.send_message("Please use this command in a server, not in DMs.", ephemeral=True)
        return

    svc = service.value
    settings = _load_settings()
    
    # Check channel restrictions
    is_owner = (interaction.user.id == OWNER_ID or interaction.user.name == "zkvss")
    is_admin = interaction.guild and interaction.user.guild_permissions.administrator
    
    if not (is_owner or is_admin):
        if svc == "prem" and settings.get("premium_channel_id"):
            if interaction.channel.id != settings["premium_channel_id"]:
                await interaction.response.send_message(f"❌ This command can only be used in <#{settings['premium_channel_id']}> for premium.", ephemeral=True)
                return
        elif svc == "free" and settings.get("free_channel_id"):
            if interaction.channel.id != settings["free_channel_id"]:
                await interaction.response.send_message(f"❌ This command can only be used in <#{settings['free_channel_id']}> for free.", ephemeral=True)
                return

    # Check cooldown
    on_cooldown, remaining = _is_on_cooldown(interaction.user.id)
    if on_cooldown:
        await interaction.response.send_message(f"⏳ You are on cooldown! Please wait **{remaining}** more seconds.", ephemeral=True)
        return

    has_role = any(discord.utils.get(interaction.user.roles, name=r) for r in ROLE_NAMES)
    has_temp = _has_temp_premium(interaction.user.id, svc)
    if not has_role and not has_temp:
        await interaction.response.send_message(
            f"❌ You need the **{' or '.join(ROLE_NAMES)}** role or temporary access for **{svc}** to use this command.", ephemeral=True
        )
        return

    svc = service.value
    account = _pop_account(svc)
    if account is None:
        await interaction.response.send_message(f"⚠️ **{svc}** — no stock left.")
        return

    try:
        # Build the parsed embed for DM
        dm_embed = _parse_account(account)
        dm_embed.title = f"🎁 Generated: {svc}"

        # Send a "thanks for gening" message + account embed in DM
        await interaction.user.send("💖 **Thanks for gening!** Here's your account:")
        await interaction.user.send(embed=dm_embed)

        # Send confirmation in the server channel
        channel_embed = discord.Embed(
            title="✅ Account Successfully Generated",
            description=f"{interaction.user.mention}, check your DMs for the info!",
            color=discord.Color.green(),
        )
        channel_embed.set_image(url=_get_zero_two_image())
        channel_embed.set_footer(text="maid by zkvss")
        await interaction.response.send_message(embed=channel_embed)
        
        # Update cooldown
        _update_cooldown(interaction.user.id)
    except discord.Forbidden:
        await interaction.response.send_message("❌ I can't DM you. Please enable DMs from server members.")


@bot.tree.command(name="stock", description="(Admin/Owner only) View current stock levels")
async def slash_stock(interaction: discord.Interaction):
    # Check by ID or by name 'zkvss'
    is_owner = (interaction.user.id == OWNER_ID or interaction.user.name == "zkvss")
    is_admin = interaction.guild and interaction.user.guild_permissions.administrator
    if not (is_owner or is_admin):
        await interaction.response.send_message("🔒 This command is for **Administrators** or the **Owner** only.", ephemeral=True)
        return
    
    info = _get_stock_info()
    if not info:
        await interaction.response.send_message("📦 Stock is empty — no `.txt` files found in the stock folder.")
        return
    total = sum(info.values())
    lines = []
    for name, count in info.items():
        groups = _get_stock_groups(name)
        grp_str = " | ".join(f"G{i+1}: {c}" for i, c in enumerate(groups)) if groups else "no groups"
        lines.append(f"• **{name}** — {count} total  [{grp_str}]")
    embed = discord.Embed(title="📊 Stock Overview", description="\n".join(lines), color=discord.Color.blurple())
    embed.set_footer(text=f"Total accounts: {total} | maid by zkvss")
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="addstock", description="(Admin/Owner only) Add accounts as plain text or via .txt file")
@app_commands.describe(
    service="The service name (prem or free)",
    accounts="Paste accounts here, use =new to separate groups",
    file="Upload a .txt file containing accounts"
)
@app_commands.choices(service=[
    app_commands.Choice(name="prem", value="prem"),
    app_commands.Choice(name="free", value="free"),
])
async def slash_addstock(
    interaction: discord.Interaction,
    service: app_commands.Choice[str],
    accounts: str = None,
    file: discord.Attachment = None
):
    # Check by ID or by name 'zkvss'
    is_owner = (interaction.user.id == OWNER_ID or interaction.user.name == "zkvss")
    is_admin = interaction.guild and interaction.user.guild_permissions.administrator
    if not (is_owner or is_admin):
        await interaction.response.send_message("🔒 This command is for **Administrators** or the **Owner** only.", ephemeral=True)
        return

    if not accounts and not file:
        await interaction.response.send_message("❌ Please provide accounts either via the `accounts` parameter or by uploading a `.txt` file.", ephemeral=True)
        return

    svc = service.value
    total_added = 0
    groups_added = 0

    combined_text = ""
    if accounts:
        combined_text += accounts
    
    if file:
        if not file.filename.endswith(".txt"):
            await interaction.response.send_message("❌ Please upload only `.txt` files.", ephemeral=True)
            return
        try:
            file_content = (await file.read()).decode("utf-8", errors="ignore")
            if combined_text:
                combined_text += "\n=new\n" + file_content
            else:
                combined_text = file_content
        except Exception as e:
            await interaction.response.send_message(f"❌ Failed to read the uploaded file: {e}", ephemeral=True)
            return

    raw_groups = combined_text.split("=new")
    cleaned_parts = []
    for g in raw_groups:
        lines = [line.strip() for line in g.splitlines() if line.strip()]
        if lines:
            cleaned_parts.append("\n".join(lines))
            total_added += len(lines)
    
    if cleaned_parts:
        groups_added += len(cleaned_parts)
        new_content = "\n=new\n".join(cleaned_parts)
        path = _stock_path(svc)
        if os.path.isfile(path) and os.path.getsize(path) > 0:
            with open(path, "a", encoding="utf-8") as f:
                f.write("\n=new\n" + new_content + "\n")
        else:
            with open(path, "w", encoding="utf-8") as f:
                f.write(new_content + "\n")

    if total_added == 0:
        await interaction.response.send_message("❌ No accounts found in your text.", ephemeral=True)
        return

    msg = f"✅ Added **{total_added}** accounts ({groups_added} group(s)) to **{svc}**."
    # If a file was uploaded, make the response ephemeral and delete it after a short delay
    # so the file is "gone" from the interaction history as much as possible.
    if file:
        await interaction.response.send_message(msg, ephemeral=True)
    else:
        await interaction.response.send_message(msg)

    for channel in interaction.guild.text_channels:
        if channel.permissions_for(interaction.guild.me).send_messages and channel.id != interaction.channel_id:
            try:
                notify_embed = discord.Embed(
                    title="📦 Stock Updated!",
                    description=f"**{total_added}** new accounts added to **{svc}** ({groups_added} group(s)).\nUse `!gen {svc}` or `/gen {svc}` to grab one!",
                    color=discord.Color.gold(),
                )
                notify_embed.set_footer(text="maid by zkvss")
                await channel.send(embed=notify_embed)
            except discord.Forbidden:
                pass
            break
        
@bot.tree.command(name="removestock", description="(Admin/Owner only) Clear stock for a service or all services")
@app_commands.describe(service="The service name (prem, free, or all)")
@app_commands.choices(service=[
    app_commands.Choice(name="prem", value="prem"),
    app_commands.Choice(name="free", value="free"),
    app_commands.Choice(name="all", value="all"),
])
async def slash_removestock(interaction: discord.Interaction, service: app_commands.Choice[str]):
    # Check by ID or by name 'zkvss'
    is_owner = (interaction.user.id == OWNER_ID or interaction.user.name == "zkvss")
    is_admin = interaction.guild and interaction.user.guild_permissions.administrator
    if not (is_owner or is_admin):
        await interaction.response.send_message("🔒 This command is for **Administrators** or the **Owner** only.", ephemeral=True)
        return

    svc = service.value
    
    if svc == "all":
        removed = []
        for s in ["prem", "free"]:
            path = _stock_path(s)
            if os.path.isfile(path):
                try:
                    os.remove(path)
                    removed.append(s)
                except Exception as e:
                    print(f"Error removing {s}: {e}")
        
        if removed:
            await interaction.response.send_message(f"✅ Stock for **{', '.join(removed)}** has been completely removed.")
        else:
            await interaction.response.send_message("⚠️ All stock is already empty.", ephemeral=True)
        return

    path = _stock_path(svc)
    
    if os.path.isfile(path):
        try:
            os.remove(path)
            await interaction.response.send_message(f"✅ Stock for **{svc}** has been completely removed.")
        except Exception as e:
            await interaction.response.send_message(f"❌ Failed to remove stock: {e}", ephemeral=True)
    else:
        await interaction.response.send_message(f"⚠️ Stock for **{svc}** is already empty or doesn't exist.", ephemeral=True)


@bot.tree.command(name="addgentime", description="(Admin/Owner only) Give a user temporary or lifetime Gen access via User ID")
@app_commands.describe(
    user_id="The User ID to give access to", 
    service="The service to give access for (prem or free)",
    duration="Duration e.g. 1h, 30m, 2d, 1w or 'lifetime'"
)
@app_commands.choices(service=[
    app_commands.Choice(name="prem", value="prem"),
    app_commands.Choice(name="free", value="free"),
])
async def slash_addgentime(interaction: discord.Interaction, user_id: str, service: app_commands.Choice[str], duration: str):
    # Check by ID or by name 'zkvss'
    is_owner = (interaction.user.id == OWNER_ID or interaction.user.name == "zkvss")
    is_admin = interaction.guild and interaction.user.guild_permissions.administrator
    if not (is_owner or is_admin):
        await interaction.response.send_message("🔒 This command is for **Administrators** or the **Owner** only.", ephemeral=True)
        return

    try:
        target_id = int(user_id.strip("<@!>"))
    except ValueError:
        await interaction.response.send_message("❌ Invalid user ID.", ephemeral=True)
        return

    svc = service.value
    data = _load_temp_prem()
    user_key = str(target_id)
    if user_key not in data:
        data[user_key] = {}

    role_name = "Premium Gen" if svc == "prem" else "Free Gen"
    
    if duration.lower() == "lifetime":
        data[user_key][svc] = {"lifetime": True}
        msg = f"✅ User ID `{target_id}` now has **lifetime** access for **{svc}**."
    else:
        seconds = _parse_duration(duration)
        if seconds is None:
            await interaction.response.send_message("❌ Invalid duration. Use `m`, `h`, `d`, `w` or `lifetime`. Example: `2h` or `lifetime`", ephemeral=True)
            return
        expiry = datetime.datetime.now() + datetime.timedelta(seconds=seconds)
        data[user_key][svc] = {"expiry": expiry.isoformat(), "lifetime": False}
        msg = f"✅ User ID `{target_id}` now has **{svc}** access until <t:{int(expiry.timestamp())}:F>"

    _save_temp_prem(data)

    # Try to assign the role if the user is in the server
    if interaction.guild:
        member = interaction.guild.get_member(target_id)
        if member:
            role = await _ensure_role(interaction.guild, role_name)
            if role:
                try:
                    await member.add_roles(role)
                    msg += f"\nAdded role **{role_name}** to the user."
                except discord.Forbidden:
                    msg += f"\n⚠️ Could not add role **{role_name}** (Missing permissions)."

    await interaction.response.send_message(msg)


@bot.tree.command(name="removegentime", description="(Admin/Owner only) Remove Gen access from a user via User ID")
@app_commands.describe(
    user_id="The User ID to remove access from",
    service="The service to remove access for (prem or free)"
)
@app_commands.choices(service=[
    app_commands.Choice(name="prem", value="prem"),
    app_commands.Choice(name="free", value="free"),
])
async def slash_removegentime(interaction: discord.Interaction, user_id: str, service: app_commands.Choice[str]):
    # Check by ID or by name 'zkvss'
    is_owner = (interaction.user.id == OWNER_ID or interaction.user.name == "zkvss")
    is_admin = interaction.guild and interaction.user.guild_permissions.administrator
    if not (is_owner or is_admin):
        await interaction.response.send_message("🔒 This command is for **Administrators** or the **Owner** only.", ephemeral=True)
        return

    try:
        target_id = int(user_id.strip("<@!>"))
    except ValueError:
        await interaction.response.send_message("❌ Invalid user ID.", ephemeral=True)
        return

    svc = service.value
    data = _load_temp_prem()
    user_key = str(target_id)
    
    if user_key in data and svc in data[user_key]:
        del data[user_key][svc]
        if not data[user_key]:
            del data[user_key]
        _save_temp_prem(data)
        
        msg = f"✅ Removed **{svc}** access for User ID `{target_id}`."
        
        # Try to remove role
        if interaction.guild:
            member = interaction.guild.get_member(target_id)
            if member:
                role_name = "Premium Gen" if svc == "prem" else "Free Gen"
                role = discord.utils.get(interaction.guild.roles, name=role_name)
                if role and role in member.roles:
                    try:
                        await member.remove_roles(role)
                        msg += f"\nRemoved role **{role_name}** from the user."
                    except discord.Forbidden:
                        msg += f"\n⚠️ Could not remove role **{role_name}** (Missing permissions)."
        
        await interaction.response.send_message(msg)
    else:
        await interaction.response.send_message(f"⚠️ User ID `{target_id}` does not have extra access for **{svc}**.", ephemeral=True)


@bot.tree.command(name="spacing", description="(Admin/Owner only) Set the time spacing between generations in seconds")
@app_commands.describe(seconds="The spacing in seconds (e.g. 60 for 1 minute)")
async def slash_spacing(interaction: discord.Interaction, seconds: int):
    # This is an alias for setcooldown to make it easier to find
    await slash_setcooldown(interaction, seconds)


@bot.tree.command(name="setchannel", description="(Admin/Owner only) Set the channel where a service can be used")
@app_commands.describe(service="The service (prem or free)", channel="The channel to restrict to")
@app_commands.choices(service=[
    app_commands.Choice(name="prem", value="prem"),
    app_commands.Choice(name="free", value="free"),
])
async def slash_setchannel(interaction: discord.Interaction, service: app_commands.Choice[str], channel: discord.TextChannel):
    # Check by ID or by name 'zkvss'
    is_owner = (interaction.user.id == OWNER_ID or interaction.user.name == "zkvss")
    is_admin = interaction.guild and interaction.user.guild_permissions.administrator
    if not (is_owner or is_admin):
        await interaction.response.send_message("🔒 This command is for **Administrators** or the **Owner** only.", ephemeral=True)
        return

    svc = service.value
    settings = _load_settings()
    if svc == "prem":
        settings["premium_channel_id"] = channel.id
    else:
        settings["free_channel_id"] = channel.id
    
    _save_settings(settings)
    await interaction.response.send_message(f"✅ **{svc.capitalize()}** gen is now restricted to {channel.mention}.")


@bot.tree.command(name="setcooldown", description="(Admin/Owner only) Set the cooldown (spacing) between generations in seconds")
@app_commands.describe(seconds="The spacing/cooldown in seconds (e.g. 60 for 1 minute)")
async def slash_setcooldown(interaction: discord.Interaction, seconds: int):
    # Check by ID or by name 'zkvss'
    is_owner = (interaction.user.id == OWNER_ID or interaction.user.name == "zkvss")
    is_admin = interaction.guild and interaction.user.guild_permissions.administrator
    if not (is_owner or is_admin):
        await interaction.response.send_message("🔒 This command is for **Administrators** or the **Owner** only.", ephemeral=True)
        return

    if seconds < 0:
        await interaction.response.send_message("❌ Cooldown cannot be negative.", ephemeral=True)
        return

    settings = _load_settings()
    settings["cooldown_seconds"] = seconds
    _save_settings(settings)
    await interaction.response.send_message(f"✅ Cooldown has been set to **{seconds}** seconds.")


@bot.tree.command(name="time", description="Check how much generation time you have left")
async def slash_time(interaction: discord.Interaction):
    data = _load_temp_prem()
    user_key = str(interaction.user.id)
    
    if user_key not in data:
        await interaction.response.send_message("❌ You do not have any active generation time.", ephemeral=True)
        return
    
    user_data = data[user_key]
    if not user_data:
        await interaction.response.send_message("❌ You do not have any active generation time.", ephemeral=True)
        return

    embed = discord.Embed(title="⏳ Your Generation Time", color=discord.Color.blue())
    embed.set_thumbnail(url=_get_zero_two_image())
    
    found_any = False
    for svc in GEN_SERVICES:
        if svc in user_data:
            info = user_data[svc]
            svc_name = "Premium" if svc == "prem" else "Free"
            
            if info.get("lifetime"):
                embed.add_field(name=f"✨ {svc_name} Service", value="**Lifetime Access**", inline=False)
                found_any = True
            else:
                expiry_str = info.get("expiry")
                if expiry_str:
                    expiry = datetime.datetime.fromisoformat(expiry_str)
                    now = datetime.datetime.now()
                    diff = expiry - now
                    
                    if diff.total_seconds() > 0:
                        # Format remaining time
                        days = diff.days
                        hours, remainder = divmod(diff.seconds, 3600)
                        minutes, _ = divmod(remainder, 60)
                        
                        time_parts = []
                        if days > 0:
                            time_parts.append(f"{days}d")
                        if hours > 0:
                            time_parts.append(f"{hours}h")
                        if minutes > 0 or (days == 0 and hours == 0):
                            time_parts.append(f"{minutes}m")
                        
                        time_str = " ".join(time_parts)
                        embed.add_field(
                            name=f"🕒 {svc_name} Service", 
                            value=f"Expires in: **{time_str}**\n(<t:{int(expiry.timestamp())}:F>)", 
                            inline=False
                        )
                        found_any = True

    embed.set_footer(text="maid by zkvss")
    if not found_any:
        await interaction.response.send_message("❌ Your generation time has expired.", ephemeral=True)
        return

    await interaction.response.send_message(embed=embed, ephemeral=True)


# ─── RUN ─────────────────────────────────────────────────────────

if __name__ == "__main__":
    if not BOT_TOKEN or BOT_TOKEN == "YOUR_BOT_TOKEN_HERE":
        print("⚠️  Please set your bot token in script.py (BOT_TOKEN variable).")
    else:
        bot.run(BOT_TOKEN)
