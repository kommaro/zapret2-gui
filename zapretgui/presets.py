"""Готовые наборы сайтов: цели для диагностики и списки доменов для zapret2."""

# Домены для файла /opt/zapret2/hostlists/steam.txt (магазин, сообщество, API, CDN).
STEAM_HOSTS = [
    "steampowered.com",
    "store.steampowered.com",
    "api.steampowered.com",
    "checkout.steampowered.com",
    "steamcommunity.com",
    "www.steamcommunity.com",
    "steamstatic.com",
    "cdn.steamstatic.com",
    "community.steamstatic.com",
    "steamcdn-a.akamaihd.net",
    "steamcontent.com",
    "steam-chat.com",
]

# Домены для файла /opt/zapret2/hostlists/discord.txt (клиент, голос, CDN, шлюз).
DISCORD_HOSTS = [
    "discord.com",
    "www.discord.com",
    "discord.gg",
    "discordapp.com",
    "discordapp.net",
    "cdn.discordapp.com",
    "media.discordapp.net",
    "gateway.discord.gg",
    "discord.media",
]

# Домены для файла /opt/zapret2/hostlists/youtube.txt (сайт, видео, картинки, API).
YOUTUBE_HOSTS = [
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "youtube-nocookie.com",
    "googlevideo.com",
    "youtubei.googleapis.com",
    "ytimg.com",
    "i.ytimg.com",
    "s.ytimg.com",
    "yt3.ggpht.com",
    "ggpht.com",
]

# Домены для файла /opt/zapret2/hostlists/dawn-of-war.txt.
# Dawn of War: Definitive Edition играет и обновляется через Steam, а сайт,
# аккаунт и новости игры живут на dawnofwar.com и relic.com.
DAWN_OF_WAR_HOSTS = [
    "dawnofwar.com",
    "www.dawnofwar.com",
    "relic.com",
    "www.relic.com",
    "reliclink.com",
    "steampowered.com",
    "store.steampowered.com",
    "api.steampowered.com",
    "steamcommunity.com",
    "steamstatic.com",
    "cdn.steamstatic.com",
    "steamcdn-a.akamaihd.net",
    "steamcontent.com",
    "steam-chat.com",
]

# Готовые списки для вкладки «Списки»: имя файла -> (название кнопки, домены).
HOSTLISTS = {
    "steam.txt": ("Steam", STEAM_HOSTS),
    "discord.txt": ("Discord", DISCORD_HOSTS),
    "youtube.txt": ("YouTube", YOUTUBE_HOSTS),
    "dawn-of-war.txt": ("Dawn of War", DAWN_OF_WAR_HOSTS),
}

# Цели, которые вкладка «Диагностика» предлагает дополнительно к targets.conf.
STEAM_TARGETS = [
    {"name": "steam-магазин", "host": "store.steampowered.com", "port": "443", "klass": "info"},
    {"name": "steam-сообщество", "host": "steamcommunity.com", "port": "443", "klass": "info"},
    {"name": "steam-api", "host": "api.steampowered.com", "port": "443", "klass": "info"},
    {"name": "steam-cdn", "host": "cdn.steamstatic.com", "port": "443", "klass": "info"},
]
