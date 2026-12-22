# Your data and backups

## Where your videos and clips are kept

Everything RONB Clips keeps is in one folder: videos, clips, recordings, creators, settings and the speech model. By
default it is the `data` folder inside RONB Clips. **Settings, Storage** shows the folder and how much room its drive
has, opens it in one click, and lets you move it to another drive: choose the new folder, and RONB Clips moves
everything there the next time it starts. If the drive is nearly full, RONB Clips says so and stops taking new videos
until there is room. (`RONBCLIPS_DATA` in `.env` still works and takes priority.)

## Backups and recovery

The backup is a copy of the whole data folder: the database, settings, connected accounts, creators, jobs and clips.
The speech model and temporary files are left out, because they can be fetched again. The database copy is made
through SQLite, so it is complete even while RONB Clips is running.

```bash
python scripts/backup.py
```

That writes a folder such as `ronbclips-backup-20261122-230000`. To put one back, stop RONB Clips first:

```bash
python scripts/restore.py ronbclips-backup-20261122-230000 data/
```

`restore.py` also accepts a single `.db` file and a destination `.db` file, if you only want the database.

If you use the app, copying its data folder (**Settings, Storage** opens it) while the app is closed is a full backup.
