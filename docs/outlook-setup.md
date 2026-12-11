# Microsoft Outlook Setup (Mail and Calendar)

Maxse connects to Microsoft Outlook Mail and Calendar via Microsoft Graph using an in-memory public-client OAuth 2.0 + PKCE flow. No client secret is needed, and tokens are never saved to disk.

## 1. Register an application in Microsoft Entra

1. Open the [Microsoft Entra admin center](https://entra.microsoft.com/) and sign in.
2. Go to **Identity > Applications > App registrations > New registration**.
3. Enter a name (for example `Maxse Local`).
4. Under **Supported account types**, choose **Accounts in any organizational directory and personal Microsoft accounts**.
5. Under **Redirect URI**, select platform **Mobile and desktop applications** and enter:
   ```text
   http://127.0.0.1
   ```
6. Click **Register**.

## 2. Enable public client flows (if needed)

1. Open **Authentication** in your new app registration.
2. Under **Advanced settings > Allow public client flows**, set **Enable the following mobile and desktop flows** to **Yes** if required by your tenant, and click **Save**.

## 3. Add Microsoft Graph permissions

1. Open **API permissions > Add a permission > Microsoft Graph > Delegated permissions**.
2. Add these three delegated permissions:
   - `Mail.Read`
   - `Mail.Send`
   - `Calendars.Read`

## 4. Configure Maxse and sign in

1. On the app registration **Overview** page, copy the **Application (client) ID**.
2. Set `MAXSE_MICROSOFT_CLIENT_ID` before starting Maxse:
   ```bash
   export MAXSE_MICROSOFT_CLIENT_ID="your-application-client-id"
   ```
3. Start Maxse chat (`maxse`) and run `/outlook signin` (sign-in is per session; `/outlook signout` clears the token). In version `0.2.0`, Outlook sign-in is available in chat only.

## Available tools

- `outlook_search` (sensitive read, asks every time): searches messages using `$search` and returns sender, subject, date, and ID.
- `outlook_read` (sensitive read, asks every time): reads a message body and converts HTML to plain text.
- `outlook_send` (external, asks every time): sends an email via `sendMail` and saves a copy to Sent Items.
- `outlook_calendar_events` (sensitive read, asks every time): lists events from `calendarView` in UTC between `time_min` and `time_max`.
