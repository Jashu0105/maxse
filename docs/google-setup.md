# Google Setup (Gmail and Calendar)

Maxse connects to Gmail and Google Calendar using your own Google Cloud OAuth client ID. Tokens stay strictly in memory for the current session and are never written to disk.

## 1. Create a Google Cloud project and enable APIs

1. Open the [Google Cloud Console](https://console.cloud.google.com/) and create a project (or select an existing one).
2. Open **APIs & Services > Library**.
3. Enable **Gmail API**.
4. Enable **Google Calendar API**.

## 2. Configure the OAuth consent screen

1. Open **APIs & Services > OAuth consent screen** (or **Google Auth platform > Audience**).
2. Choose **External** user type.
3. Fill in the required app name (for example `Maxse Local`) and support email.
4. Under **Test users**, add your own Google email address.

> While the app is in **Testing** mode, Google shows an "unverified app" warning screen during sign-in. Because you added yourself as a test user, click **Continue** (or **Advanced > Go to ...**) — this warning is expected for personal OAuth apps.

## 3. Create a Desktop OAuth client ID

1. Open **APIs & Services > Credentials > Create Credentials > OAuth client ID**.
2. Choose application type **Desktop app**.
3. Copy the **Client ID** (and optionally the **Client Secret**).

## 4. Configure Maxse and sign in

Set the environment variable before launching Maxse:

```bash
export MAXSE_GOOGLE_CLIENT_ID="your-client-id.apps.googleusercontent.com"
# Optional for Desktop clients that require a secret:
export MAXSE_GOOGLE_CLIENT_SECRET="your-client-secret"
```

Then sign in using either interface:

- **In chat (`maxse`):** type `/google signin` (and `/google signout` to clear the token).
- **In the local web UI (`maxse gui`):** click **Sign in to Google**.

Sign-in lasts only for the current Maxse process. You sign in again on the next launch.

## Permissions requested

Maxse requests only these three scopes:

- `https://www.googleapis.com/auth/gmail.readonly` — search messages (`gmail_search`) and read plain-text bodies (`gmail_read`)
- `https://www.googleapis.com/auth/gmail.send` — send email (`gmail_send`, requires approval every time)
- `https://www.googleapis.com/auth/calendar.readonly` — list events on your primary calendar (`calendar_events`)
