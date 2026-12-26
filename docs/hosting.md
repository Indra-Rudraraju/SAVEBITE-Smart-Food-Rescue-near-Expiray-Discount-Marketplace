# Put SaveBite online

This gives you a public link such as `https://yourname.alwaysdata.net`, using the free plan
at [alwaysdata](https://www.alwaysdata.com/en/offers/). It runs Python and a MySQL-compatible
database (MariaDB) in one place, and keeps files between restarts. GitHub is not needed.

Checked in December 2026. The free plan is €0 with 1 GB of disk and 256 MB of memory, and is
described as being for personal needs. **Sign-up asks for a payment card to prevent abuse.
alwaysdata says it is not charged.**

## 1. Create the account

[Register](https://www.alwaysdata.com/en/register/) and choose the Free plan. Your account
name becomes your web address, so pick something like `savebite-yourname`.

## 2. Prepare two things in the admin panel

- **Databases > MySQL:** add a database named `<account>_savebite`. Set a password for the
  MySQL user, and check that the user has access to the new database.
- **Remote access > SSH/SFTP:** edit your user, set a password and turn on password login.

## 3. Upload

Double-click **`deploy.bat`** and enter your account name. Then:

1. Type `yes` if it asks whether to trust the server.
2. Enter your SSH password, once to upload and once to set up.
3. Press Enter to accept the suggested database host, name and user. Correct them if the
   MySQL page shows something different. Enter the MySQL password.
4. Choose an administrator email and password. This is your real admin login.
5. Press Enter to load the demo shop, and **save the demo password it prints**.

It finishes by printing the values for the next step.

## 4. Switch the site on

Go to **Web > Sites**. Edit the default site, or add one with the address
`<account>.alwaysdata.net`. Choose the type **Python WSGI**, enter the values that were
printed, and save. Then open `https://<account>.alwaysdata.net`.

## 5. Optional: daily expiry alerts

Prices and expiry blocking are always current without this. To create alerts daily, add a
scheduled task that runs at 00:05:

```text
cd ~/savebite && .venv/bin/python -m flask check-expiry
```

## What is different from the version on your computer

- The one-click demo logins are off. Visitors register, or log in with a password.
- To let someone try the store dashboard, give them `oldoven@demo.savebite.example` and the
  demo password. Never share the administrator login.
- Demo products get new dates and full stock every day. Real products are left alone.
- It is a separate shop with its own database. Nothing is copied from your computer.

## Updating

Run `deploy.bat` again, then restart the site in **Web > Sites**. Settings, orders, accounts
and uploaded photos are kept. New tables are created, but existing tables are not altered.

## If something goes wrong

| Problem | Try |
| --- | --- |
| "Permission denied" while uploading | Turn on password login for the SSH user |
| "Could not use the database" | Check the database name, and the user's password and access |
| The site shows an error | Read the newest log in `~/admin/logs/uwsgi/` |
| Changes do not appear | Restart the site |

## Other hosts

`wsgi.py` works with any WSGI server, and exposes `application`. Set the values from
`.env.example`. Set `BEHIND_PROXY=1` only if the host's proxy replaces `X-Forwarded-For`,
because login limits rely on it. The host must keep files on disk, or uploaded photos are lost.
