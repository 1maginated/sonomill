"""Old file names of scripts that moved into the sonomill package (cleanup plan, stage 4).

A user's own schedule.json, the docs they followed and their habits name scripts by file, like "backup.py". When a script
moves into sonomill/<area>/, its old name goes here, and the scheduler and `sonomill script` run the module instead
(python -m sonomill.<area>.<name>) with the app folder as the working folder. Only plain names in the app folder are
looked up: an absolute path, or a file in another folder, is someone's own script and runs as it is.

22 Dec 2026: an old name only keeps a file in the app folder, a few lines that forward to the module, while something outside
the package starts or imports it by path. tests/test_root_files.py lists those files, each with what still needs it. The rest
are gone from the folder and work here by name.
"""
MOVED = {
    # 11 Dec 2026, first area: Sonomill's own upkeep (sonomill/ops/)
    "backup.py": "sonomill.ops.backup",
    "health_alerts.py": "sonomill.ops.health_alerts",
    "morning-check.py": "sonomill.ops.morning_check",
    "runlog.py": "sonomill.ops.runlog",
    "deps-check.py": "sonomill.ops.deps_check",      # these seven: 22 Dec 2026
    "diskguard.py": "sonomill.ops.diskguard",
    "feedhealth.py": "sonomill.ops.feedhealth",
    "funnelstat.py": "sonomill.ops.funnelstat",
    "gap-notice.py": "sonomill.ops.gap_notice",
    "publicpath.py": "sonomill.ops.publicpath",
    "scheduler.py": "sonomill.ops.scheduler",
    "sysstat.py": "sonomill.ops.sysstat",
    # 15 Dec 2026, second area: lyrics (sonomill/lyrics/)
    "lyrics-align.py": "sonomill.lyrics.align",
    "lyrics-embed.py": "sonomill.lyrics.embed",
    "lyrics-eval.py": "sonomill.lyrics.evaluate",
    "lyrics-second.py": "sonomill.lyrics.second",
    "lyrics-sync.py": "sonomill.lyrics.sync",
    "lyrics-transcribe.py": "sonomill.lyrics.transcribe",
    # 15 Dec 2026, third area: covers (sonomill/covers/)
    "cover_ai.py": "sonomill.covers.ai",
    "cover_router.py": "sonomill.covers.router",
    "cover_vision.py": "sonomill.covers.vision",
    # 15 Dec 2026, fourth area: settings (sonomill/settings/)
    "exposure_settings.py": "sonomill.settings.exposure",
    # 16 Dec 2026, fifth area: tags (sonomill/tags/)
    "albums-apply.py": "sonomill.tags.albums_apply",
    "artist-evidence.py": "sonomill.tags.artist_evidence",
    "artist-new.py": "sonomill.tags.artist_new",
    "artist-tagger.py": "sonomill.tags.artist_tagger",
    "genre-api-apply.py": "sonomill.tags.genre_api_apply",
    "genre-tagger.py": "sonomill.tags.genre_tagger",
    "gym-classify.py": "sonomill.tags.gym_classify",
    "tagclean.py": "sonomill.tags.tagclean",
    # 16 Dec 2026, sixth area: audio (sonomill/audio/)
    "mix-detect.py": "sonomill.audio.mix_detect",
    "repair-bad-audio.py": "sonomill.audio.repair_bad_audio",
    "replaygain-scan.py": "sonomill.audio.replaygain_scan",
    "speed-match.py": "sonomill.audio.speed_match",
    "speed-tiers.py": "sonomill.audio.speed_tiers",
    "talkclass.py": "sonomill.audio.talkclass",
    "embed-compare.py": "sonomill.audio.embed_compare",      # the three embed scripts: 22 Dec 2026
    "embed-opening.py": "sonomill.audio.embed_opening",
    "embed-songs.py": "sonomill.audio.embed_songs",
    "tempo_tags.py": "sonomill.audio.tempo_tags",
    # 19 Dec 2026, seventh area: listening and taste (sonomill/listening/)
    "gapplays.py": "sonomill.listening.gapplays",
    "listen_receiver.py": "sonomill.listening.listen_receiver",
    "listenstats.py": "sonomill.listening.listenstats",
    "nowplaying-capture.py": "sonomill.listening.nowplaying_capture",
    "nowplaying_poll.py": "sonomill.listening.nowplaying_poll",
    "skipdata.py": "sonomill.listening.skipdata",
    "taste.py": "sonomill.listening.taste",
    "taste_dryrun.py": "sonomill.listening.taste_dryrun",
    "taste_sources.py": "sonomill.listening.taste_sources",
    "ytlistens.py": "sonomill.listening.ytlistens",
    # 19 Dec 2026, eighth area: discovery and recommendations (sonomill/discovery/)
    "curator.py": "sonomill.discovery.curator",
    "curator_apply.py": "sonomill.discovery.curator_apply",
    "discovery.py": "sonomill.discovery.engine",
    "recommend.py": "sonomill.discovery.recommend",
    "recommend_apply.py": "sonomill.discovery.recommend_apply",
    "similar.py": "sonomill.discovery.similar",
    # 19 Dec 2026, ninth area: AI and models (sonomill/models/)
    "localmodels.py": "sonomill.models.local",
    "lmgate.py": "sonomill.models.lmgate",
    "lmroom.py": "sonomill.models.lmroom",
    "lmwake.py": "sonomill.models.lmwake",
    "model-compare.py": "sonomill.models.compare",
    "model_presets.py": "sonomill.models.presets",
    "models.py": "sonomill.models.extras",
    # 20 Dec 2026, tenth area: the Worker, server side (sonomill/worker/)
    "laptop_ctl.py": "sonomill.worker.client",
    "laptop_llm.py": "sonomill.worker.llm",
    "laptop_switch.py": "sonomill.worker.switch",
    "worker_free.py": "sonomill.worker.free",
    "worker_pairing.py": "sonomill.worker.pairing",
    "worker_rules.py": "sonomill.worker.rules",
    "worker_self.py": "sonomill.worker.window",
    "worker_settings.py": "sonomill.worker.settings",
    "worker_version.py": "sonomill.worker.version",
    # 22 Dec 2026, eleventh area: listeners' accounts and libraries (sonomill/accounts/)
    "listener_library.py": "sonomill.accounts.library",
    "nd_admin.py": "sonomill.accounts.navidrome",
    "ndlogin.py": "sonomill.accounts.login",
    "set-nd-login.py": "sonomill.accounts.set_login",
    "shared_collections.py": "sonomill.accounts.shared",
    "users-admin.py": "sonomill.accounts.admin",
    # 22 Dec 2026, twelfth area: mixes, Radio and the brain (sonomill/mixes/), and song identity (sonomill/tags/)
    "brain.py": "sonomill.mixes.brain",
    "brain_radio.py": "sonomill.mixes.brain_radio",
    "brainreg.py": "sonomill.mixes.brain_lists",
    "daily-mixes.py": "sonomill.mixes.daily",
    "freshness.py": "sonomill.mixes.freshness",
    "mixlist.py": "sonomill.mixes.video_mixes",
    "mixplan.py": "sonomill.mixes.plan",
    "mixrefresh.py": "sonomill.mixes.refresh",
    "nsp-pool.py": "sonomill.mixes.owner_pool",
    "radio.py": "sonomill.mixes.radio",
    "calibrate.py": "sonomill.mixes.calibrate",              # and these four, the same day
    "flow.py": "sonomill.mixes.flow",
    "playlistbox.py": "sonomill.mixes.playlistbox",
    "skew-report.py": "sonomill.mixes.skew_report",
    "songid.py": "sonomill.tags.songid",
    # 22 Dec 2026: what was left next to those areas
    "activity_tags.py": "sonomill.tags.activity_tags",
    "admin_setup.py": "sonomill.settings.admin_setup",
    "audiomuse_client.py": "sonomill.mixes.audiomuse",
    "audiomuse_setup.py": "sonomill.mixes.audiomuse_setup",
    "digest.py": "sonomill.listening.digest",
    # 22 Dec 2026, thirteenth area: fetching music (sonomill/fetch/)
    "extsources.py": "sonomill.fetch.extsources",
    "prune-removed.py": "sonomill.fetch.prune_removed",
    "sources.py": "sonomill.fetch.sources",
    "sync.py": "sonomill.fetch.sync",
    # 22 Dec 2026, fourteenth area: the parts every other part reads (sonomill/core/)
    "config_lock.py": "sonomill.core.config_lock",
    "dbsnap.py": "sonomill.core.dbsnap",
    "durable.py": "sonomill.core.durable",
    "ndread.py": "sonomill.core.ndread",
    "safepath.py": "sonomill.core.safepath",
    "songkey.py": "sonomill.core.songkey",
    "sonokeys.py": "sonomill.core.sonokeys",
    "users.py": "sonomill.core.users",
}


def module_for(name):
    """The module that replaced this script name, or None."""
    n = str(name).replace("\\", "/")
    while n.startswith("./"):
        n = n[2:]
    return MOVED.get(n)
